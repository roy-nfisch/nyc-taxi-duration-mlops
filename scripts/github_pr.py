#!/usr/bin/env python3
"""VM-only REST PR client, invoked by git-with-openshell.sh.

Uses OpenShell's GITHUB_TOKEN placeholder, never a real token or gh login cache.
pr-list reads open PRs; pr-create requires reviewed head/base/title/body-file.
pr-edit changes only the title/body of a numbered open PR.
Only the fixed repository's REST pulls routes are used, not GraphQL.
Diagnostics go to stderr. --verbose enables timing and isolation details.
Credentials, request bodies and raw GitHub responses are never logged.
"""

import argparse
import json
import logging
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from time import perf_counter
from urllib.parse import urlencode

GH = '/sandbox/.local/bin/gh'
REPO = 'roy-nfisch/nyc-taxi-duration-mlops'
ENDPOINT = f'repos/{REPO}/pulls'
LOGGER = logging.getLogger(__name__)


def validation_details(output: str) -> list[str]:
    """Extract only allowlisted field/code pairs from a failed response."""
    try:
        response = json.loads(output)
    except (ValueError, TypeError):
        return []
    errors = response.get('errors', []) if isinstance(response, dict) else []
    if not isinstance(errors, list):
        return []
    details = []
    for error in errors[:10]:
        if not isinstance(error, dict):
            continue
        field, code = error.get('field'), error.get('code')
        if field in ('head', 'base', 'title', 'body') and code in (
            'missing', 'missing_field', 'invalid', 'already_exists', 'unprocessable',
        ):
            details.append(f'{field}:{code}')
    return details


def github_error(method: str, result: subprocess.CompletedProcess) -> RuntimeError:
    """Describe a failed request without including raw stdout or stderr."""
    match = re.search(r'\(HTTP ([1-5][0-9]{2})\)', result.stderr)
    status = f'HTTP {match.group(1)}' if match else f'gh exit {result.returncode}'
    details = validation_details(result.stdout)
    suffix = '; validation ' + ', '.join(details) if details else ''
    return RuntimeError(f'GitHub {method} failed ({status}{suffix}).')


def api(env, method, endpoint, payload=None):
    """Call the fixed GitHub host once, logging only request progress and status."""
    LOGGER.info('GitHub %s request started.', method)
    started = perf_counter()
    try:
        result = subprocess.run(
            [GH, 'api', '--hostname', 'github.com', '--method', method,
             '-H', 'Accept: application/vnd.github+json', endpoint,
             *(['--input', '-'] if payload is not None else [])],
            input=json.dumps(payload) if payload is not None else None,
            text=True, capture_output=True, env=env, timeout=60, check=False,
        )
    except subprocess.TimeoutExpired:
        LOGGER.warning('GitHub %s request timed out after 60 seconds.', method)
        raise
    except OSError:
        LOGGER.error('GitHub %s client could not be started.', method)
        raise
    LOGGER.debug('GitHub %s request completed in %.2f seconds.', method, perf_counter() - started)
    if result.returncode:
        error = github_error(method, result)
        LOGGER.error('%s', error)
        raise error
    try:
        response = json.loads(result.stdout)
    except ValueError:
        LOGGER.error('GitHub %s returned invalid JSON.', method)
        raise RuntimeError(f'GitHub {method} returned invalid JSON.') from None
    LOGGER.info('GitHub %s request succeeded.', method)
    return response


def branch(value: str) -> str:
    """Accept a Git branch name without allowing command-line options."""
    if value.startswith('-'):
        raise argparse.ArgumentTypeError('Invalid branch name')
    result = subprocess.run(['git', 'check-ref-format', '--branch', value],
                            capture_output=True, check=False)
    if result.returncode:
        raise argparse.ArgumentTypeError('Invalid branch name')
    return value


