"""Synthetic PR-client checks: no GitHub request or real credential is used."""

import importlib.util
import json
import logging
import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest

spec = importlib.util.spec_from_file_location(
    "github_pr", Path(__file__).parents[2] / "scripts/github_pr.py"
)
client = importlib.util.module_from_spec(spec)
spec.loader.exec_module(client)


def prepare(monkeypatch, tmp_path):
    monkeypatch.setattr(client.sys, "platform", "linux")
    monkeypatch.setenv("GITHUB_TOKEN", "openshell:resolve:env:synthetic")
    monkeypatch.setenv("GH_TOKEN", "untrusted-fallback")
    monkeypatch.setenv("GH_DEBUG", "api")
    monkeypatch.setenv("SSL_CERT_FILE", "/synthetic/ca.pem")
    body = tmp_path / "description.md"
    body.write_text("Reviewed description", encoding="utf-8")
    return [
        "pr-create",
        "--head",
        "codex/test",
        "--base",
        "main",
        "--title",
        "Reviewed title",
        "--body-file",
        str(body),
    ]


@pytest.mark.integration
@pytest.mark.security
@pytest.mark.parametrize(
    "token",
    [None, "", "raw-token", "openshell:resolve:env:"],
    ids=["missing", "empty", "raw-token", "incomplete-placeholder"],
)
def test_invalid_credentials_never_reach_pr_api(monkeypatch, tmp_path, token):
    """Reject missing, raw and incomplete tokens before any synthetic PR API call."""
    prepare(monkeypatch, tmp_path)
    if token is None:
        monkeypatch.delenv("GITHUB_TOKEN")
    else:
        monkeypatch.setenv("GITHUB_TOKEN", token)
    call = Mock()
    monkeypatch.setattr(client, "api", call)
    with pytest.raises(SystemExit):
        client.main(["pr-list"])
    call.assert_not_called()


@pytest.mark.integration
@pytest.mark.security
def test_create_has_fixed_route_json_and_clean_auth(monkeypatch, tmp_path):
    """Create through the fixed repository route with structured content and sanitized authentication."""
    args = prepare(monkeypatch, tmp_path)
    calls = []

    def api(env, method, endpoint, payload=None):
        calls.append((method, endpoint, payload))
        assert "GH_TOKEN" not in env and "GH_DEBUG" not in env
        assert env["SSL_CERT_FILE"] == "/synthetic/ca.pem"
        assert env["GH_PROMPT_DISABLED"] == "1"
        return (
            [] if method == "GET" else {"html_url": "https://github.com/example/pr/1"}
        )

    monkeypatch.setattr(client, "api", api)
    assert client.main(args) == 0
    assert [c[0] for c in calls] == ["GET", "POST"]
    assert calls[1][1] == client.ENDPOINT
    assert calls[1][2]["body"] == "Reviewed description"
    assert "head=roy-nfisch%3Acodex%2Ftest" in calls[0][1]


@pytest.mark.integration
@pytest.mark.security
def test_existing_pr_prevents_post(monkeypatch, tmp_path):
    """Reuse an existing matching pull request without sending a creation request."""
    args = prepare(monkeypatch, tmp_path)
    api = Mock(return_value=[{"html_url": "https://github.com/example/pr/1"}])
    monkeypatch.setattr(client, "api", api)
    assert client.main(args) == 0
    assert api.call_count == 1
    assert api.call_args.args[1] == "GET"


@pytest.mark.integration
@pytest.mark.security
def test_ambiguous_post_is_checked_without_post_retry(monkeypatch, tmp_path):
    """Recover an ambiguous creation result by reading state instead of repeating the POST."""
    args = prepare(monkeypatch, tmp_path)
    api = Mock(
        side_effect=[
            [],
            subprocess.TimeoutExpired("gh", 60),
            [{"html_url": "https://github.com/example/pr/1"}],
        ]
    )
    monkeypatch.setattr(client, "api", api)
    assert client.main(args) == 0
    assert [c.args[1] for c in api.call_args_list] == ["GET", "POST", "GET"]


@pytest.mark.unit
@pytest.mark.security
def test_pr_api_uses_the_approved_get_command(monkeypatch):
    """Use the approved GitHub host, GET method and JSON accept header without extra options."""
    run = Mock(return_value=subprocess.CompletedProcess([], 0, "[]", ""))
    monkeypatch.setattr(client.subprocess, "run", run)
    assert client.api({}, "GET", client.ENDPOINT) == []
    command = run.call_args.args[0]
    assert command == [
        client.GH,
        "api",
        "--hostname",
        "github.com",
        "--method",
        "GET",
        "-H",
        "Accept: application/vnd.github+json",
        client.ENDPOINT,
    ]


