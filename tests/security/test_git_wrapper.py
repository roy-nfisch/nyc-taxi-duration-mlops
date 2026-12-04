"""Exercise the OpenShell wrapper with observable fake Git; no external calls."""

import base64
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/git-with-openshell.sh"
PLACEHOLDER = "openshell:resolve:env:synthetic-test-only"
URL = "https://github.com/roy-nfisch/nyc-taxi-duration-mlops.git/"
TRACES = (
    "GIT_TRACE",
    "GIT_TRACE_PACKET",
    "GIT_TRACE_CURL",
    "GIT_TRACE_CURL_NO_DATA",
    "GIT_CURL_VERBOSE",
    "GIT_TRACE2",
    "GIT_TRACE2_EVENT",
    "GIT_TRACE2_PERF",
)


def set_platform(directory, name):
    """Select the platform reported by the wrapper's isolated uname executable."""
    executable = directory / "uname"
    executable.write_text(f"#!/bin/sh\nprintf '%s\\n' '{name}'\n")
    executable.chmod(0o700)


@pytest.fixture
def wrapper_environment(tmp_path):
    """Provide synthetic credentials and fake Git that records every invocation."""
    fake_git = tmp_path / "git"
    fake_git.write_text(
        f"#!{sys.executable}\n"
        "import json, os, sys\n"
        "from pathlib import Path\n"
        "Path(os.environ['GIT_TEST_SENTINEL']).write_text('Git was invoked')\n"
        "print(json.dumps({'args': sys.argv[1:], 'env': dict(os.environ)}))\n"
        "sys.exit(int(os.environ.get('FAKE_GIT_EXIT', '0')))\n"
    )
    fake_git.chmod(0o700)
    set_platform(tmp_path, "Linux")
    return {
        "PATH": f"{tmp_path}:/usr/bin:/bin",
        "GITHUB_TOKEN": PLACEHOLDER,
        "GIT_SSL_CAINFO": "/synthetic/injected-ca.pem",
        "GIT_SSL_NO_VERIFY": "false",
        "GIT_TEST_SENTINEL": str(tmp_path / "git-invoked"),
        **dict.fromkeys(TRACES, "1"),
    }


def run_wrapper(environment, *args):
    """Invoke the real shell wrapper using only the isolated test environment."""
    return subprocess.run(
        ["/bin/sh", str(SCRIPT), *args],
        env=environment,
        capture_output=True,
        text=True,
        timeout=10,
    )


def assert_git_was_not_invoked(result, environment):
    """Distinguish a rejected request from a quiet fake Git invocation."""
    assert result.returncode != 0
    assert result.stdout == ""
    assert not Path(environment["GIT_TEST_SENTINEL"]).exists()


@pytest.mark.integration
@pytest.mark.security
@pytest.mark.parametrize(
    "token",
    [None, "synthetic-raw-token", "openshell:resolve:env:"],
    ids=["missing", "raw-token", "empty-placeholder"],
)
def test_missing_raw_and_empty_placeholders_never_invoke_git(
    wrapper_environment, token
):
    """Reject absent, raw and incomplete credential placeholders before invoking Git."""
    if token is None:
        wrapper_environment.pop("GITHUB_TOKEN")
    else:
        wrapper_environment["GITHUB_TOKEN"] = token

    result = run_wrapper(wrapper_environment, "fetch", "origin")

    assert_git_was_not_invoked(result, wrapper_environment)
    if token:
        assert token not in result.stderr


@pytest.mark.integration
@pytest.mark.security
def test_scoped_auth_tls_ca_traces_and_argument_boundaries(wrapper_environment):
    """Scope authorization to the approved repository and preserve TLS and argument boundaries."""
    result = run_wrapper(
        wrapper_environment,
        "push",
        "--push-option=review note",
        "origin",
        "feature/name:refs/heads/review",
    )

    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert Path(wrapper_environment["GIT_TEST_SENTINEL"]).is_file()
    invocation = json.loads(result.stdout)
    args, environment = invocation["args"], invocation["env"]
    assert args[-4:] == [
        "push",
        "--push-option=review note",
        "origin",
        "feature/name:refs/heads/review",
    ]
    for setting in (
        "credential.helper=",
        "http.extraHeader=",
        f"http.{URL}.extraHeader=",
        "http.sslVerify=true",
        f"http.{URL}.sslVerify=true",
    ):
        assert setting in args
    headers = [arg for arg in args if "=Authorization: Basic " in arg]
    assert len(headers) == 1
    key, encoded = headers[0].split("=Authorization: Basic ", 1)
    assert key == f"http.{URL}.extraHeader"
    assert base64.b64decode(encoded).decode() == f"x-access-token:{PLACEHOLDER}"
    assert "\n" not in encoded
    assert environment["GIT_TERMINAL_PROMPT"] == "0"
    assert environment["GIT_SSL_CAINFO"] == wrapper_environment["GIT_SSL_CAINFO"]
    for key in (*TRACES, "GIT_SSL_NO_VERIFY"):
        assert key not in environment


@pytest.mark.integration
@pytest.mark.security
def test_non_linux_platform_is_rejected(wrapper_environment, tmp_path):
    """Reject execution on the Mac before invoking Git."""
    set_platform(tmp_path, "Darwin")

    result = run_wrapper(wrapper_environment, "fetch", "origin")

    assert_git_was_not_invoked(result, wrapper_environment)


@pytest.mark.integration
@pytest.mark.security
@pytest.mark.parametrize(
    "arguments",
    [(), ("-c", "http.sslVerify=false"), ("config", "--list")],
    ids=["missing-operation", "git-option", "unsupported-operation"],
)
def test_unsupported_commands_are_rejected(wrapper_environment, arguments):
    """Reject missing operations, Git option injection and unsupported operations."""
    result = run_wrapper(wrapper_environment, *arguments)

    assert_git_was_not_invoked(result, wrapper_environment)


@pytest.mark.integration
@pytest.mark.security
def test_encoding_failure_never_invokes_git(wrapper_environment, tmp_path):
    """Stop before Git execution if synthetic credential encoding fails."""
    fake_base64 = tmp_path / "base64"
    fake_base64.write_text("#!/bin/sh\nexit 9\n")
    fake_base64.chmod(0o700)

    result = run_wrapper(wrapper_environment, "fetch", "origin")

    assert_git_was_not_invoked(result, wrapper_environment)


@pytest.mark.integration
@pytest.mark.security
def test_git_failure_is_preserved(wrapper_environment):
    """Propagate the invoked Git command's failure status through the shell wrapper."""
    wrapper_environment["FAKE_GIT_EXIT"] = "17"

    result = run_wrapper(wrapper_environment, "fetch", "origin")

    assert result.returncode == 17
    assert Path(wrapper_environment["GIT_TEST_SENTINEL"]).is_file()


@pytest.mark.integration
@pytest.mark.security
@pytest.mark.parametrize("value", ["1", "true", "yes"], ids=["numeric", "true", "yes"])
def test_unsafe_tls_override_never_invokes_git(wrapper_environment, value):
    """Reject an unsafe TLS override before executing Git."""
    wrapper_environment["GIT_SSL_NO_VERIFY"] = value

    result = run_wrapper(wrapper_environment, "fetch", "origin")

    assert_git_was_not_invoked(result, wrapper_environment)
    assert "TLS" in result.stderr
