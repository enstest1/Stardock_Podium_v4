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
       python tools/exp_ablate.py --measure experiments/ablation/2026-11-27
           (score scripts already written: no new scripts, judge calls only)

Each generated run is saved to runs.json as soon as it finishes, so a failure
while measuring never loses the scripts; --measure picks them up again.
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
from dotenv import load_dotenv  # noqa: E402
load_dotenv(ROOT / '.env')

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
    # every saved file that names the source project must name the copy: a
    # roadmap that still said the source was saved back into the real show
    # (2026-11-27 run marked the real episodes 4 and 5 'written')
    for f in d_dst.rglob('*.json'):
        try:
            data = json.loads(f.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and data.get('project_id') == src:
            data['project_id'] = dst
            if f == d_dst / 'project.json':
                data['auto_approve'] = False
            f.write_text(json.dumps(data, indent=2), encoding='utf-8')


def _cleanup(pid):
    """Remove a throwaway project and any episode it left in episodes/."""
    from config.paths import EPISODES_DIR
    from story_os import projects
    for f in Path(EPISODES_DIR).glob('*/structure.json'):
        try:
            if json.loads(f.read_text(encoding='utf-8')).get('project_id') == pid:
                shutil.rmtree(f.parent)
        except (OSError, ValueError):
            pass
    if projects.project_dir(pid).exists():
        shutil.rmtree(projects.project_dir(pid))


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
    except Exception:
        _cleanup(pid)
        raise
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
    # OpenRouter list prices checked 2026-12-11
    price = {'anthropic/claude-fable-5.2': (8, 40), 'anthropic/claude-opus-5.5': (4, 20),
             'anthropic/claude-sonnet-5.5': (2, 10),
             'google/gemini-3.8-flash': (0.83, 4.12), 'google/gemini-3.1-pro-preview': (2, 12),
             'openai/gpt-4.1': (2, 8), 'gpt-4.1': (2, 8)}
    return round(sum(price.get(m, (3, 15))[0] * u.get('prompt_tokens', 0) / 1e6
                     + price.get(m, (3, 15))[1] * u.get('completion_tokens', 0) / 1e6
                     for m, u in usage.items()), 3)


RUN_KEYS = ('arm', 'slot', 'episode_id', 'dir', 'lint', 'lint_rules', 'originality',
            'premise', 'words', 'usage')


def save_runs(out, runs):
    (out / 'runs.json').write_text(json.dumps([{k: r.get(k) for k in RUN_KEYS} for r in runs],
                                              indent=2), encoding='utf-8')


def load_runs(out, slots, arms):
    """Rebuild runs from an experiment folder's episodes/<arm><slot>_<id> dirs.

    Usage comes from runs.json when present. Reports written before
    2026-12-11 hold process-cumulative usage: per-run usage is then the
    difference from the previous run (order: slot, then arm), less the previous
    run's voice-attribution call (judge_a), which ran in between.
    """
    saved = {}
    if (out / 'runs.json').exists():
        saved = {(r['arm'], r['slot']): r for r in json.loads((out / 'runs.json').read_text(encoding='utf-8'))}
    runs = []
    for s in slots:
        for a in arms:
            hits = sorted((out / 'episodes').glob(f'{a}{s}_ep_*'))
            if not hits:
                print(f'  missing: arm {a} slot E{s}')
                continue
            d = hits[-1]
            rep = json.loads((d / 'production_report.json').read_text(encoding='utf-8'))
            st = json.loads((d / 'structure.json').read_text(encoding='utf-8'))
            runs.append({'arm': a, 'slot': s, 'episode_id': rep['episode_id'],
                         'dir': str(d.relative_to(ROOT)).replace('\\', '/'),
                         'lint': rep.get('lint'), 'lint_rules': rep.get('lint_rules'),
                         'originality': rep.get('originality'),
                         'premise': ((rep['stages'].get('premises') or {}).get('chosen') or {}).get('logline'),
                         'words': (rep['stages'].get('script') or {}).get('spoken_words'),
                         'usage': (saved.get((a, s)) or {}).get('usage'),
                         '_cumulative': rep.get('llm_usage') or {}, 'script': st['script']})
    if all(r['usage'] is not None for r in runs):
        return runs
    from story_os.llm import resolve
    jm = resolve('judge_a')['model']
    prev = {}
    for r in runs:
        cur = r['_cumulative']
        r['usage'] = {m: {k: v - prev.get(m, {}).get(k, 0) for k, v in t.items()} for m, t in cur.items()}
        r['usage'] = {m: u for m, u in r['usage'].items() if u.get('calls', 0) > 0}
        prev = cur
    # arms A and B make no judge_a calls of their own: what they show is the
    # previous run's attribution call; C's premise contest does use judge_a.
    voice = [r['usage'].pop(jm) for r in runs[1:] if r['arm'] in ('A', 'B') and jm in r['usage']]
    if voice:
        avg = {k: sum(v[k] for v in voice) / len(voice) for k in voice[0]}
        for r in runs[1:]:
            if r['arm'] == 'C' and jm in r['usage']:
                r['usage'][jm] = {k: max(0, round(v - avg.get(k, 0))) for k, v in r['usage'][jm].items()}
    for r in runs:
        r['usage_note'] = 'derived from cumulative report usage'
    return runs


def measure(runs, cast, out, source, slots, arms, date):
    from story_os import judge
    pairs = [('B', 'A'), ('C', 'B')]
    errors = []
    for r in runs:
        r['cost'] = cost_usd(r['usage'])
        if r.get('voice_attribution') is None:
            try:
                r['voice_attribution'] = voice_attribution(r['script'], cast)
            except Exception as e:  # keep going: the report says what failed
                r['voice_attribution'] = None
                errors.append(f"voice {r['arm']}{r['slot']}: {e}")
        print(f"    {r['arm']}{r['slot']}: words {r['words']} lint {r['lint']} "
              f"voice {r['voice_attribution']}% cost ${r['cost']}", flush=True)
    comps = []
    by = {(r['arm'], r['slot']): r for r in runs}
    for s in slots:
        for x, y in pairs:
            if (x, s) in by and (y, s) in by:
                try:
                    c = judge.compare(script_text(by[(x, s)]['script']), script_text(by[(y, s)]['script']),
                                      QUESTION)
                except Exception as e:
                    errors.append(f'compare E{s} {x} vs {y}: {e}')
                    continue
                comps.append({'slot': s, 'a': x, 'b': y, **c})
                print(f'    E{s} {x} vs {y}: {c["winner"]} {c["by_judge"]}', flush=True)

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
    if errors:
        decision = {k: 'undecided (measurement errors)' for k in decision}
    plain = [{k: v for k, v in r.items() if k not in ('script', '_cumulative')} for r in runs]
    (out / 'results.json').write_text(json.dumps({'runs': plain, 'comparisons': comps,
                                                  'voice_attribution': va, 'cost': cost,
                                                  'decision': decision, 'errors': errors}, indent=2),
                                      encoding='utf-8')
    md = [f'# EXP-ABLATE {date}', '', f'Source show: `{source}` (throwaway copies). '
          f'Slots {slots}. Script only.', '',
          '| arm | voice attribution % (mean) | cost $/script | lint errors | words |', '|---|---|---|---|---|']
    for a in arms:
        rs = [r for r in runs if r['arm'] == a]
        md.append(f"| {a} | {va[a]} | {cost[a]} | {sum((r['lint'] or {}).get('error', 0) for r in rs)} | "
                  f"{mean(a, 'words')} |")
    md += ['', '| slot | pair | winner (arm) | wins first/second | ties | judges |', '|---|---|---|---|---|---|']
    md += [f"| E{c['slot']} | {c['a']} vs {c['b']} | {c.get(c['winner'], c['winner'])} | {c['wins_a']}/{c['wins_b']} | {c['ties']} | "
           f"{', '.join(f'{k}: {v}' for k, v in c['by_judge'].items())} |" for c in comps]
    md += ['', f"**Decision:** character briefs **{decision['character_briefs']}**; writers room default "
           f"**{decision['writers_room_default']}** (C won {c_wins}/{len(bc)} decided C-vs-B pairs).",
           '', 'Rules: briefs stay if B beats A on voice attribution by >= 5 points; writers room on '
           'by default if C wins >= 2/3 of decided pairs against B at <= 2x cost.']
    if any(r.get('usage_note') for r in runs):
        md += ['', 'Cost: per-run usage derived from cumulative production reports (see load_runs).']
    if errors:
        md += ['', '## Measurement errors', ''] + [f'- {e}' for e in errors]
    (out / 'report.md').write_text('\n'.join(md) + '\n', encoding='utf-8')
    print('\n'.join(md))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--source', default='static_at_mesquite_flats')
    ap.add_argument('--slots', default='3,4,5')
    ap.add_argument('--arms', default='A,B,C')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--measure', help='experiment folder whose scripts to score (no new scripts)')
    args = ap.parse_args()
    slots = [int(s) for s in args.slots.split(',')]
    arms = args.arms.split(',')
    n_pairs = 2
    est = (sum(EST[a] for a in arms) + EST['voice'] * len(arms) + EST['pair'] * n_pairs) * len(slots)
    if args.measure:
        est = (EST['voice'] * len(arms) + EST['pair'] * n_pairs) * len(slots)
    print(f'{len(slots)} slot(s) x {len(arms)} arm(s) = {len(slots) * len(arms)} scripts; '
          f'{len(slots) * n_pairs} pairwise comparisons; estimate ~${est:.2f}')
    if args.dry_run:
        for s in slots:
            for a in arms:
                print(f'  slot E{s} arm {a}: {ARMS[a]}')
        return

    from story_os import projects
    cast = json.loads((projects.project_dir(args.source) / 'bible.json').read_text(encoding='utf-8'))['cast']
    if args.measure:
        out = (ROOT / args.measure).resolve()
        runs = load_runs(out, slots, arms)
        measure(runs, cast, out, args.source, slots, arms, out.name)
        return
    date = time.strftime('%Y-%m-%d')
    out = ROOT / 'experiments' / 'ablation' / date
    (out / 'episodes').mkdir(parents=True, exist_ok=True)
    runs = []
    for s in slots:
        for a in arms:
            print(f'--- slot E{s} arm {a}', flush=True)
            runs.append(run_one(args.source, a, s, out))
            save_runs(out, runs)
    measure(runs, cast, out, args.source, slots, arms, date)


if __name__ == '__main__':
    main()
