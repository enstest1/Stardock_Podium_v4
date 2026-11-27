"""EXP-ORIG: calibrate the cross-episode sameness thresholds (doc 12 T09a).

Offline, no LLM. Pairs:
  pass    - different shows; same show, different episode
  retake  - the same season beat written twice independently (informational)
  flag    - a copy with every name changed; the same with scenes shuffled;
            half of one episode pasted onto half of another
Each threshold is set halfway between the highest "pass" score and the lowest
"flag" score when the two separate; otherwise the measure is reported as
not separating and is not used to flag.

Usage: python tools/exp_orig.py   -> experiments/originality/<date>/report.md + results.json
"""
import copy
import itertools
import json
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from story_os.originality import pair_similarity, speaker_names  # noqa: E402

KEYS = ['opening', 'jaccard_4gram', 'jaccard_5gram', 'structure', 'contour']
NEW_NAMES = ['Quinn Albright', 'Rosa Teague', 'Marcus Vell', 'Ilse Dorran', 'Teo Barros',
             'June Halloway', 'Ansel Ruiz', 'Petra Nakai', 'Hollis Grange', 'Wren Castillo']


def load_scripts():
    out = {}
    for f in sorted(list((ROOT / 'episodes').glob('*/structure.json'))
                    + list((ROOT / 'backups' / 'discarded_episodes').glob('*/structure.json'))):
        d = json.loads(f.read_text(encoding='utf-8'))
        s = d.get('script') or {}
        sp = f.parent / 'script.json'
        if not s.get('scenes') and sp.exists():
            s = json.loads(sp.read_text(encoding='utf-8'))
        if sum(1 for sc in s.get('scenes') or [] for l in sc.get('lines') or []
               if l.get('type') == 'dialogue') < 20:
            continue          # legacy scripts parsed as all-'description' carry no dialogue
        show = d.get('project_id') or d.get('series') or '?'
        if 'Star Trek' in str(show) or show == 'Main Series':
            show = 'legacy_trek'
        out[f.parent.name] = {'show': show, 'title': str(d.get('title') or '')[:40],
                              'beat': (d.get('arc_slot') or {}).get('episode_number'),
                              'script': s}
    return out


def renamed(script, rng):
    s = copy.deepcopy(script)
    names = speaker_names(s)
    pool = NEW_NAMES[:]
    rng.shuffle(pool)
    m = {}
    for i, n in enumerate(names):
        new = pool[i % len(pool)]
        m[n] = new.upper() if n.isupper() else new
        for a, b in zip(n.replace('.', '').split(), new.split()):
            if len(a) > 2:
                m[a.title()] = b
                m[a.upper()] = b.upper()
    keys = sorted(m, key=len, reverse=True)
    for sc in s.get('scenes') or []:
        for ln in sc.get('lines') or []:
            if ln.get('character') in m:
                ln['character'] = m[ln['character']]
            t = ln.get('content') or ''
            for k in keys:
                t = t.replace(k, m[k])
            ln['content'] = t
    return s


def shuffled(script, rng):
    s = renamed(script, rng)
    rng.shuffle(s['scenes'])
    return s


def half_paste(a, b):
    sa, sb = a.get('scenes') or [], b.get('scenes') or []
    return {'scenes': copy.deepcopy(sa[:max(1, len(sa) // 2)]) + copy.deepcopy(sb[len(sb) // 2:])}


def main():
    rng = random.Random(7)
    eps = load_scripts()
    rows = []
    for (ia, a), (ib, b) in itertools.combinations(eps.items(), 2):
        if a['show'] != b['show']:
            cls = 'pass:different_show'
        elif a['beat'] and a['beat'] == b['beat']:
            cls = 'retake:same_beat'
        else:
            cls = 'pass:same_show'
        rows.append({'class': cls, 'a': ia, 'b': ib, **pair_similarity(a['script'], b['script'])})
    ids = list(eps)
    for i, (eid, e) in enumerate(eps.items()):
        for cls, fake in (('flag:renamed_copy', renamed(e['script'], rng)),
                          ('flag:renamed_shuffled', shuffled(e['script'], rng))):
            rows.append({'class': cls, 'a': eid, 'b': f'{eid}*', **pair_similarity(fake, e['script'])})
        other = eps[ids[(i + 1) % len(ids)]]['script']
        rows.append({'class': 'flag:half_pasted', 'a': eid, 'b': f'{eid}+half',
                     **pair_similarity(half_paste(e['script'], other), e['script'])})

    cal = {}
    for k in KEYS:
        hi_pass = max(r[k] for r in rows if r['class'].startswith('pass'))
        flags = [r[k] for r in rows if r['class'].startswith('flag')]
        lo_flag = min(flags)
        sep = lo_flag > hi_pass
        cal[k] = {'max_pass': hi_pass, 'min_flag': lo_flag, 'separates': sep,
                  'threshold': round((hi_pass + lo_flag) / 2, 3) if sep else None,
                  'flag_recall_at_threshold': None}
        # for measures that do not fully separate: how many flags sit above max_pass
        cal[k]['flags_above_max_pass'] = f"{sum(1 for v in flags if v > hi_pass)}/{len(flags)}"

    date = time.strftime('%Y-%m-%d')
    out = ROOT / 'experiments' / 'originality' / date
    out.mkdir(parents=True, exist_ok=True)
    (out / 'results.json').write_text(json.dumps({'episodes': {k: {x: v[x] for x in ('show', 'title', 'beat')}
                                                               for k, v in eps.items()},
                                                  'rows': rows, 'calibration': cal}, indent=2),
                                      encoding='utf-8')
    md = [f'# EXP-ORIG {date}', '',
          f'{len(eps)} real scripts, {len(rows)} pairs. Offline; no LLM.', '',
          '## Calibration', '', '| measure | max on pass pairs | min on flag pairs | separates | threshold | flags above max pass |',
          '|---|---|---|---|---|---|']
    for k, c in cal.items():
        md.append(f"| {k} | {c['max_pass']} | {c['min_flag']} | {'yes' if c['separates'] else 'no'} | "
                  f"{c['threshold'] if c['threshold'] is not None else '-'} | {c['flags_above_max_pass']} |")
    md += ['', '## By class (mean / max)', '', '| class | n | ' + ' | '.join(KEYS) + ' |',
           '|---|---|' + '---|' * len(KEYS)]
    for cls in sorted({r['class'] for r in rows}):
        rs = [r for r in rows if r['class'] == cls]
        md.append(f'| {cls} | {len(rs)} | ' + ' | '.join(
            f"{sum(r[k] for r in rs) / len(rs):.3f} / {max(r[k] for r in rs):.3f}" for k in KEYS) + ' |')
    md += ['', '## Retakes (same beat written twice)', '']
    for r in rows:
        if r['class'].startswith('retake'):
            md.append(f"- {r['a']} vs {r['b']}: " + ', '.join(f'{k} {r[k]}' for k in KEYS))
    (out / 'report.md').write_text('\n'.join(md) + '\n', encoding='utf-8')
    print('\n'.join(md))


if __name__ == '__main__':
    main()
