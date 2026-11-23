"""Episode approval (PLAN-002): draft canon -> canon, roadmap status, replan.

``approve`` is what ``approve-episode`` and auto-approval both call.
``unapprove`` puts an approved episode's canon back to draft so its script
can be edited; roadmap changes made by the replan stay (they are versioned:
``restore_roadmap`` brings an older plan back).
"""
import logging
from typing import Any, Dict, List, Tuple

logger = logging.getLogger(__name__)


def _load(episode_id: str):
    from story_structure import get_episode
    from story_os.canon_store import CanonStore
    ep = get_episode(episode_id)
    if not ep:
        raise RuntimeError(f'Episode not found: {episode_id}')
    store = CanonStore.for_episode(ep)
    if store is None:
        raise RuntimeError(f'No canon ledger for {episode_id}')
    return ep, store


def _save_status(ep: Dict[str, Any], status: str) -> None:
    if ep.get('status') != status:
        from story_structure import get_story_structure
        ep['status'] = status
        get_story_structure()._save_episode(ep)


def approve(episode_id: str, replan: bool = True) -> Dict[str, Any]:
    from story_os.canon_extract import approve_episode
    from story_os.roadmap import load_roadmap, mark_episode, replan_season
    ep, store = _load(episode_id)
    approve_episode(store, episode_id)
    pid = ep.get('project_id')
    season = int(ep.get('season_number') or 1)
    n = int(ep.get('episode_number') or 1)
    out: Dict[str, Any] = {'episode_id': episode_id}
    if pid:
        rm = load_roadmap(pid, season)
        out['roadmap_version_before'] = rm.version if rm else None
        mark_episode(pid, season, n, 'approved')
        if replan:
            out['replan'] = replan_season(pid, season, n)
    _save_status(ep, 'approved')
    out['events'] = len(store.query('events'))
    out['promises'] = len(store.query('promises'))
    return out


def unapprove(episode_id: str) -> Dict[str, Any]:
    from story_os.roadmap import mark_episode
    ep, store = _load(episode_id)
    store.set_status(episode_id, 'draft')
    store.rebuild_index()
    if ep.get('project_id'):
        mark_episode(ep['project_id'], int(ep.get('season_number') or 1),
                     int(ep.get('episode_number') or 1), 'written')
    _save_status(ep, 'draft')
    return {'episode_id': episode_id, 'events': len(store.query('events'))}


def objective_checks(report: Dict[str, Any]) -> Tuple[bool, List[str]]:
    """Auto-approval gate: every objective check in a production report passed.

    Rights (commercial clearance) is a publishing gate, not a story gate, so
    it does not block approval.
    """
    why = []
    st = report.get('stages') or {}
    lint = report.get('lint') or {}
    if lint.get('error'):
        why.append(f"lint: {lint['error']} error(s) {report.get('lint_rules')}")
    if (report.get('originality') or {}).get('flags'):
        why.append(f"originality flags: {report['originality']['flags']}")
    if 'extract' not in st:
        why.append('canon extraction did not run')
    a = st.get('audio')
    if a is not None:
        if a.get('lines_failed'):
            why.append(f"audio: {a['lines_failed']} line(s) failed")
        if not (a.get('loudness') or {}).get('ok', False):
            why.append('audio: loudness check failed')
    return (not why), why
