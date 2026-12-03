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
@pytest.mark.parametrize("token", ["", "raw-token", "openshell:resolve:env:"])
def test_refuses_missing_or_real_token(monkeypatch, tmp_path, token):
    prepare(monkeypatch, tmp_path)
    monkeypatch.setenv("GITHUB_TOKEN", token)
    call = Mock()
    monkeypatch.setattr(client, "api", call)
    with pytest.raises(SystemExit):
        client.main(["pr-list"])
    call.assert_not_called()


@pytest.mark.integration
@pytest.mark.security
def test_create_has_fixed_route_json_and_clean_auth(monkeypatch, tmp_path):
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
    args = prepare(monkeypatch, tmp_path)
    api = Mock(return_value=[{"html_url": "https://github.com/example/pr/1"}])
    monkeypatch.setattr(client, "api", api)
    assert client.main(args) == 0
    assert api.call_count == 1
    assert api.call_args.args[1] == "GET"


@pytest.mark.integration
@pytest.mark.security
def test_ambiguous_post_is_checked_without_post_retry(monkeypatch, tmp_path):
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
def test_gh_uses_fixed_host_and_no_redirect_flag(monkeypatch):
    run = Mock(return_value=subprocess.CompletedProcess([], 0, "[]", ""))
    monkeypatch.setattr(client.subprocess, "run", run)
    assert client.api({}, "GET", client.ENDPOINT) == []
    command = run.call_args.args[0]
    assert command[:4] == [client.GH, "api", "--hostname", "github.com"]
    assert "--insecure" not in command and "--include" not in command


@pytest.mark.unit
@pytest.mark.security
def test_error_reports_status_and_known_fields_without_raw_output(monkeypatch):
    import json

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


@pytest.mark.integration
@pytest.mark.security
def test_edit_only_changes_title_and_body_on_fixed_repository(monkeypatch, tmp_path):
    creation = prepare(monkeypatch, tmp_path)
    args = [
        "pr-edit",
        "--number",
        "5",
        "--title",
        "Reviewed title",
        "--body-file",
        creation[-1],
    ]
    api = Mock(
        side_effect=[
            [{"number": 5}],
            {
                "number": 5,
                "title": "Reviewed title",
                "body": "Reviewed description",
                "html_url": "https://github.com/example/pr/5",
            },
        ]
    )
    monkeypatch.setattr(client, "api", api)
    assert client.main(args) == 0
    assert [call.args[1] for call in api.call_args_list] == ["GET", "PATCH"]
    assert api.call_args.args[2] == client.ENDPOINT + "/5"
    assert api.call_args.args[3] == {
        "title": "Reviewed title",
        "body": "Reviewed description",
    }


@pytest.mark.integration
@pytest.mark.security
@pytest.mark.parametrize("number", ["0", "-1", "invalid", "5/merge"])
def test_edit_refuses_invalid_numbers_before_api(monkeypatch, tmp_path, number):
    creation = prepare(monkeypatch, tmp_path)
    api = Mock()
    monkeypatch.setattr(client, "api", api)
    with pytest.raises(SystemExit):
        client.main(
            [
                "pr-edit",
                "--number",
                number,
                "--title",
                "Title",
                "--body-file",
                creation[-1],
            ]
        )
    api.assert_not_called()


@pytest.mark.integration
@pytest.mark.security
def test_edit_does_not_patch_a_pr_missing_from_open_list(monkeypatch, tmp_path):
    creation = prepare(monkeypatch, tmp_path)
    api = Mock(return_value=[{"number": 4}])
    monkeypatch.setattr(client, "api", api)
    with pytest.raises(SystemExit):
        client.main(
            [
                "pr-edit",
                "--number",
                "5",
                "--title",
                "Title",
                "--body-file",
                creation[-1],
            ]
        )
    assert api.call_count == 1
    assert api.call_args.args[1] == "GET"


@pytest.mark.integration
@pytest.mark.security
def test_edit_failure_is_not_retried(monkeypatch, tmp_path):
    creation = prepare(monkeypatch, tmp_path)
    api = Mock(
        side_effect=[[{"number": 5}], RuntimeError("GitHub PATCH failed (HTTP 403).")]
    )
    monkeypatch.setattr(client, "api", api)
    with pytest.raises(RuntimeError, match="HTTP 403"):
        client.main(
            [
                "pr-edit",
                "--number",
                "5",
                "--title",
                "Title",
                "--body-file",
                creation[-1],
            ]
        )
    assert [call.args[1] for call in api.call_args_list] == ["GET", "PATCH"]


@pytest.mark.integration
@pytest.mark.security
def test_list_details_displays_metadata_without_mutation(monkeypatch, tmp_path, capsys):
    prepare(monkeypatch, tmp_path)
    api = Mock(
        return_value=[
            {
                "number": 4,
                "title": "Title",
                "body": "Description",
                "html_url": "https://github.com/example/pr/4",
            }
        ]
    )
    monkeypatch.setattr(client, "api", api)
    assert client.main(["pr-list", "--details"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result[0]["title"] == "Title"
    assert result[0]["body"] == "Description"
    assert api.call_count == 1
    assert api.call_args.args[1] == "GET"
