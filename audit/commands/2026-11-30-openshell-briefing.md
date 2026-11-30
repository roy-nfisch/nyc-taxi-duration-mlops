# OpenShell setup briefing — 2026-11-30

Chat ID: `01a21d47-7197-7fb2-b890-f0b3538a517a`

Purpose: Sync the OpenShell guide, prepare to develop the taxi MLOps project in OpenShell, and keep a learnable command trail.

- Implementation focus: 40% OpenShell architecture, 60% taxi MLOps.
- Final presentation time: 60% OpenShell architecture, 40% taxi MLOps. Show the actual workspace and access boundaries, then demo training, serving and monitoring.
- Guide synced at `0620f1a`. Target: one project checkout inside OpenShell, Codex Desktop in Tart and VS Code connecting to that checkout, host-side gateway administration and real credentials kept outside. Use Jupyter inside OpenShell if needed.
- Next: verify the active VM and sandbox identity, check for an existing project checkout before cloning, and establish the locked taxi training baseline. No VM changes made in this session.
- Log commands with their execution context and outcome; omit secrets or redact arguments that contain them.

## Host shell commands

```sh
git -C ~/Projects/Berlin/openshell-dev-guide status -sb; git -C ~/Projects/Berlin/openshell-dev-guide log -6 --oneline; rg --files ~/Projects/Berlin/openshell-dev-guide | head -35; git status -sb; ls -a

ls -la audit audit/commands; rg -n 'Codex|policy|workspace|Docker' ~/Projects/Berlin/openshell-dev-guide/README.md | head -35; ls -a ~/Projects/Berlin/openshell-dev-guide | head -35; printenv CODEX_THREAD_ID

sed -n '1,110p' ~/Projects/Berlin/openshell-dev-guide/README.md; rg -n 'git clone|workspace|status' ~/Projects/Berlin/openshell-dev-guide/OPERATIONS.md | head -25; git -C ~/Projects/Berlin/openshell-dev-guide remote -v; cat Agent.md

git -C ~/Projects/Berlin/openshell-dev-guide pull --ff-only; git -C ~/Projects/Berlin/openshell-dev-guide log -1 --oneline
```

Read-only inspection succeeded; the guide pull reported already up to date. The project had an existing uncommitted `.gitignore` edit. Created this audit entry with a file patch, then checked:

```sh
git diff --check; git status --short; ls audit/commands
```

## Connection follow-up (Mac host, OpenShell guide checkout)

```sh
rg -n 'ssh |Remote|relay|connect' SSH-RELAY.md apps/codex.md | head -55
sed -n '64,90p' apps/codex.md; rg -n 'ssh [a-z]|Hosts|Settings|/workspace' apps/ssh.md | tail -30
```

Confirmed the documented SSH alias and workspace path. No remote connection attempted from this chat.

## SSH alias troubleshooting

Tart command reported by user: `ssh develop-workspace` → hostname could not be resolved.

Host commands (OpenShell guide checkout):

```sh
rg -n -A14 -B4 'Host develop-workspace|ssh -G|Include' apps/ssh.md | head -105
rg -n 'guest-ssh|\.ssh/config|ssh develop-workspace' apps/ssh.md; rg -n '^(Host|  HostName|  ProxyCommand)' config/guest-ssh.example.conf
```

The Tart SSH profile needs the documented relay `ProxyCommand`; the alias is not a DNS name.

Hostname documentation follow-up: inspected `apps/ssh.md` (host-key pinning and proxy sections), read `/Users/roy/Projects/Berlin/AGENTS.md`, and updated the SSH guide using a file patch. Added generic `.local` hostname instructions, matching known-host labels, and listener/source-address limitations. Verification: `git diff --check; git diff --stat` in the guide checkout. No SSH configuration changes or commits in this follow-up.

Completeness review: read `apps/ssh.md` key generation and trust sections with `sed -n '100,170p'` and `sed -n '198,265p'`; searched for common error phrases with `rg`. Added account distinctions, authorized_keys versus known_hosts, explicit hostname placeholder replacement, and a troubleshooting table. Retained the guide's existing recommendation for a passphrase-protected Tart client key unlocked in its own agent, rather than repeating earlier chat advice to omit a passphrase. `git diff --check; git diff --stat` passed. No runtime config changes or commits.

Tart diagnostic reported by user: `ssh -G develop-workspace | grep -E '^(hostname|user|proxycommand) '` returned the default user and no proxy. Reviewed the profile template from the Mac guide checkout:

```sh
sed -n '1,100p' config/guest-ssh.example.conf; sed -n '70,104p' apps/ssh.md
```
