"""A project's next episode is numbered after its existing ones (not 1 again)."""
import json
from pathlib import Path

from story_structure import StoryStructure


def _write(ep_root: Path, eid: str, **fields):
    d = ep_root / eid
    d.mkdir(parents=True)
    (d / 'structure.json').write_text(json.dumps({'episode_id': eid, **fields}), encoding='utf-8')


def test_list_episodes_carries_project_id_for_numbering(tmp_path):
    _write(tmp_path, 'ep_a', project_id='show_x', season_number=1, episode_number=1)
    _write(tmp_path, 'ep_b', project_id='show_x', season_number=1, episode_number=2)
    _write(tmp_path, 'ep_c', project_id='show_y', season_number=1, episode_number=7)
    ss = object.__new__(StoryStructure)
    ss.episodes_dir = tmp_path
    eps = ss.list_episodes()
    mine = [e for e in eps if e.get('project_id') == 'show_x']
    assert sorted(e['episode_number'] for e in mine) == [1, 2]
    assert 1 + max(e['episode_number'] for e in mine) == 3   # what produce/_choose_premise compute
