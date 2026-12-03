# Set up GitHub access from OpenShell

Follow these seven stages when configuring Git access. The verification
section records the operations tested in this workspace. We have one checkout at
`/sandbox/mle-mlops-project`. Git commits, fetches and approved pushes run there.
The intended provider configuration stores the real GitHub token in the
trusted Mac-side credential store and supplies an opaque placeholder to the
workload. Push permission allows the reviewed branch updates. The verification
section distinguishes observed operations from configuration still to inspect.

## 1. GitHub browser: choose permissions

**Keep Tart clipboard sharing enabled as chosen for this workspace.** Shared
clipboard contents can reach Tart even when pasted only into a Mac terminal.
Enter the real token without using the clipboard—for example, type it directly
into the trusted Mac's hidden prompt. Do not copy it or paste it into the guest.
The hidden prompt does not prevent clipboard exposure or protect against other
processes running as the Mac user. Keep host-side agent tools inactive during
secret entry and access administration; do not claim zero exposure if the token
was copied on the host. Revoke/rotate a potentially exposed token.

Sign in as **roy-nfisch**, the student account, not the personal guide account.
In GitHub's **account settings, not repository settings**:
**avatar → Settings → Developer settings → Personal access tokens →
Fine-grained tokens → Generate new token**.

- Select the correct resource owner and **Only select repositories → nyc-taxi-duration-mlops**.
- Set an expiry and **Repository permissions → Contents → Read and write**.
- Workflow-file updates need additional permission, explicitly enabled by the
  developer for this project. See the recorded capabilities below. Ordinary
  source pushes do not require that additional permission.
- Protect `main` through the repository's **Settings → Rules → Rulesets**:
  intended PR checks/review, no force pushes/deletions, and reviewed bypass rights.
  A token acts as its owner; a bypass-capable account can bypass rules too.
- Keep privileged CI/deployment secrets away from agent-controlled branch jobs.
  A push can run Actions; approve those effects separately from merging/deploying.

Use a separate private scratch repository/token for initial acceptance before
the real repository. Read success on a public repository does not prove token
authentication. Do not put the token in chat, the VM clipboard or a source file.

### Permissions enabled for this project

The developer enabled the following capabilities on the Mac-held GitHub token:

| Capability | Fine-grained permission name | Observed evidence |
|---|---|---|
| Read and push repository contents | Contents: Read and write | Authenticated fetches and branch pushes succeeded |
| List and create pull requests | Pull requests: Read and write | Scripted PR creation succeeded, including PR #5 |
| Create or update workflow files | Workflows: Read and write | The developer enabled workflow permission after GitHub rejected the CI push; the same commit then pushed successfully |

These are recorded capabilities, not an inspection of the token settings page.
The exact token type, complete scope list, expiry and repository selection have
not been independently inspected. For a classic PAT, GitHub's rejection named
missing `workflow` scope; classic scope names differ from the fine-grained
permission names shown above. Never put the token value in this document.

Token permissions and OpenShell request rules are separate. Updating token
permission does not add commands to the helper or allow new API paths.
The script supports Git transport, PR listing/creation and a
`pr-edit` command for title/body changes, but its edit request failed and
has not been verified through OpenShell. There is still no Actions-status
command. The documented API grant covers the repository's `/pulls` collection. Reading workflow runs/jobs would require a reviewed script
extension and corresponding read-only OpenShell API rules. Whether the current
token already permits those reads remains unverified. Workflow-file write
permission alone does not demonstrate that the complete access path works.

## 2. Mac terminal: stage, lint and import the scoped profile

Use the **physical Mac**, not Tart, and run from this repository's checkout.
Administrative rules stay under its `config/openshell` directory; never store a
token, environment dump or credential cache there. Do not synchronize another
checkout automatically.

```zsh
export OPENSHELL_GATEWAY=openshell
export OPENSHELL_WORKSPACE=default
openshell gateway info
umask 077
mac_project="$(git rev-parse --show-toplevel)"
config_dir="$mac_project/config/openshell"
mkdir -p "$config_dir"
```

Before downloading/exporting, keep runtime staging files local using the Mac
repository's **local exclude file** (not a VM rule or a source synchronization):

