"""Synthetic PR-client checks: no GitHub request or real credential is used."""
import importlib.util
from pathlib import Path
import subprocess
from unittest.mock import Mock

import pytest

spec = importlib.util.spec_from_file_location('github_pr', Path(__file__).parents[2] / 'scripts/github_pr.py')
client = importlib.util.module_from_spec(spec)
spec.loader.exec_module(client)


def prepare(monkeypatch, tmp_path):
    monkeypatch.setattr(client.sys, 'platform', 'linux')
    monkeypatch.setenv('GITHUB_TOKEN', 'openshell:resolve:env:synthetic')
    monkeypatch.setenv('GH_TOKEN', 'untrusted-fallback')
    monkeypatch.setenv('GH_DEBUG', 'api')
    monkeypatch.setenv('SSL_CERT_FILE', '/synthetic/ca.pem')
    body = tmp_path / 'description.md'
    body.write_text('Reviewed description', encoding='utf-8')
    return ['pr-create', '--head', 'codex/test', '--base', 'main', '--title', 'Reviewed title', '--body-file', str(body)]


@pytest.mark.unit
@pytest.mark.security
@pytest.mark.parametrize('token', ['', 'raw-token', 'openshell:resolve:env:'])
def test_refuses_missing_or_real_token(monkeypatch, tmp_path, token):
    prepare(monkeypatch, tmp_path)
    monkeypatch.setenv('GITHUB_TOKEN', token)
    call = Mock()
    monkeypatch.setattr(client, 'api', call)
    with pytest.raises(SystemExit):
        client.main(['pr-list'])
    call.assert_not_called()


@pytest.mark.unit
@pytest.mark.security
def test_create_has_fixed_route_json_and_clean_auth(monkeypatch, tmp_path):
    args = prepare(monkeypatch, tmp_path)
    calls = []
    def api(env, method, endpoint, payload=None):
        calls.append((method, endpoint, payload))
        assert 'GH_TOKEN' not in env and 'GH_DEBUG' not in env
        assert env['SSL_CERT_FILE'] == '/synthetic/ca.pem'
        assert env['GH_PROMPT_DISABLED'] == '1'
        return [] if method == 'GET' else {'html_url': 'https://github.com/example/pr/1'}
    monkeypatch.setattr(client, 'api', api)
    assert client.main(args) == 0
    assert [c[0] for c in calls] == ['GET', 'POST']
    assert calls[1][1] == client.ENDPOINT
    assert calls[1][2]['body'] == 'Reviewed description'
    assert 'head=roy-nfisch%3Acodex%2Ftest' in calls[0][1]


@pytest.mark.unit
@pytest.mark.security
def test_existing_pr_prevents_post(monkeypatch, tmp_path):
    args = prepare(monkeypatch, tmp_path)
    api = Mock(return_value=[{'html_url': 'https://github.com/example/pr/1'}])
    monkeypatch.setattr(client, 'api', api)
    assert client.main(args) == 0
    assert api.call_count == 1
    assert api.call_args.args[1] == 'GET'


@pytest.mark.unit
@pytest.mark.security
def test_ambiguous_post_is_checked_without_post_retry(monkeypatch, tmp_path):
    args = prepare(monkeypatch, tmp_path)
    api = Mock(side_effect=[[], subprocess.TimeoutExpired('gh', 60), [{'html_url': 'https://github.com/example/pr/1'}]])
    monkeypatch.setattr(client, 'api', api)
    assert client.main(args) == 0
    assert [c.args[1] for c in api.call_args_list] == ['GET', 'POST', 'GET']


@pytest.mark.unit
@pytest.mark.security
def test_gh_uses_fixed_host_and_no_redirect_flag(monkeypatch):
    run = Mock(return_value=subprocess.CompletedProcess([], 0, '[]', ''))
    monkeypatch.setattr(client.subprocess, 'run', run)
    assert client.api({}, 'GET', client.ENDPOINT) == []
    command = run.call_args.args[0]
    assert command[:4] == [client.GH, 'api', '--hostname', 'github.com']
    assert '--insecure' not in command and '--include' not in command
