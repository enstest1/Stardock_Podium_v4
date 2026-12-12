"""New speakers a script adds (guests, callers) get their own voices. No network."""
import json
from unittest.mock import patch

import pytest

from story_os import llm, projects


@pytest.fixture
def show(tmp_path):
    vd = tmp_path / 'voices'
    vd.mkdir()
    (vd / 'voice_config.json').write_text(json.dumps({'characters': {}}))
    data = tmp_path / 'data'
    voices = {'characters': {
        'narrator': {'kokoro_voice': 'bm_george', 'voice_id': 'kokoro:bm_george'},
        'della_reyes': {'kokoro_voice': 'af_heart', 'voice_id': 'kokoro:af_heart',
                        'display_name': 'Della Reyes'},
        'extra': {'kokoro_voice': 'am_adam', 'voice_id': 'kokoro:am_adam'}},
        'aliases': {'della': 'della_reyes'}}
    with patch('config.paths.VOICES_DIR', vd), patch('config.paths.DATA_DIR', data):
        projects.atomic_write_json(projects.voices_path('s1'), voices)
        yield 's1'
    llm.set_test_backend(None)


def _script(*speakers):
    return {'scenes': [{'lines': [{'type': 'dialogue', 'character': s, 'content': f'hi {i}'}
                                  for i, s in enumerate(speakers)]}]}


def test_guests_get_distinct_voices_and_variants_become_aliases(show):
    res = projects.cast_new_speakers(show, _script('DELLA', 'OLDER DELLA', 'MARLENE', 'HANK',
                                                   'MARLENE'), use_llm=False)
    assert res['aliased'] == {'older_della': 'della_reyes'}
    assert set(res['added']) == {'marlene', 'hank'}
    v = json.loads(projects.voices_path(show).read_text(encoding='utf-8'))
    used = [e['voice_id'] for e in v['characters'].values()]
    assert len(used) == len(set(used))                 # nobody shares a voice
    assert v['characters']['marlene']['guest'] is True
    # second run: nothing new, voices kept
    assert projects.cast_new_speakers(show, _script('MARLENE', 'HANK'),
                                      use_llm=False) == {'added': {}, 'aliased': {}}


def test_llm_profile_sets_gender_phone_and_same_as(show):
    def backend(role, system, user, **kw):
        if 'profile' in system:
            return json.dumps({'speakers': [
                {'name': 'CALLER', 'same_as': None, 'gender': 'female', 'accent': 'british',
                 'voice_description': 'elderly, brittle', 'on_phone': True},
                {'name': 'YOUNG REYES GIRL', 'same_as': 'della_reyes'}]})
        return json.dumps({'cast': []})                   # casting: fall back to rules
    llm.set_test_backend(backend)
    res = projects.cast_new_speakers(show, _script('CALLER', 'YOUNG REYES GIRL'))
    v = json.loads(projects.voices_path(show).read_text(encoding='utf-8'))
    assert v['characters']['caller']['fx'] == 'phone'
    assert v['characters']['caller']['kokoro_voice'].startswith(('af_', 'bf_'))
    assert res['aliased'] == {'young_reyes_girl': 'della_reyes'}