@pytest.mark.unit
@pytest.mark.security
def test_error_reports_status_and_known_fields_without_raw_output(monkeypatch):
    """Report recognized API error fields without leaking arbitrary response content."""
    response = {
        "message": "PRIVATE_CANARY",
        "errors": [
            {"field": "head", "code": "invalid", "message": "PRIVATE_CANARY"},
            {"field": "PRIVATE_CANARY", "code": "invalid"},
            {"field": "base", "code": "PRIVATE_CANARY"},
        ],
    }
    run = Mock(
        return_value=subprocess.CompletedProcess(
            [], 1, json.dumps(response), "PRIVATE_CANARY (HTTP 422)"
        )
    )
    monkeypatch.setattr(client.subprocess, "run", run)
    with pytest.raises(RuntimeError) as error:
        client.api({}, "POST", client.ENDPOINT, {})
    assert str(error.value) == "GitHub POST failed (HTTP 422; validation head:invalid)."
    assert "PRIVATE_CANARY" not in str(error.value)


@pytest.mark.integration
@pytest.mark.security
@pytest.mark.parametrize(
    "followup", [[], RuntimeError("GitHub GET failed (HTTP 403).")]
)
def test_failed_post_retains_status_and_never_retries(monkeypatch, tmp_path, followup):
    """Preserve a failed creation status and avoid duplicate POST requests."""
    args = prepare(monkeypatch, tmp_path)
    api = Mock(
        side_effect=[[], RuntimeError("GitHub POST failed (HTTP 403)."), followup]
    )
    monkeypatch.setattr(client, "api", api)
    with pytest.raises(RuntimeError) as error:
        client.main(args)
    assert "GitHub POST failed (HTTP 403)" in str(error.value)
    assert "No POST retry made" in str(error.value)
    assert [c.args[1] for c in api.call_args_list] == ["GET", "POST", "GET"]


@pytest.mark.unit
@pytest.mark.security
@pytest.mark.parametrize("outcome", ["success", "failure", "timeout", "invalid-json"])
def test_request_logs_progress_without_private_data(monkeypatch, caplog, outcome):
    """Log request progress while excluding private request and response contents."""
    private = "PRIVATE_LOG_CANARY"
    caplog.set_level(logging.DEBUG, logger=client.LOGGER.name)
    results = {
        "success": subprocess.CompletedProcess(
            [], 0, '{"private": "' + private + '"}', private
        ),
        "failure": subprocess.CompletedProcess(
            [], 1, '{"message": "' + private + '"}', private + " (HTTP 403)"
        ),
        "timeout": subprocess.TimeoutExpired(
            private, 60, output=private, stderr=private
        ),
        "invalid-json": subprocess.CompletedProcess([], 0, private, private),
    }
    result = results[outcome]
    run = (
        Mock(side_effect=result) if outcome == "timeout" else Mock(return_value=result)
    )
    monkeypatch.setattr(client.subprocess, "run", run)
    env = {"GITHUB_TOKEN": "openshell:resolve:env:" + private}
    if outcome == "success":
        assert client.api(
            env, "POST", client.ENDPOINT + "?" + private, {"body": private}
        ) == {"private": private}
        assert "POST request succeeded" in caplog.text
    else:
        expected = subprocess.TimeoutExpired if outcome == "timeout" else RuntimeError
        with pytest.raises(expected):
            client.api(env, "POST", client.ENDPOINT + "?" + private, {"body": private})
        assert {
            "failure": "HTTP 403",
            "timeout": "timed out",
            "invalid-json": "invalid JSON",
        }[outcome] in caplog.text
    assert "POST request started" in caplog.text
    assert private not in caplog.text
    assert "openshell:resolve:env:" not in caplog.text
    assert run.call_count == 1


@pytest.mark.integration
@pytest.mark.security
def test_creation_recovery_logs_decisions_without_payload(
    monkeypatch, tmp_path, caplog, capsys
):
    """Explain creation recovery in logs without exposing the pull request payload."""
    args = prepare(monkeypatch, tmp_path)
    caplog.set_level(logging.DEBUG, logger=client.LOGGER.name)
    api = Mock(
        side_effect=[
            [],
            subprocess.TimeoutExpired("gh", 60),
            [{"html_url": "https://github.com/example/pr/1"}],
        ]
    )
    monkeypatch.setattr(client, "api", api)
    assert client.main([*args, "--verbose"]) == 0
    assert "No POST retry" in caplog.text
    assert "Follow-up check found an existing PR" in caplog.text
    assert "Reviewed description" not in caplog.text
    assert "Reviewed title" not in caplog.text
    assert "openshell:resolve:env:" not in caplog.text
    assert "PR found after uncertain creation" in capsys.readouterr().out
    assert [call.args[1] for call in api.call_args_list] == ["GET", "POST", "GET"]
