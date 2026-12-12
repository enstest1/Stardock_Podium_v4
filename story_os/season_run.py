"""produce-season: several episodes in a row, approved when every check passes.

Each episode is produced, checked with the auto-approval gate
(``approval.objective_checks``: lint, originality, canon extraction, audio
lines and loudness) and approved, so the next one is written from its canon.
The run stops at the first episode that fails a check (left as a draft for
the user), at an error (resume it with ``produce-episode --resume``), or when
the season plan has no planned episodes left. Listening copies go to one
folder (the Desktop by default) as ``<n>_<Title>.mp3``.

It refuses to start while an earlier episode of the project is still a draft:
the next episode would be written without that episode's facts.
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional


def _episodes_dir() -> Path:
    from config.paths import EPISODES_DIR
    return Path(EPISODES_DIR)


def project_episodes(project_id: str) -> List[Dict[str, Any]]:
    out = []
    for f in _episodes_dir().glob('*/structure.json'):
        try:
            s = json.loads(f.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if s.get('project_id') == project_id:
            out.append({'episode_id': s.get('episode_id') or f.parent.name,
                        'episode_number': s.get('episode_number'), 'title': s.get('title', ''),
                        'status': s.get('status', 'draft')})
    return sorted(out, key=lambda e: e['episode_number'] or 0)


def planned_left(project_id: str) -> Optional[int]:
    """Planned (unwritten) episodes in the latest season plan; None if the project has none."""
    from story_os.roadmap import load_roadmap
    from story_os.projects import project_dir
    d = project_dir(project_id) / 'seasons'
    seasons = sorted(int(p.name) for p in d.iterdir() if p.name.isdigit()) if d.exists() else []
    for season in reversed(seasons):
        rm = load_roadmap(project_id, season)
        if rm is not None:
            return sum(1 for m in rm.milestones if m.status == 'planned')
    return None


def listening_name(number: Any, title: str) -> str:
    safe = re.sub(r'[^A-Za-z0-9]+', '_', title or 'Episode').strip('_')
    return f'{number}_{safe}.mp3'


def produce_season(project_id: str, episodes: int, *, minutes: Optional[int] = None,
                   copy_to: Optional[Path] = None,
                   produce: Optional[Callable[..., Dict[str, Any]]] = None,
                   approve: Optional[Callable[[str], Dict[str, Any]]] = None,
                   log: Callable[[str], None] = print) -> Dict[str, Any]:
    from story_os.approval import objective_checks
    if produce is None:
        from story_os.produce import produce_episode as produce
    if approve is None:
        from story_os.approval import approve
    result: Dict[str, Any] = {'project_id': project_id, 'episodes': [], 'stopped': None, 'ok': True}

    drafts = [e for e in project_episodes(project_id) if e['status'] != 'approved']
    if drafts:
        names = ', '.join(f"{e['episode_number']} {e['title']!r} ({e['episode_id']})" for e in drafts)
        result.update(ok=False, stopped=f'not approved yet: {names}. Listen, then approve-episode '
                                        f'(or unapprove/redo it) before producing more.')
        log(result['stopped'])
        return result

    for i in range(episodes):
        left = planned_left(project_id)
        if left == 0:
            result['stopped'] = 'season plan complete: plan the next season with plan-project-season'
            log(result['stopped'])
            break
        log(f'--- episode {i + 1}/{episodes}' + (f' ({left} planned left in the season)' if left else ''))
        try:
            rep = produce(project_id, minutes=minutes, audio=True)
        except Exception as e:  # the job is resumable; say how
            result.update(ok=False, stopped=f'error: {e}. Resume with produce-episode {project_id} '
                                            f'--resume <episode id>.')
            log(result['stopped'])
            break
        eid = rep.get('episode_id')
        ok, why = objective_checks(rep)
        row = {'episode_id': eid, 'checks_ok': ok, 'why': why,
               'llm_usage': rep.get('llm_usage'), 'audio': (rep.get('stages') or {}).get('audio')}
        if not ok:
            row['status'] = 'draft'
            result['episodes'].append(row)
            result.update(ok=False, stopped=f'{eid} failed checks: {"; ".join(why)}. It stays a draft.')
            log(result['stopped'])
            break
        if not rep.get('auto_approved'):
            approve(eid)
        row['status'] = 'approved'
        info = next((e for e in project_episodes(project_id) if e['episode_id'] == eid), {})
        row.update(episode_number=info.get('episode_number'), title=info.get('title'))
        audio = _episodes_dir() / eid / 'audio' / 'full_episode.mp3'
        if copy_to and audio.exists():
            dest = Path(copy_to) / listening_name(row['episode_number'], row['title'])
            shutil.copyfile(audio, dest)
            row['listening_copy'] = str(dest)
        result['episodes'].append(row)
        log(f"    {row['episode_number']} {row['title']!r} {eid}: approved"
            + (f" -> {row['listening_copy']}" if row.get('listening_copy') else ''))
    return result
