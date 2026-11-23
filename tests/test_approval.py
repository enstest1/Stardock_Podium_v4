"""Approval, unapproval and the auto-approve gate. No network."""
from unittest.mock import patch

from story_os import approval
from story_os.canon_store import CanonStore


def _report(**over):
    r = {'stages': {'extract': {}, 'audio': {'lines_failed': 0, 'loudness': {'ok': True}}},
         'lint': {'error': 0}, 'originality': {'flags': []}}
    r.update(over)
    return r


def test_clean_report_passes():
    assert approval.objective_checks(_report()) == (True, [])


def test_each_failure_blocks_with_a_reason():
    bad = [_report(lint={'error': 1}, lint_rules=['canon_contradiction']),
           _report(originality={'flags': ['cross_episode_jaccard']}),
           _report(stages={'audio': {'lines_failed': 0, 'loudness': {'ok': True}}}),
           _report(stages={'extract': {}, 'audio': {'lines_failed': 2, 'loudness': {'ok': True}}}),
           _report(stages={'extract': {}, 'audio': {'lines_failed': 0, 'loudness': {'ok': False}}})]
    for r in bad:
        ok, why = approval.objective_checks(r)
        assert not ok and why


def test_script_only_run_needs_no_audio():
    assert approval.objective_checks(_report(stages={'extract': {}}))[0]


def test_approve_then_unapprove_round_trip(tmp_path):
    store = CanonStore(tmp_path)
    store.append('events', [{
        'schema_version': 1, 'episode_id': 'ep1', 'episode_number': 1, 'scene_number': 1,
        'status': 'draft', 'origin': 'generated', 'source_id': None,
        'evidence': {'episode_id': 'ep1', 'line_ids': ['l1'], 'quote': 'q'},
        'verification': {'quote_ok': True}, 'event_id': 'EV-1', 'summary': 'x',
        'actors': [], 'witnesses': []}])
    ep = {'episode_id': 'ep1', 'status': 'draft'}          # no project: no roadmap work
    saved = []
    with patch.object(approval, '_load', lambda eid: (ep, CanonStore(tmp_path))), \
            patch.object(approval, '_save_status', lambda e, s: saved.append(s)):
        assert approval.approve('ep1')['events'] == 1
        assert approval.unapprove('ep1')['events'] == 0
    assert saved == ['approved', 'draft']
