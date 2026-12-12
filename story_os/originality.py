"""Originality and repetition metrics (QUALITY-002).

Owns ``data/projects/<id>/metrics/quality.jsonl`` (append-only; the last
record per episode wins). Character names are masked before n-gram work.
Thresholds come from tools/exp_orig.py (doc 07 §8 was not supplied).
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any, Dict, List

THRESHOLDS = {'self_repeat_4gram': 0.08, 'cross_episode_jaccard': 0.08,
              'slop_per_1k_words': 3.0, 'distinct_2_min': 0.55}
# Pairwise sameness vs any earlier episode. EXP-ORIG 2026-11-27 (experiments/originality/):
# n-gram overlap separates real pairs (<= 0.005) from copies (>= 0.16); opening flags copies
# that keep the opening (real pairs 0.0). Structure and contour do NOT separate (same-show
# episodes reach 0.6 structure), so they only flag when the text measures already did.
PAIR_THRESHOLDS = {'opening': 0.5, 'jaccard_4gram': 0.08, 'structure': 0.9, 'contour': 0.95}
CALIBRATION = 'EXP-ORIG 2026-11-27, 4 scripts (provisional: recalibrate as seasons grow)'
SLOP = ['a testament to', 'shiver down', 'shivers down', 'little did', 'tapestry of',
        'in that moment', 'the weight of', 'a wave of', 'barely above a whisper',
        'let out a breath', "didn't know she was holding", 'eyes widened',
        'time seemed to stop', 'something shifted', 'the air was thick',
        'a mix of', 'couldn\'t help but', 'it was as if', 'heart pounding']


def _text(script: Dict[str, Any], names: List[str]) -> str:
    t = ' '.join((l.get('content') or '') for sc in script.get('scenes') or []
                 for l in sc.get('lines') or [] if l.get('type') in ('dialogue', 'narration'))
    t = t.lower()
    for n in names:
        for part in n.lower().replace('.', '').split():
            if len(part) > 2:
                t = re.sub(rf'\b{re.escape(part)}\b', 'NAME', t)
    return t


def _ngrams(words: List[str], n: int) -> List[tuple]:
    return [tuple(words[i:i + n]) for i in range(len(words) - n + 1)]


def speaker_names(script: Dict[str, Any]) -> List[str]:
    """The script's own speaker labels (so renamed copies still mask)."""
    return sorted({(l.get('character') or '').strip() for sc in script.get('scenes') or []
                   for l in sc.get('lines') or [] if l.get('type') == 'dialogue'} - {''})


def _words(script: Dict[str, Any], names: List[str]) -> List[str]:
    return re.findall(r"[a-z']+|NAME", _text(script, list(names) + speaker_names(script)))


