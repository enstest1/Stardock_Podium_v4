"""EXP-ABLATE: which writing passes earn their cost (doc 12; doc 07 §7 not supplied).

Arms (each writes the same season slot from the same canon):
  A  scene cards only                      USE_CHARACTER_BRIEFS=0, USE_WRITERS_ROOM=0
  B  A + per-character briefs (NARR-003)   USE_CHARACTER_BRIEFS=1, USE_WRITERS_ROOM=0
  C  B + writers room (premise contest +   USE_CHARACTER_BRIEFS=1, USE_WRITERS_ROOM=1
       editor pass, WRITERS-001/QUALITY-001)

Every run writes into a throwaway copy of the source project; the real show's
episodes, canon and roadmap are never touched. Script only (stop after lint):
no canon extraction, no audio. Episodes are moved into the experiment folder.

Measures: T09b voice attribution (30 lines, names removed, judge assigns
speakers from the cast profiles), pairwise preference (both judges, both
orders: B vs A, C vs B), lint, originality, cost.

Decision rules (ours, recorded with the result):
  briefs stay on   if B beats A on voice attribution by >= 5 points on average
  writers room on by default   if C wins >= 2/3 of decided B-vs-C pairs AND
                               costs <= 2x B per episode; otherwise it stays opt-in

Usage: python tools/exp_ablate.py --dry-run          (plan + estimate, no calls)
       python tools/exp_ablate.py --slots 3,4,5      (real run)
"""
import argparse
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

ARMS = {'A': {'USE_CHARACTER_BRIEFS': '0', 'USE_WRITERS_ROOM': '0'},
        'B': {'USE_CHARACTER_BRIEFS': '1', 'USE_WRITERS_ROOM': '0'},
        'C': {'USE_CHARACTER_BRIEFS': '1', 'USE_WRITERS_ROOM': '1'}}
# $ per run, from the 2026-11-22 production reports (script stages only)
EST = {'A': 0.30, 'B': 0.32, 'C': 0.55, 'pair': 0.04, 'voice': 0.03}
QUESTION = ('Which script makes the better audio drama episode: clearer to follow by ear, '
            'more gripping, and with characters that sound more distinct?')


def script_text(script, limit=9000):
    out = []
    for sc in script.get('scenes') or []:
        for l in sc.get('lines') or []:
            who = l.get('character') or l.get('type', '').upper()
            out.append(f"{who}: {l.get('content', '')}")
    return '\n'.join(out)[:limit]


def attribution_items(script, cast_names, n=30):
    """Up to n dialogue lines by main cast, evenly spread, names masked."""
    first = {c.split()[0].upper(): c for c in cast_names}
    lines = []
    for sc in script.get('scenes') or []:
        for l in sc.get('lines') or []:
            who = (l.get('character') or '').strip().upper().split()
            if l.get('type') == 'dialogue' and who and who[0] in first and len(l.get('content', '').split()) >= 4:
                lines.append((first[who[0]], l['content']))
    if len(lines) > n:
        step = len(lines) / n
        lines = [lines[int(i * step)] for i in range(n)]
    parts = [p for c in cast_names for p in c.split() if len(p) > 2]
    pat = re.compile(r'\b(' + '|'.join(map(re.escape, parts)) + r')\b', re.I) if parts else None
    return [(who, pat.sub('___', text) if pat else text) for who, text in lines]


def voice_attribution(script, cast):
    """T09b: share of masked lines a judge gives to the right speaker."""
    from story_os import llm
    names = [c['name'] for c in cast]
    items = attribution_items(script, names)
    if not items:
        return None
    profiles = '\n'.join(f"- {c['name']}: {c.get('role', '')}. {c.get('personality', '')}" for c in cast)
    numbered = '\n'.join(f'{i + 1}. {t}' for i, (_, t) in enumerate(items))
    raw = llm.complete('judge_a', 'You identify who speaks each line of an audio drama from '
                       'how they talk. Answer JSON only.',
                       f'CAST:\n{profiles}\n\nLINES (names removed):\n{numbered}\n\n'
                       f'Return JSON: {{"speakers": ["<cast name for line 1>", ...]}} '
                       f'with exactly {len(items)} names.', json=True, max_tokens=900, temperature=0)
    m = re.search(r'\{.*\}', raw, re.S)
    got = (json.loads(m.group(0)) if m else {}).get('speakers') or []
    ok = sum(1 for (who, _), g in zip(items, got) if str(g).strip().lower() == who.lower())
    return round(100 * ok / len(items), 1)