```zsh
mac_project="$(git rev-parse --show-toplevel)"
exclude_file=$(git -C "$mac_project" rev-parse --path-format=absolute --git-path info/exclude)
vim "$exclude_file"
```

Preserve existing entries and add these three lines if absent:

```gitignore
/config/openshell/base-policy.txt
/config/openshell/mle-week06-policy.yaml
/config/openshell/github-credential.downloaded.yaml
```

Check that **all three paths** are printed; keep the source
`github-credential.yaml` reviewable, not excluded:

```zsh
git -C "$mac_project" check-ignore -- config/openshell/base-policy.txt \
  config/openshell/mle-week06-policy.yaml config/openshell/github-credential.downloaded.yaml
```

Now download the non-secret profile into its staging filename:

```zsh
test ! -e "$config_dir/github-credential.downloaded.yaml"
scp -O mle-week06:/sandbox/mle-mlops-project/config/openshell/github-credential.yaml \
  "$config_dir/github-credential.downloaded.yaml"
```

Run commands individually; stop on an unexpected result. If a previous staged
download exists, review it or choose a new staging name—do not overwrite it.
If `github-credential.yaml` already exists, compare it before editing:

```zsh
diff -u "$config_dir/github-credential.yaml" "$config_dir/github-credential.downloaded.yaml"
vim "$config_dir/github-credential.yaml"
```

Here diff exit 1 means differences to review, not approval to overwrite them.
If no active source file exists, create it without overwriting one:

```zsh
cp -n "$config_dir/github-credential.downloaded.yaml" "$config_dir/github-credential.yaml"
```

The repository source is `config/openshell/github-credential.yaml`.
Its ID is **mle-week06-github**, bound to this repository's `.git/**` subtree,
with reads only and no GitHub API grant. Verified image paths are `/usr/bin/git`
and `/usr/lib/git-core/git-remote-http`; recheck them if the image changes.

```zsh
openshell profile lint -f "$config_dir/github-credential.yaml"
openshell profile import -f "$config_dir/github-credential.yaml"
```

Only import if that ID is new. If it exists, export and compare the active
profile, then follow the guide's reviewed update process preserving its
resource version. Editing a source file does not change imported active state.

## 3. Mac terminal: enter the token privately and attach it

Follow stage 1's no-clipboard token-entry and trusted-Mac guidance first;
clipboard sharing itself stays enabled.
Run the following inline in a **trusted Mac zsh terminal**. Do not execute a
VM/repository-provided secret-entry script on the Mac. Rehearse with a dummy
credential first; enter the real token privately only after reviewing the setup.

```zsh
(
  set +x
  IFS= read -rs 'GITHUB_TOKEN?GitHub token (hidden): ' || exit 1
  printf '\n'
  [[ -n "$GITHUB_TOKEN" ]] || { print -u2 'No token entered.'; exit 1; }
  export GITHUB_TOKEN
  openshell provider create --name mle-week06-github-key --type mle-week06-github \
    --credential GITHUB_TOKEN
)
openshell sandbox provider attach mle-week06 mle-week06-github-key --wait
```

Do not create a duplicate if this record already exists: inspect non-secret
metadata and use the installed CLI's reviewed update procedure with the same
hidden-input discipline. Check for overlapping attached providers too. Do not
print the token or placeholders, forward an agent, or copy login caches.
Other Codex/GitHub integrations are separate permission paths, not required here.

## 4. Mac terminal: create the complete editable base policy

These files do not exist just because a snippet was pasted. Stage 2's Mac-local
exclude rules must be checked before exporting. The VM's ignore rules do not
protect the Mac staging folder. If choosing different staging filenames, add
and verify their local exclusions too. Keep the source profile reviewable;
do not commit private runtime exports.

```zsh
test ! -e "$config_dir/base-policy.txt"
test ! -e "$config_dir/mle-week06-policy.yaml"
openshell --color never policy get mle-week06 --base > "$config_dir/base-policy.txt"
sed '1,/^---$/d' "$config_dir/base-policy.txt" > "$config_dir/mle-week06-policy.yaml"
grep -Eq '^version:[[:space:]]*1([[:space:]]|$)' "$config_dir/mle-week06-policy.yaml"
vim "$config_dir/mle-week06-policy.yaml"
```

