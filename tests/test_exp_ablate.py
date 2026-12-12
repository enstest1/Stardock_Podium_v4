"""EXP-ABLATE measure-only: runs rebuilt from saved episodes, per-run usage."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load():
    spec = importlib.util.spec_from_file_location('exp_ablate', ROOT / 'tools' / 'exp_ablate.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _episode(out, name, usage, words=500):
    d = out / 'episodes' / name
    d.mkdir(parents=True)
    rep = {'episode_id': name.split('_', 1)[1], 'lint': {'error': 0}, 'lint_rules': [],
           'originality': {}, 'stages': {'script': {'spoken_words': words}}, 'llm_usage': usage}
    (d / 'production_report.json').write_text(json.dumps(rep), encoding='utf-8')
    (d / 'structure.json').write_text(json.dumps({'script': {'scenes': []}}), encoding='utf-8')


def test_cumulative_usage_becomes_per_run(tmp_path, monkeypatch):
    e = _load()
    monkeypatch.setattr(e, 'ROOT', tmp_path)
    import story_os.llm as llm
    monkeypatch.setattr(llm, 'resolve', lambda role, path=None: {'model': 'judge'})
    u = lambda c, p: {'calls': c, 'prompt_tokens': p, 'completion_tokens': p}  # noqa: E731
    # A: 6 writer calls; then A's attribution call (judge, 1000) lands in B's diff;
    # C has 4 judge calls of its own plus B's attribution call (1000)
    _episode(tmp_path, 'A3_ep_a', {'w': u(6, 600)})
    _episode(tmp_path, 'B3_ep_b', {'w': u(12, 1300), 'judge': u(1, 1000)})
    _episode(tmp_path, 'C3_ep_c', {'w': u(20, 2100), 'judge': u(6, 3000)})
    runs = e.load_runs(tmp_path, [3], ['A', 'B', 'C'])
    us = {r['arm']: r['usage'] for r in runs}
    assert us['A'] == {'w': u(6, 600)}
    assert us['B'] == {'w': u(6, 700)}            # attribution call removed
    assert us['C']['w'] == u(8, 800)
    assert us['C']['judge'] == u(4, 1000)         # 5 calls / 2000 less one attribution


def test_runs_json_usage_wins(tmp_path, monkeypatch):
    e = _load()
    monkeypatch.setattr(e, 'ROOT', tmp_path)
    _episode(tmp_path, 'A3_ep_a', {'w': {'calls': 99, 'prompt_tokens': 1, 'completion_tokens': 1}})
    own = {'w': {'calls': 2, 'prompt_tokens': 5, 'completion_tokens': 5}}
    (tmp_path / 'runs.json').write_text(json.dumps([{'arm': 'A', 'slot': 3, 'usage': own}]),
                                        encoding='utf-8')
    runs = e.load_runs(tmp_path, [3], ['A'])
    assert runs[0]['usage'] == own and 'usage_note' not in runs[0]


def test_fresh_copy_renames_project_everywhere(tmp_path, monkeypatch):
    e = _load()
    from story_os import projects
    monkeypatch.setattr(projects, 'project_dir', lambda pid: tmp_path / pid)
    src = tmp_path / 'show'
    (src / 'seasons' / '1').mkdir(parents=True)
    (src / 'project.json').write_text(json.dumps({'project_id': 'show', 'auto_approve': True}))
    (src / 'seasons' / '1' / 'roadmap.json').write_text(json.dumps({'project_id': 'show', 'milestones': []}))
    e.fresh_copy('show', 'tmp1')
    assert json.loads((tmp_path / 'tmp1' / 'project.json').read_text()) == {'project_id': 'tmp1',
                                                                           'auto_approve': False}
    rm = json.loads((tmp_path / 'tmp1' / 'seasons' / '1' / 'roadmap.json').read_text())
    assert rm['project_id'] == 'tmp1'
    assert json.loads((src / 'seasons' / '1' / 'roadmap.json').read_text())['project_id'] == 'show'