def fresh_copy(src: str, dst: str):
    from story_os import projects
    d_src, d_dst = projects.project_dir(src), projects.project_dir(dst)
    if d_dst.exists():
        shutil.rmtree(d_dst)
    shutil.copytree(d_src, d_dst, ignore=shutil.ignore_patterns('feed', 'cover.jpg'))
    cfg = json.loads((d_dst / 'project.json').read_text(encoding='utf-8'))
    cfg.update(project_id=dst, auto_approve=False)
    (d_dst / 'project.json').write_text(json.dumps(cfg, indent=2), encoding='utf-8')


def run_one(src, arm, slot, out_dir):
    from story_os import llm
    from story_os.produce import produce_episode
    from story_os import projects
    pid = f'ablate_tmp_{arm.lower()}{slot}'
    fresh_copy(src, pid)
    saved = {k: os.environ.get(k) for k in ARMS[arm]}
    os.environ.update(ARMS[arm])
    before = json.loads(json.dumps(llm.usage_totals))
    try:
        rep = produce_episode(pid, audio=False, stop_after='lint', episode_number=slot)
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    usage = {m: {k: v - before.get(m, {}).get(k, 0) for k, v in t.items()}
             for m, t in llm.usage_totals.items()}
    from config.paths import EPISODES_DIR
    eid = rep['episode_id']
    dest = out_dir / 'episodes' / f'{arm}{slot}_{eid}'
    shutil.move(str(Path(EPISODES_DIR) / eid), str(dest))
    shutil.rmtree(projects.project_dir(pid))
    script = json.loads((dest / 'structure.json').read_text(encoding='utf-8'))['script']
    return {'arm': arm, 'slot': slot, 'episode_id': eid, 'dir': str(dest.relative_to(ROOT)),
            'lint': rep.get('lint'), 'lint_rules': rep.get('lint_rules'),
            'originality': rep.get('originality'),
            'premise': ((rep['stages'].get('premises') or {}).get('chosen') or {}).get('logline'),
            'words': (rep['stages'].get('script') or {}).get('spoken_words'),
            'usage': usage, 'script': script}


