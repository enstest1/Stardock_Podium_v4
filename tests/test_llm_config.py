"""Tests for story_os.llm role config (BASE-002). No network."""
import json
import os
from unittest.mock import MagicMock, patch

import pytest

from story_os import llm


@pytest.fixture(autouse=True)
def _reset():
    llm.set_test_backend(None)
    llm._config_cache.clear()
    yield
    llm.set_test_backend(None)
    llm._config_cache.clear()


def test_defaults_reproduce_legacy_models(tmp_path):
    cfg = llm.load_config(tmp_path / 'missing.json')
    for role in llm.ROLES:
        assert cfg['roles'][role]['model'] == 'anthropic/claude-opus-4.5'
        assert cfg['roles'][role]['provider'] == 'openrouter'
    assert cfg['fallback'] == {'provider': 'openai', 'model': 'gpt-4o'}


def test_file_overrides_one_role(tmp_path):
    p = tmp_path / 'llm_config.json'
    p.write_text(json.dumps({'roles': {'editor': {
        'provider': 'openai', 'model': 'gpt-x', 'temperature': 0.1}}}))
    cfg = llm.load_config(p)
    assert cfg['roles']['editor']['model'] == 'gpt-x'
    assert cfg['roles']['writer']['model'] == 'anthropic/claude-opus-4.5'


def test_fallback_when_primary_key_missing(tmp_path):
    with patch.dict(os.environ, {'OPENAI_API_KEY': 'k'}, clear=True):
        spec = llm.resolve('writer', tmp_path / 'missing.json')
    assert spec == {'provider': 'openai', 'model': 'gpt-4o'}


def test_unknown_role_raises(tmp_path):
    with pytest.raises(KeyError):
        llm.resolve('nope', tmp_path / 'missing.json')


def test_test_backend_short_circuits():
    seen = {}

    def fake(role, system, user, **kw):
        seen.update(role=role, user=user, **kw)
        return 'ok'
    llm.set_test_backend(fake)
    assert llm.complete('judge_a', 's', 'u', max_tokens=5) == 'ok'
    assert seen['role'] == 'judge_a' and seen['max_tokens'] == 5


def test_call_site_temperature_kept_unless_config_sets_one(tmp_path):
    client = MagicMock()
    client.chat.completions.create.return_value.choices = [
        MagicMock(message=MagicMock(content=' hi '))]
    with patch.dict(os.environ, {'OPENROUTER_API_KEY': 'k'}, clear=True), \
            patch.object(llm, 'config_path', return_value=tmp_path / 'x.json'):
        out = llm.complete('writer', 's', 'u', temperature=0.65,
                           max_tokens=10, clients={'openrouter': client})
    assert out == 'hi'
    kw = client.chat.completions.create.call_args.kwargs
    assert kw['temperature'] == 0.65
    assert kw['model'] == 'anthropic/claude-opus-4.5'
    assert kw['max_tokens'] == 10


def test_fails_over_to_fallback_on_billing_error(tmp_path):
    class Billing(Exception):
        status_code = 402
    primary, backup = MagicMock(), MagicMock()
    primary.chat.completions.create.side_effect = Billing('no credits')
    backup.chat.completions.create.return_value.choices = [
        MagicMock(message=MagicMock(content='from backup'))]
    with patch.dict(os.environ, {'OPENROUTER_API_KEY': 'k',
                                 'OPENAI_API_KEY': 'k'}, clear=True), \
            patch.object(llm, 'config_path', return_value=tmp_path / 'x.json'):
        out = llm.complete('writer', 's', 'u', clients={
            'openrouter': primary, 'openai': backup})
    assert out == 'from backup'
    assert primary.chat.completions.create.call_count == 1  # no retry on 402
    assert backup.chat.completions.create.call_args.kwargs['model'] == 'gpt-4o'


def test_empty_length_answer_retries_with_bigger_budget(tmp_path):
    client = MagicMock()
    empty = MagicMock(); empty.choices = [MagicMock(
        message=MagicMock(content=''), finish_reason='length')]
    full = MagicMock(); full.choices = [MagicMock(
        message=MagicMock(content='MARA: Hi.'), finish_reason='stop')]
    client.chat.completions.create.side_effect = [empty, full]
    cfg = tmp_path / 'c.json'
    cfg.write_text(json.dumps({'roles': {'writer': {'reasoning_headroom': 100}}}))
    with patch.dict(os.environ, {'OPENROUTER_API_KEY': 'k'}, clear=True), \
            patch.object(llm, 'config_path', return_value=cfg), \
            patch.object(llm.time, 'sleep'):
        out = llm.complete('writer', 's', 'u', max_tokens=50,
                           clients={'openrouter': client})
    assert out == 'MARA: Hi.'
    calls = client.chat.completions.create.call_args_list
    assert calls[0].kwargs['max_tokens'] == 150
    assert calls[1].kwargs['max_tokens'] == 600


def test_role_fallback_tried_before_global(tmp_path):
    class Billing(Exception):
        status_code = 429
        code = 'insufficient_quota'
    cfg = tmp_path / 'c.json'
    cfg.write_text(json.dumps({
        'roles': {'judge_b': {'provider': 'openai', 'model': 'gpt-4.1',
                              'fallback': {'provider': 'openrouter', 'model': 'openai/gpt-4.1'}}},
        'fallback': {'provider': 'openai', 'model': 'gpt-4.1'}}))
    oa, orr = MagicMock(), MagicMock()
    oa.chat.completions.create.side_effect = Billing('You have no credits remaining')
    orr.chat.completions.create.return_value.choices = [
        MagicMock(message=MagicMock(content='B'), finish_reason='stop')]
    with patch.dict(os.environ, {'OPENROUTER_API_KEY': 'k', 'OPENAI_API_KEY': 'k'}, clear=True), \
            patch.object(llm, 'config_path', return_value=cfg):
        out = llm.complete('judge_b', 's', 'u', clients={'openai': oa, 'openrouter': orr})
    assert out == 'B'
    assert orr.chat.completions.create.call_args.kwargs['model'] == 'openai/gpt-4.1'