def _jac(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


OPENING_WORDS = 80
_EMO = re.compile(r"\b(no|please|god|help|stop|now|never|why|scared|afraid|sorry|love|"
                  r"hate|kill|dead|die|run|wait|listen|what|don't|can't)\b")


def structure_of(script: Dict[str, Any]) -> List[tuple]:
    """Per scene: speakers, size, cue share, narration share (bucketed)."""
    out = []
    for sc in script.get('scenes') or []:
        lines = sc.get('lines') or []
        n = len(lines) or 1
        spk = len({l.get('character') for l in lines if l.get('type') == 'dialogue'} - {None, ''})
        cues = sum(1 for l in lines if l.get('type') not in ('dialogue', 'narration'))
        narr = sum(1 for l in lines if l.get('type') == 'narration')
        out.append((min(spk, 4), min(n // 8, 5), round(2 * cues / n), round(2 * narr / n)))
    return out


def contour_of(script: Dict[str, Any], points: int = 10) -> List[float]:
    """Intensity per tenth of the episode: ! ? short lines and charged words."""
    lines = [(l.get('content') or '') for sc in script.get('scenes') or []
             for l in sc.get('lines') or [] if l.get('type') == 'dialogue']
    if not lines:
        return []
    def heat(s):
        w = s.split()
        return (s.count('!') + 0.5 * s.count('?') + (1 if 0 < len(w) <= 4 else 0)
                + len(_EMO.findall(s.lower()))) / max(1, len(w)) ** 0.5
    vals = [heat(s) for s in lines]
    out = []
    for i in range(points):
        lo = i * len(vals) // points
        chunk = vals[lo:max(lo + 1, (i + 1) * len(vals) // points)]
        out.append(sum(chunk) / len(chunk))
    return out


def _corr(a: List[float], b: List[float]) -> float:
    if len(a) != len(b) or len(a) < 3:
        return 0.0
    ma, mb = sum(a) / len(a), sum(b) / len(b)
    va = sum((x - ma) ** 2 for x in a) ** 0.5
    vb = sum((y - mb) ** 2 for y in b) ** 0.5
    if not va or not vb:
        return 0.0
    return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / (va * vb)


def pair_similarity(a: Dict[str, Any], b: Dict[str, Any], names: List[str] = ()) -> Dict[str, float]:
    """How alike two scripts are, four ways (doc 12 T09a)."""
    from difflib import SequenceMatcher
    wa, wb = _words(a, names), _words(b, names)
    return {
        'opening': round(_jac(set(_ngrams(wa[:OPENING_WORDS], 3)),
                              set(_ngrams(wb[:OPENING_WORDS], 3))), 3),
        'jaccard_4gram': round(_jac(set(_ngrams(wa, 4)), set(_ngrams(wb, 4))), 3),
        'jaccard_5gram': round(_jac(set(_ngrams(wa, 5)), set(_ngrams(wb, 5))), 3),
        'structure': round(SequenceMatcher(None, structure_of(a), structure_of(b),
                                           autojunk=False).ratio(), 3),
        'contour': round(_corr(contour_of(a), contour_of(b)), 3),
    }


def metrics(script: Dict[str, Any], names: List[str],
            previous: List[Dict[str, Any]] = ()) -> Dict[str, Any]:
    text = _text(script, list(names) + speaker_names(script))
    words = re.findall(r"[a-z']+|NAME", text)
    n = len(words) or 1
    bi = _ngrams(words, 2)
    four = _ngrams(words, 4)
    repeat4 = (len(four) - len(set(four))) / (len(four) or 1)
    slop_hits = {p: text.count(p) for p in SLOP if p in text}
    worst: Dict[str, float] = {'opening': 0.0, 'jaccard_4gram': 0.0, 'jaccard_5gram': 0.0,
                               'structure': 0.0, 'contour': 0.0}
    for prev in previous:
        for k, v in pair_similarity(script, prev, names).items():
            worst[k] = max(worst[k], v)
    m = {'words': n, 'distinct_2': round(len(set(bi)) / (len(bi) or 1), 3),
         'self_repeat_4gram': round(repeat4, 3),
         'slop_per_1k_words': round(1000 * sum(slop_hits.values()) / n, 2),
         'slop_hits': slop_hits, 'cross_episode_jaccard': worst['jaccard_5gram'],
         'cross_episode': worst}
    flags = []
    if m['self_repeat_4gram'] > THRESHOLDS['self_repeat_4gram']:
        flags.append('self_repetition')
    if m['cross_episode_jaccard'] > THRESHOLDS['cross_episode_jaccard']:
        flags.append('similar_to_previous_episode')
    text_hit = False
    for k, flag in (('opening', 'same_opening'), ('jaccard_4gram', 'shared_4grams')):
        if previous and worst[k] > PAIR_THRESHOLDS[k]:
            flags.append(flag)
            text_hit = True
    for k, flag in (('structure', 'same_structure'), ('contour', 'same_emotional_contour')):
        if text_hit and worst[k] > PAIR_THRESHOLDS[k]:      # corroborating only
            flags.append(flag)
    if m['slop_per_1k_words'] > THRESHOLDS['slop_per_1k_words']:
        flags.append('cliche_density')
    if m['distinct_2'] < THRESHOLDS['distinct_2_min']:
        flags.append('low_lexical_variety')
    m['flags'] = flags
    m['thresholds'] = CALIBRATION
    return m


def record(project_id: str, episode_id: str, data: Dict[str, Any]) -> Path:
    from story_os.projects import project_dir
    p = project_dir(project_id) / 'metrics' / 'quality.jsonl'
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, 'a', encoding='utf-8') as f:
        f.write(json.dumps({'episode_id': episode_id, 'at': time.time(), **data}) + '\n')
    return p