def cost_usd(usage):
    # OpenRouter list prices per 1M tokens (in, out) as used in the reports; rough
    price = {'anthropic/claude-opus-5.5': (5, 25), 'anthropic/claude-sonnet-5.5': (3, 15),
             'openai/gpt-4.1': (2, 8), 'gpt-4.1': (2, 8)}
    return round(sum(price.get(m, (3, 15))[0] * u.get('prompt_tokens', 0) / 1e6
                     + price.get(m, (3, 15))[1] * u.get('completion_tokens', 0) / 1e6
                     for m, u in usage.items()), 3)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--source', default='static_at_mesquite_flats')
    ap.add_argument('--slots', default='3,4,5')
    ap.add_argument('--arms', default='A,B,C')
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()
    slots = [int(s) for s in args.slots.split(',')]
    arms = args.arms.split(',')
    pairs = [('B', 'A'), ('C', 'B')]
    est = (sum(EST[a] for a in arms) + EST['voice'] * len(arms) + EST['pair'] * len(pairs)) * len(slots)
    print(f'{len(slots)} slot(s) x {len(arms)} arm(s) = {len(slots) * len(arms)} scripts; '
          f'{len(slots) * len(pairs)} pairwise comparisons; estimate ~${est:.2f}')
    if args.dry_run:
        for s in slots:
            for a in arms:
                print(f'  slot E{s} arm {a}: {ARMS[a]}')
        return

    from story_os import judge, projects
    cast = json.loads((projects.project_dir(args.source) / 'bible.json').read_text(encoding='utf-8'))['cast']
    date = time.strftime('%Y-%m-%d')
    out = ROOT / 'experiments' / 'ablation' / date
    (out / 'episodes').mkdir(parents=True, exist_ok=True)
    runs = []
    for s in slots:
        for a in arms:
            print(f'--- slot E{s} arm {a}', flush=True)
            r = run_one(args.source, a, s, out)
            r['voice_attribution'] = voice_attribution(r['script'], cast)
            r['cost'] = cost_usd(r['usage'])
            runs.append(r)
            print(f"    words {r['words']} lint {r['lint']} voice {r['voice_attribution']}% "
                  f"cost ${r['cost']}", flush=True)
    comps = []
    by = {(r['arm'], r['slot']): r for r in runs}
    for s in slots:
        for x, y in pairs:
            if (x, s) in by and (y, s) in by:
                c = judge.compare(script_text(by[(x, s)]['script']), script_text(by[(y, s)]['script']),
                                  QUESTION)
                comps.append({'slot': s, 'a': x, 'b': y, **c})
                print(f'    E{s} {x} vs {y}: {c["winner"]}', flush=True)

    def mean(arm, key):
        v = [r[key] for r in runs if r['arm'] == arm and r.get(key) is not None]
        return round(sum(v) / len(v), 2) if v else None
    va = {a: mean(a, 'voice_attribution') for a in arms}
    cost = {a: mean(a, 'cost') for a in arms}
    bc = [c for c in comps if (c['a'], c['b']) == ('C', 'B') and c['winner'] in ('a', 'b')]
    c_wins = sum(1 for c in bc if c['winner'] == 'a')
    decision = {
        'character_briefs': ('keep' if va.get('B') is not None and va.get('A') is not None
                             and va['B'] - va['A'] >= 5 else 'disable'),
        'writers_room_default': ('on' if bc and c_wins / len(bc) >= 2 / 3
                                 and cost.get('C') and cost.get('B') and cost['C'] <= 2 * cost['B']
                                 else 'opt-in'),
    }
    for r in runs:
        r.pop('script')
    (out / 'results.json').write_text(json.dumps({'runs': runs, 'comparisons': comps,
                                                  'voice_attribution': va, 'cost': cost,
                                                  'decision': decision}, indent=2), encoding='utf-8')
    md = [f'# EXP-ABLATE {date}', '', f'Source show: `{args.source}` (throwaway copies). '
          f'Slots {slots}. Script only.', '',
          '| arm | voice attribution % (mean) | cost $/script | lint errors | words |', '|---|---|---|---|---|']
    for a in arms:
        rs = [r for r in runs if r['arm'] == a]
        md.append(f"| {a} | {va[a]} | {cost[a]} | {sum((r['lint'] or {}).get('error', 0) for r in rs)} | "
                  f"{mean(a, 'words')} |")
    md += ['', '| slot | pair | winner | wins a/b | ties |', '|---|---|---|---|---|']
    md += [f"| E{c['slot']} | {c['a']} vs {c['b']} | {c['winner']} | {c['wins_a']}/{c['wins_b']} | {c['ties']} |"
           for c in comps]
    md += ['', f"**Decision:** character briefs **{decision['character_briefs']}**; writers room default "
           f"**{decision['writers_room_default']}** (C won {c_wins}/{len(bc)} decided C-vs-B pairs).",
           '', 'Rules: briefs stay if B beats A on voice attribution by >= 5 points; writers room on '
           'by default if C wins >= 2/3 of decided pairs against B at <= 2x cost.']
    (out / 'report.md').write_text('\n'.join(md) + '\n', encoding='utf-8')
    print('\n'.join(md))


if __name__ == '__main__':
    main()
