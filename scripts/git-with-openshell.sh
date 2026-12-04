#!/bin/sh
# VM-only Git HTTPS wrapper. The real token must never enter this process.
set +x
set -eu

fail() {
  printf '%s\n' "$1" >&2
  exit 1
}

[ "$(uname -s)" = Linux ] || fail 'Run this helper inside OpenShell, not on the Mac.'
case ${1-} in
  pr-list|pr-create|pr-edit)
    exec python3 "$(dirname "$0")/github_pr.py" "$@"
    ;;
  ls-remote|fetch|pull|push) ;;
  *) fail 'Usage: sh scripts/git-with-openshell.sh {ls-remote|fetch|pull|push|pr-list|pr-create|pr-edit} [arguments]' ;;
esac
case ${GITHUB_TOKEN-} in
  openshell:resolve:env:?*) ;;
  *) fail 'Missing provider placeholder. Reconnect after attachment; never paste a real token.' ;;
esac
case ${GIT_SSL_NO_VERIFY-} in
  ''|0|false|FALSE|no|NO|off|OFF) ;;
  *) fail 'Refusing a TLS verification bypass; keep the OpenShell CA configured.' ;;
esac

# Do not disable the injected CA. Only remove trace/fallback overrides.
unset GIT_TRACE GIT_TRACE_PACKET GIT_TRACE_CURL GIT_TRACE_CURL_NO_DATA
unset GIT_CURL_VERBOSE GIT_TRACE2 GIT_TRACE2_EVENT GIT_TRACE2_PERF
unset GIT_SSL_NO_VERIFY
auth=$(printf 'x-access-token:%s' "$GITHUB_TOKEN" | base64) || fail 'Placeholder encoding failed.'
auth=$(printf '%s' "$auth" | tr -d '\r\n') || fail 'Placeholder encoding failed.'
[ -n "$auth" ] || fail 'Placeholder encoding failed.'

# URL-scoped Basic auth cannot be sent to an unrelated repository by this setting.
# This is an authentication helper, not the policy or GitHub authorization boundary.
GIT_TERMINAL_PROMPT=0 git \
  -c credential.helper= \
  -c http.extraHeader= \
  -c http.sslVerify=true \
  -c http.https://github.com/roy-nfisch/nyc-taxi-duration-mlops.git/.sslVerify=true \
  -c http.https://github.com/roy-nfisch/nyc-taxi-duration-mlops.git/.extraHeader= \
  -c "http.https://github.com/roy-nfisch/nyc-taxi-duration-mlops.git/.extraHeader=Authorization: Basic $auth" \
  "$@"