Run each line only after the previous check succeeds. Existing files require
review/new staging filenames. Inspect the export: the verified CLI prints status
lines then `---`, followed by YAML. Stop if extraction is empty or unexpected.
Never edit `--full` output as the base. `policy set` replaces the complete base:
preserve existing filesystem, Landlock, process **and** network settings.

Under its existing `network_policies:` mapping, add this **fragment**, not a
standalone policy file:

```yaml
  mle_week06_github_push:
    name: mle-week06-github-push
    endpoints:
      - host: github.com
        port: 443
        protocol: rest
        enforcement: enforce
        rules:
          - allow: {method: GET, path: /roy-nfisch/nyc-taxi-duration-mlops.git/info/refs*}
          - allow: {method: POST, path: /roy-nfisch/nyc-taxi-duration-mlops.git/git-upload-pack}
          - allow: {method: POST, path: /roy-nfisch/nyc-taxi-duration-mlops.git/git-receive-pack}
    binaries:
      - path: /usr/bin/git
      - path: /usr/lib/git-core/git-remote-http
```

The profile binds the credential to `.git/**` and contributes reads. The base
rule deliberately adds receive-pack for pushes. These are separate checks;
overlapping effective grants can broaden network access. Do not apply this
snippet alone or loosen base isolation to make Git work.

## 5. Mac terminal: lint, apply and inspect

After human review of the **full** policy:

```zsh
openshell policy lint "$config_dir/mle-week06-policy.yaml"
openshell policy set mle-week06 --policy "$config_dir/mle-week06-policy.yaml" --wait
openshell policy list mle-week06
openshell policy get mle-week06 --full
```

Confirm the loaded revision, intended binaries/repository, and composed provider
rules. Profile lint or a source edit is not evidence of live enforcement.
Network changes may close existing connections; reconnect clients as needed.

## 6. OpenShell: start a fresh shell and check Git authentication

Reconnect the remote client/start a fresh workload process after attachment.
Existing kernels/shells can lack the provider environment. From the repository:

```sh
cd /sandbox/mle-mlops-project
sh scripts/git-with-openshell.sh ls-remote \
  https://github.com/roy-nfisch/nyc-taxi-duration-mlops.git HEAD
```

The VM-only helper rejects missing/raw tokens before invoking Git. It checks
the `openshell:resolve:env:` prefix, base64-encodes only that opaque placeholder
for Basic auth, clears helper/header fallbacks and common Git traces, and keeps
TLS verification plus the injected CA. It refuses an inherited TLS-bypass
environment flag and overrides Git's repository TLS setting. NVIDIA documents proxy decoding,
placeholder replacement and re-encoding. Encoding is not encryption.

The helper is an authentication adapter, **not** an authorization boundary.
The runtime policy and GitHub token/repository rules enforce access. It supports
`ls-remote`, `fetch`, `pull`, and `push`; ordinary local Git needs no credential.
Desktop/VS Code push buttons do not automatically use this helper. `gh api user`
also does not prove Git's HTTPS authentication works. Do not enable HTTP tracing
or use `GIT_SSL_NO_VERIFY` to investigate a failure.

## 7. OpenShell: normal branch work, then a browser PR

First verify the same design in a separate scratch repository/token: authenticated
read, denied push before its write grant, allowed push afterward, and rejection
outside scope/protected branches for the intended reason. A dry-run is not full
write acceptance. Never test destructive operations against real project branches.

When the real workflow is verified, inspect status/history and choose your new
branch. Commands below are examples requiring user approval, not run here:

```sh
git status -sb
git remote -v
sh scripts/git-with-openshell.sh fetch origin
git log --oneline --left-right HEAD...origin/main
git switch -c feature/your-change
# Edit and test. Stage only the intended files, not all existing notebook changes.
git add path/to/reviewed-file
git diff --cached
git commit -m "Describe the change"
sh scripts/git-with-openshell.sh push -u origin HEAD:refs/heads/feature/your-change
```

