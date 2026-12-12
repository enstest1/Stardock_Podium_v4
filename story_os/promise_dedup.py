"""Duplicate story promises (open questions) are merged, not tracked twice.

Word overlap only shortlists a pair; a judge decides whether two questions
really ask the same thing ("where did Margaret go?" and "how does Margaret's
log hold Della's handwriting?" share words but are different mysteries).
Near-identical wording (Jaccard >= HIGH) merges without asking.
"""
import json
import logging
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

LOW, HIGH = 0.25, 0.7
_STOP = set('''a an the and or but if of to in on at by for from with without into
about is are was were be been being do does did what who whom whose which why how
when where whether this that these those it its he him his she her they them their
we you i me my our your can could would should will shall may might must just
really still now then than there here so not no as after before again'''.split())

Judge = Callable[[str, str], bool]


def _words(s: str) -> set:
    out = set()
    for w in re.findall(r"[a-z0-9]+", s.lower().replace("'s", '')):
        if w in _STOP or len(w) < 2:
            continue
        for suf in ('ing', 'ed', 'es', 's'):
            if len(w) > len(suf) + 2 and w.endswith(suf):
                w = w[:-len(suf)]
                break
        out.add(w)
    return out


def jaccard(a: str, b: str) -> float:
    wa, wb = _words(a), _words(b)
    return len(wa & wb) / len(wa | wb) if wa and wb else 0.0


def same_question(a: str, b: str) -> bool:
    """LLM judge: do two story questions ask the same thing?"""
    from story_os import llm
    system = ('You compare two open story questions from a serialized drama. '
              'They are the SAME only if answering one fully answers the other. '
              'Related questions about the same character are NOT the same. '
              'Answer JSON only: {"same": true|false}')
    try:
        raw = llm.complete('judge_a', system, f'A: {a}\nB: {b}', json=True,
                           max_tokens=60, temperature=0)
        m = re.search(r'\{.*\}', raw, re.S)
        return bool(json.loads(m.group(0) if m else raw).get('same'))
    except Exception as e:                      # unsure -> keep both
        logger.warning('Promise duplicate judge failed (%s); keeping both.', e)
        return False


def find_duplicate(statement: str, existing: List[Dict[str, Any]],
                   judge: Judge = same_question) -> Optional[Dict[str, Any]]:
    """The existing promise ``statement`` duplicates, or None."""
    scored = sorted(((jaccard(statement, p['statement']), p) for p in existing),
                    key=lambda t: -t[0])
    for score, p in scored:
        if score < LOW:
            break
        if score >= HIGH or judge(statement, p['statement']):
            return p
    return None


def plan_merges(promises: List[Dict[str, Any]],
                judge: Judge = same_question) -> List[Tuple[Dict[str, Any], Dict[str, Any]]]:
    """(duplicate, keep) pairs; the earliest-planted promise is kept."""
    kept: List[Dict[str, Any]] = []
    pairs = []
    for p in promises:
        d = find_duplicate(p['statement'], kept, judge)
        if d is None:
            kept.append(p)
        else:
            pairs.append((p, d))
    return pairs


def dedupe_store(store, apply: bool = False, judge: Judge = same_question):
    open_p = store.open_promises(horizons=('episode', 'season', 'series'))
    pairs = plan_merges(open_p, judge)
    if apply:
        for dup, keep in pairs:
            store.merge('promises', dup['promise_id'], keep['promise_id'],
                        f"duplicate of {keep['promise_id']}")
        if pairs:
            store.rebuild_index()
    return pairs