def parse_arguments(argv=None):
    """Validate command arguments before accessing credentials or GitHub."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['pr-list', 'pr-create', 'pr-edit'])
    parser.add_argument('--head', type=branch)
    parser.add_argument('--base', type=branch)
    parser.add_argument('--title')
    parser.add_argument('--number', type=int, help='Open PR number for pr-edit')
    parser.add_argument('--details', action='store_true', help='Print PR titles and bodies for pr-list')
    parser.add_argument('--body-file', type=Path)
    parser.add_argument('--verbose', action='store_true', help='Include safe diagnostic timing on stderr')
    args = parser.parse_args(argv)
    if args.command == 'pr-create':
        if not all((args.head, args.base, args.title, args.body_file)):
            parser.error('pr-create needs --head, --base, --title and --body-file')
        if args.head == args.base:
            parser.error('Head and base must differ.')
    if args.command == 'pr-edit':
        if args.number is None or args.number < 1 or not args.title or args.body_file is None:
            parser.error('pr-edit needs a positive --number, --title and --body-file')
        if args.head is not None or args.base is not None:
            parser.error('pr-edit cannot change head or base')
    elif args.number is not None:
        parser.error('--number is only supported by pr-edit')
    if args.details and args.command != 'pr-list':
        parser.error('--details is only supported by pr-list')
    return parser, args


def openshell_environment(parser: argparse.ArgumentParser) -> dict[str, str]:
    """Require the injected placeholder and remove gh auth/debug overrides.

    The caller must also supply a temporary GH_CONFIG_DIR before making requests.
    OpenShell TLS/CA settings are preserved.
    """
    if sys.platform != 'linux':
        parser.error('Run inside OpenShell, not on the Mac.')
    token = os.environ.get('GITHUB_TOKEN', '')
    prefix = 'openshell:resolve:env:'
    if not token.startswith(prefix) or not token[len(prefix):]:
        parser.error('Missing OpenShell placeholder; reconnect. Never paste a real token.')
    env = os.environ.copy()
    for key in ('GH_TOKEN', 'GH_ENTERPRISE_TOKEN', 'GITHUB_ENTERPRISE_TOKEN', 'GH_DEBUG', 'GH_HOST', 'GH_REPO'):
        env.pop(key, None)
    env['GH_PROMPT_DISABLED'] = '1'
    LOGGER.debug('OpenShell environment validated; gh auth/debug overrides removed.')
    return env


def pulls_endpoint(args: argparse.Namespace) -> str:
    """Build the open-PR query with optional head and base filters."""
    query = {'state': 'open', 'per_page': '100'}
    if args.head:
        query['head'] = f'{REPO.split("/")[0]}:{args.head}'
    if args.base:
        query['base'] = args.base
    return ENDPOINT + '?' + urlencode(query)


def description_body(args: argparse.Namespace, parser: argparse.ArgumentParser) -> str:
    """Read the reviewed description without logging its content or path."""
    if args.body_file.stat().st_size > 65536:
        parser.error('PR description exceeds 64 KiB.')
    body = args.body_file.read_text(encoding='utf-8')
    LOGGER.debug('Reviewed PR description loaded within the 64 KiB limit.')
    return body


def creation_payload(args: argparse.Namespace, parser: argparse.ArgumentParser) -> dict[str, str]:
    """Build the reviewed creation payload with explicit branch names."""
    return {'head': args.head, 'base': args.base, 'title': args.title,
            'body': description_body(args, parser)}


def edit_pull_request(env, args: argparse.Namespace, parser: argparse.ArgumentParser, prs) -> None:
    """Edit only title/body on a numbered open PR in the fixed repository."""
    if not any(pr['number'] == args.number for pr in prs):
        parser.error('Open PR not found in the returned list; no edit attempted')
    payload = {'title': args.title, 'body': description_body(args, parser)}
    updated = api(env, 'PATCH', f'{ENDPOINT}/{args.number}', payload)
    if updated.get('number') != args.number or any(updated.get(key) != value for key, value in payload.items()):
        raise RuntimeError('PR edit response did not confirm the requested title and body.')
    print(f'Updated PR: {updated["html_url"]}')


def recover_creation(env, endpoint, error) -> None:
    """Check once after an uncertain POST, without ever retrying creation."""
    reason = 'GitHub POST timed out.' if isinstance(error, subprocess.TimeoutExpired) else str(error)
    LOGGER.warning('PR creation failed or is uncertain; checking for an existing PR. No POST retry.')
    try:
        recovered = api(env, 'GET', endpoint)
    except (RuntimeError, subprocess.TimeoutExpired):
        LOGGER.error('Follow-up PR check failed; creation remains uncertain.')
        raise RuntimeError(f'{reason} Follow-up PR check failed; creation is uncertain. No POST retry made.') from None
    if not recovered:
        LOGGER.warning('Follow-up check found no matching open PR.')
        raise RuntimeError(f'{reason} No matching open PR found. No POST retry made.') from None
    LOGGER.info('Follow-up check found an existing PR.')
    print(f'PR found after uncertain creation: {recovered[0]["html_url"]}')


def create_pull_request(env, endpoint, payload) -> None:
    """Submit one creation request and recover through a read-only lookup."""
    LOGGER.info('No matching open PR found; submitting one creation request.')
    try:
        pr = api(env, 'POST', ENDPOINT, payload)
    except (RuntimeError, subprocess.TimeoutExpired) as error:
        recover_creation(env, endpoint, error)
        return
    LOGGER.info('PR creation completed.')
    print(f'Created PR: {pr["html_url"]}')


def main(argv=None) -> int:
    """Coordinate validated input, isolated gh configuration and PR operations."""
    parser, args = parse_arguments(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format='%(levelname)s %(message)s', stream=sys.stderr)
    env = openshell_environment(parser)
    with tempfile.TemporaryDirectory(prefix='openshell-gh-') as config:
        env['GH_CONFIG_DIR'] = config
        LOGGER.debug('Using temporary gh configuration; persistent accounts are ignored.')
        endpoint = pulls_endpoint(args)
        prs = api(env, 'GET', endpoint)
        LOGGER.info('Open PR lookup returned %d result(s).', len(prs))
        if args.command == 'pr-edit':
            edit_pull_request(env, args, parser, prs)
        elif args.command == 'pr-list' and args.details:
            print(json.dumps([{key: pr.get(key) for key in ('number', 'title', 'body', 'html_url')}
                              for pr in prs], indent=2))
        elif args.command == 'pr-list':
            for pr in prs:
                print(f'#{pr["number"]} {pr["html_url"]}')
            print(f'Open PRs returned: {len(prs)} (up to 100; use --head/--base to narrow).')
        elif prs:
            LOGGER.info('Matching open PR found; skipping creation.')
            print(f'Existing PR: {prs[0]["html_url"]}; no duplicate created.')
        else:
            create_pull_request(env, endpoint, creation_payload(args, parser))
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
        print(f'PR client stopped: {error}', file=sys.stderr)
        sys.exit(1)