The setup branch histories have been reconciled, and the helper and its tests
are published in PR #2. For future work, inspect unexpected divergence before
integrating changes and preserve existing worktree edits.
Review all new commits for secrets, including ones absent from the final diff.
Create a PR through the approved script after the developer explicitly requests
publication; see the scripted PR instructions below. Review/merge remains a
separate decision. If a token refuses workflow-file changes, stop and report the
error. The developer explicitly enabled workflow permission for this project;
never broaden it automatically.
DVC/LFS storage needs its own approved scope.

## Verification and status

Synthetic helper tests (no real credentials/network):

```sh
uv run --locked python -m unittest discover -s tests/security -p 'test_git_wrapper.py' -v
```

These cover credential rejection, scoped header construction, traces, TLS/CA,
argument boundaries, encoding failures and Git exit codes. Run the synthetic
tests after changing the helper or its tests. For application or notebook
changes, run the relevant project checks.

The helper successfully ran `ls-remote`, fetched the setup branch and pushed
commits to that existing branch. The local and remote histories were reconciled,
and the helper, its tests and `Agent.md` were published through the script.
A public repository read alone does not establish authentication. The successful
push verifies write access for the exercised repository and branch.

Token scope/storage, the complete effective policy, delivery to every fresh
process and GitHub branch safeguards still need independent verification.
The profile and policy examples describe the intended configuration. Check the
loaded gateway configuration before claiming that other destinations, branches
or operations are blocked. Each commit or push requires an explicit user
request under `Agent.md`.

References: [OpenShell Git guide](https://github.com/roygrssmn/openshell-dev-guide/blob/main/apps/github.md),
[NVIDIA v0.1.10 tutorial](https://docs.nvidia.com/openshell/v0.1.10/tutorials/github-push-access),
and [credential binding](https://docs.nvidia.com/openshell/v0.1.10/how-it-works/providers/profiles#understand-static-credential-endpoint-binding).

## Scripted pull requests with GitHub CLI

`gh` is installed at `/sandbox/.local/bin/gh`. OpenShell permits only GET/POST on this repository’s REST `/pulls` collection. The existing Mac-held Git credential is reused through its Authorization placeholder; real tokens are not copied into the VM. The token must also have **Pull requests: Read and write** on GitHub. No merge, update, delete, GraphQL or general API access was added. Profile binary paths apply to all its endpoints, so its existing Git binaries also share this narrow endpoint grant.

Inside the OpenShell checkout:

```sh
# Read existing PRs before publishing.
sh scripts/git-with-openshell.sh pr-list --head codex/your-branch --base main
# Only after the developer explicitly requests this PR and reviews its content:
sh scripts/git-with-openshell.sh pr-create --head codex/your-branch --base main --title "Reviewed title" --body-file /sandbox/pr-description.md
```

The wrapper uses `gh api` with REST, not `gh pr create` (which can need GraphQL and additional routes). It ignores local gh accounts, accepts only the OpenShell placeholder, keeps verified TLS, checks for an existing PR, and never automatically repeats an uncertain POST. No `gh auth login` is needed inside the VM. After a rebuild, reinstall the reviewed gh release and retain the profile’s exact binary path.

Acceptance: gh 2.106.0 installed from the official ARM64 release with its published checksum verified. OpenShell applied the scoped profile. The initial GitHub HTTP 403 was resolved after the developer updated the token permission. Scripted PR listing and Git ls-remote both succeeded. Synthetic security checks passed (13 tests and 9 subtests). No PR was created during setup; actual creation remains a separate publication action.


### PR metadata editing

The helper provides `pr-list --details` for title/body inspection and
`pr-edit --number NUMBER --title TITLE --body-file FILE` for an explicitly
requested title/body update. The edit operation uses PATCH on the fixed
repository's `/pulls/NUMBER` endpoint, cannot change branches or merge a PR,
and is never automatically retried. Synthetic tests pass.

Reading PR details succeeded. The first PR #5 edit failed with
`GitHub PATCH failed (gh exit 1)`; the failure did not expose raw API output.
The documented Mac-managed API allowlist currently covers GET/POST on the pulls
collection, so a scoped PATCH grant for the target PR would be needed for
editing. No policy rule was changed from the VM. PR #5's requested title/body
update remains unapplied.
