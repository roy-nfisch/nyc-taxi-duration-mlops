#!/usr/bin/env python3
"""VM-only REST PR client, invoked by git-with-openshell.sh.

Uses OpenShell's GITHUB_TOKEN placeholder, never a real token or gh login cache.
pr-list reads open PRs; pr-create requires reviewed head/base/title/body-file.
Only the fixed repository's REST pulls collection is used, not GraphQL.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from urllib.parse import urlencode

GH = '/sandbox/.local/bin/gh'
REPO = 'roy-nfisch/mle-mlops-project'
ENDPOINT = f'repos/{REPO}/pulls'


def api(env, method, endpoint, payload=None):
    result = subprocess.run(
        [GH, 'api', '--hostname', 'github.com', '--method', method,
         '-H', 'Accept: application/vnd.github+json', endpoint,
         *(['--input', '-'] if payload is not None else [])],
        input=json.dumps(payload) if payload is not None else None,
        text=True, capture_output=True, env=env, timeout=60, check=False,
    )
    if result.returncode:
        # Do not echo arbitrary HTTP output or authentication headers.
        raise RuntimeError(f'GitHub {method} failed (gh exit {result.returncode}); check permissions and OpenShell denials.')
    return json.loads(result.stdout)


def branch(value):
    if value.startswith('-'):
        raise argparse.ArgumentTypeError('Invalid branch name')
    result = subprocess.run(['git', 'check-ref-format', '--branch', value],
                            capture_output=True, check=False)
    if result.returncode:
        raise argparse.ArgumentTypeError('Invalid branch name')
    return value


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['pr-list', 'pr-create'])
    parser.add_argument('--head', type=branch)
    parser.add_argument('--base', type=branch)
    parser.add_argument('--title')
    parser.add_argument('--body-file', type=Path)
    args = parser.parse_args(argv)
    if sys.platform != 'linux':
        parser.error('Run inside OpenShell, not on the Mac.')
    token = os.environ.get('GITHUB_TOKEN', '')
    if not token.startswith('openshell:resolve:env:') or not token[len('openshell:resolve:env:'):]:
        parser.error('Missing OpenShell placeholder; reconnect. Never paste a real token.')
    if args.command == 'pr-create' and not all((args.head, args.base, args.title, args.body_file)):
        parser.error('pr-create needs --head, --base, --title and --body-file')
    if args.command == 'pr-create' and args.head == args.base:
        parser.error('Head and base must differ.')
    env = os.environ.copy()
    for key in ('GH_TOKEN', 'GH_ENTERPRISE_TOKEN', 'GITHUB_ENTERPRISE_TOKEN', 'GH_DEBUG', 'GH_HOST', 'GH_REPO'):
        env.pop(key, None)
    env['GH_PROMPT_DISABLED'] = '1'
    # Ignore persistent gh accounts/configuration, while preserving OpenShell TLS/CA.
    with tempfile.TemporaryDirectory(prefix='openshell-gh-') as config:
        env['GH_CONFIG_DIR'] = config
        query = {'state': 'open', 'per_page': '100'}
        if args.head:
            query['head'] = f'{REPO.split("/")[0]}:{args.head}'
        if args.base:
            query['base'] = args.base
        endpoint = ENDPOINT + '?' + urlencode(query)
        prs = api(env, 'GET', endpoint)
        if args.command == 'pr-list':
            for pr in prs:
                print(f'#{pr["number"]} {pr["html_url"]}')
            print(f'Open PRs returned: {len(prs)} (up to 100; use --head/--base to narrow).')
            return 0
        if prs:
            print(f'Existing PR: {prs[0]["html_url"]}; no duplicate created.')
            return 0
        if args.body_file.stat().st_size > 65536:
            parser.error('PR description exceeds 64 KiB.')
        body = args.body_file.read_text(encoding='utf-8')
        payload = {'head': args.head, 'base': args.base, 'title': args.title, 'body': body}
        try:
            pr = api(env, 'POST', ENDPOINT, payload)
        except (RuntimeError, subprocess.TimeoutExpired):
            # POST may have succeeded before a timeout. Never blindly retry it.
            recovered = api(env, 'GET', endpoint)
            if recovered:
                print(f'PR found after uncertain creation: {recovered[0]["html_url"]}')
                return 0
            raise RuntimeError('Creation failed or is uncertain. No POST retry made; check PRs before retrying.') from None
        print(f'Created PR: {pr["html_url"]}')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
        print(f'PR client stopped: {error}', file=sys.stderr)
        sys.exit(1)
