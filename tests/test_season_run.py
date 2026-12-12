"""produce-season: approve-as-you-go, stop on failed checks, drafts, season end."""
import json

import pytest

from story_os import season_run


@pytest.fixture
def world(tmp_path, monkeypatch):
    eps = tmp_path / 'episodes'
    eps.mkdir()
    monkeypatch.setattr(season_run, '_episodes_dir', lambda: eps)
    state = {'left': 3, 'n': 0, 'approved': []}
    monkeypatch.setattr(season_run, 'planned_left', lambda pid: state['left'])

    def write(eid, n, status='draft'):
        d = eps / eid
        (d / 'audio').mkdir(parents=True, exist_ok=True)
        (d / 'structure.json').write_text(json.dumps({'project_id': 'show', 'episode_id': eid,
                                                      'episode_number': n, 'title': f'Ep {n}!',
                                                      'status': status}))
        (d / 'audio' / 'full_episode.mp3').write_bytes(b'ID3')

    def approve(eid):
        state['approved'].append(eid)
        s = json.loads((eps / eid / 'structure.json').read_text())
        s['status'] = 'approved'
        (eps / eid / 'structure.json').write_text(json.dumps(s))
        return {}
    state.update(write=write, approve=approve)
    return state


def _report(eid, ok=True):
    return {'episode_id': eid, 'lint': {'error': 0 if ok else 2}, 'lint_rules': [],
            'originality': {'flags': []},
            'stages': {'extract': {}, 'audio': {'lines_failed': 0, 'loudness': {'ok': True}}}}


def test_produces_approves_and_copies(world, tmp_path):
    def produce(pid, **kw):
        world['n'] += 1
        world['left'] -= 1
        eid = f"ep_{world['n']}"
        world['write'](eid, world['n'])
        return _report(eid)
    out = tmp_path / 'desk'
    out.mkdir()
    res = season_run.produce_season('show', 2, copy_to=out, produce=produce,
                                    approve=world['approve'], log=lambda m: None)
    assert res['ok'] and world['approved'] == ['ep_1', 'ep_2']
    assert sorted(p.name for p in out.iterdir()) == ['1_Ep_1.mp3', '2_Ep_2.mp3']


def test_stops_at_failed_checks(world):
    def produce(pid, **kw):
        world['n'] += 1
        world['write'](f"ep_{world['n']}", world['n'])
        return _report(f"ep_{world['n']}", ok=world['n'] < 2)
    res = season_run.produce_season('show', 5, produce=produce, approve=world['approve'],
                                    log=lambda m: None)
    assert not res['ok'] and world['approved'] == ['ep_1'] and world['n'] == 2
    assert 'ep_2 failed checks' in res['stopped']


def test_refuses_while_a_draft_exists(world):
    world['write']('ep_9', 4)
    res = season_run.produce_season('show', 1, produce=lambda *a, **k: pytest.fail('produced'),
                                    approve=world['approve'], log=lambda m: None)
    assert not res['ok'] and 'ep_9' in res['stopped']


def test_stops_at_season_end(world):
    world['left'] = 0
    res = season_run.produce_season('show', 3, produce=lambda *a, **k: pytest.fail('produced'),
                                    approve=world['approve'], log=lambda m: None)
    assert res['ok'] and 'season plan complete' in res['stopped']


def test_listening_name():
    assert season_run.listening_name(4, 'Second Voice') == '4_Second_Voice.mp3'
    assert season_run.listening_name(5, 'M. Hale, Transmitter Log') == '5_M_Hale_Transmitter_Log.mp3'
