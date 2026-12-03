"""Exercise the VM wrapper with fake Git; never contact a provider or GitHub."""

import base64
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import pytest


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "git-with-openshell.sh"
PLACEHOLDER = "openshell:resolve:env:synthetic-test-only"
URL = "https://github.com/roy-nfisch/mle-mlops-project.git/"
TRACES = (
    "GIT_TRACE", "GIT_TRACE_PACKET", "GIT_TRACE_CURL", "GIT_TRACE_CURL_NO_DATA",
    "GIT_CURL_VERBOSE", "GIT_TRACE2", "GIT_TRACE2_EVENT", "GIT_TRACE2_PERF",
)


class GitWrapperTests(unittest.TestCase):
    """Check credential rejection and Git invocation through the real shell entrypoint."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.bin = Path(self.temp.name)
        fake_git = self.bin / "git"
        fake_git.write_text(
            f"#!{sys.executable}\n"
            "import json, os, sys\n"
            "print(json.dumps({'args': sys.argv[1:], 'env': dict(os.environ)}))\n"
            "sys.exit(int(os.environ.get('FAKE_GIT_EXIT', '0')))\n"
        )
        fake_git.chmod(0o700)
        self.set_os("Linux")
        self.env = {
            "PATH": f"{self.bin}:/usr/bin:/bin",
            "GITHUB_TOKEN": PLACEHOLDER,
            "GIT_SSL_CAINFO": "/synthetic/injected-ca.pem",
            "GIT_SSL_NO_VERIFY": "false",
            **dict.fromkeys(TRACES, "1"),
        }

    def set_os(self, name):
        fake_uname = self.bin / "uname"
        fake_uname.write_text(f"#!/bin/sh\nprintf '%s\\n' '{name}'\n")
        fake_uname.chmod(0o700)

    def run_wrapper(self, *args):
        return subprocess.run(
            ["/bin/sh", str(SCRIPT), *args], env=self.env,
            capture_output=True, text=True, timeout=10,
        )

    @pytest.mark.integration
    @pytest.mark.security
    def test_missing_raw_and_empty_placeholders_never_invoke_git(self):
        for token in (None, "synthetic-raw-token", "openshell:resolve:env:"):
            with self.subTest(token=token):
                if token is None:
                    self.env.pop("GITHUB_TOKEN", None)
                else:
                    self.env["GITHUB_TOKEN"] = token
                result = self.run_wrapper("fetch", "origin")
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")
                if token:
                    self.assertNotIn(token, result.stderr)

    @pytest.mark.integration
    @pytest.mark.security
    def test_scoped_auth_tls_ca_traces_and_argument_boundaries(self):
        result = self.run_wrapper("push", "--push-option=review note", "origin", "feature/name:refs/heads/review")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        invocation = json.loads(result.stdout)
        args, env = invocation["args"], invocation["env"]
        self.assertEqual(args[-4:], ["push", "--push-option=review note", "origin", "feature/name:refs/heads/review"])
        self.assertIn("credential.helper=", args)
        self.assertIn("http.extraHeader=", args)
        self.assertIn(f"http.{URL}.extraHeader=", args)
        self.assertIn("http.sslVerify=true", args)
        self.assertIn(f"http.{URL}.sslVerify=true", args)
        header = next(a for a in args if "=Authorization: Basic " in a)
        encoded = header.split("=Authorization: Basic ", 1)[1]
        self.assertEqual(base64.b64decode(encoded).decode(), f"x-access-token:{PLACEHOLDER}")
        self.assertNotIn("\n", encoded)
        self.assertEqual(env["GIT_TERMINAL_PROMPT"], "0")
        self.assertEqual(env["GIT_SSL_CAINFO"], self.env["GIT_SSL_CAINFO"])
        for key in (*TRACES, "GIT_SSL_NO_VERIFY"):
            self.assertNotIn(key, env)

    @pytest.mark.integration
    @pytest.mark.security
    def test_mac_and_unsupported_commands_are_rejected(self):
        self.set_os("Darwin")
        result = self.run_wrapper("fetch", "origin")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.set_os("Linux")
        for args in ((), ("-c", "http.sslVerify=false"), ("config", "--list")):
            with self.subTest(args=args):
                result = self.run_wrapper(*args)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")

    @pytest.mark.integration
    @pytest.mark.security
    def test_encoding_failure_never_invokes_git(self):
        fake_base64 = self.bin / "base64"
        fake_base64.write_text("#!/bin/sh\nexit 9\n")
        fake_base64.chmod(0o700)
        result = self.run_wrapper("fetch", "origin")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")

    @pytest.mark.integration
    @pytest.mark.security
    def test_git_failure_is_preserved(self):
        self.env["FAKE_GIT_EXIT"] = "17"
        self.assertEqual(self.run_wrapper("fetch", "origin").returncode, 17)

    @pytest.mark.integration
    @pytest.mark.security
    def test_unsafe_tls_override_never_invokes_git(self):
        for value in ("1", "true", "yes"):
            with self.subTest(value=value):
                self.env["GIT_SSL_NO_VERIFY"] = value
                result = self.run_wrapper("fetch", "origin")
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")
                self.assertIn("TLS", result.stderr)


if __name__ == "__main__":
    unittest.main()
