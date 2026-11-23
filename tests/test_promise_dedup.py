"""Duplicate open questions are merged; related-but-different ones are kept. No network."""
from story_os import promise_dedup as D
from story_os.canon_store import CanonStore


def _p(pid, s, ep='ep001', n=1):
    return {'schema_version': 1, 'episode_id': ep, 'episode_number': n, 'scene_number': 1,
            'status': 'draft', 'origin': 'generated', 'source_id': None,
            'evidence': {'episode_id': ep, 'line_ids': ['l1'], 'quote': 'q'},
            'verification': {'quote_ok': True}, 'promise_id': pid, 'kind': 'mystery',
            'statement': s, 'horizon': 'season', 'planted_in': ep}


FINAL_A = "What is the 'final broadcast' Felix mentioned, and what cut him off?"
FINAL_B = "What is the 'final broadcast' Felix mentioned, and what cut him off mid-call?"
WHERE = "If Della finished Margaret's log, where did Margaret go?"
HAND = "How does a 1958 log signed by Margaret contain Della's handwriting and her private off-mic phrase?"


def never(a, b):
    raise AssertionError('judge should not be asked')


def test_near_identical_merges_without_judge():
    assert D.find_duplicate(FINAL_B, [_p('PR-1', FINAL_A)], judge=never)['promise_id'] == 'PR-1'


VOICE_A = ('If a caller sounds like Della, how can she and Owen tell whether it is '
           'really her or a rebuilt voice?')
VOICE_B = ('Is the caller really an older Della or a voice rebuilt from tapes, given '
           'the private scar detail and the cough?')


def test_shortlisted_pair_goes_to_judge_which_decides():
    asked = []
    def judge(a, b):
        asked.append((a, b))
        return verdict
    assert D.LOW <= D.jaccard(VOICE_A, VOICE_B) < D.HIGH
    verdict = False
    assert D.find_duplicate(VOICE_B, [_p('PR-2', VOICE_A)], judge=judge) is None
    verdict = True
    assert D.find_duplicate(VOICE_B, [_p('PR-2', VOICE_A)], judge=judge)['promise_id'] == 'PR-2'
    assert len(asked) == 2


def test_shared_words_alone_do_not_shortlist_different_mysteries():
    assert D.find_duplicate(WHERE, [_p('PR-2', HAND)], judge=never) is None


def test_unrelated_never_asks_judge():
    assert D.find_duplicate('Who sabotaged the tower relay?', [_p('PR-1', FINAL_A)],
                            judge=never) is None


def test_dedupe_store_supersedes_later_duplicate(tmp_path):
    s = CanonStore(tmp_path)
    s.append('promises', [_p('PR-1', FINAL_A), _p('PR-2', WHERE), _p('PR-3', FINAL_B)])
    s.set_status('ep001', 'canon')
    pairs = D.dedupe_store(s, apply=False, judge=lambda a, b: False)
    assert [(d['promise_id'], k['promise_id']) for d, k in pairs] == [('PR-3', 'PR-1')]
    assert len(s.open_promises()) == 3                       # dry run changes nothing
    D.dedupe_store(s, apply=True, judge=lambda a, b: False)
    assert sorted(p['promise_id'] for p in CanonStore(tmp_path).open_promises()) == ['PR-1', 'PR-2']
