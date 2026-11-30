# Rename the Mac OpenShell relay directory

Chat ID: `01a21d47-7197-7fb2-b890-f0b3538a517a`

Purpose: replace a stale relay folder name while preserving SSH identities and connection restrictions. No commits authorized.

Inspection searched path references in SSH config, LaunchAgents, the OpenShell guide and the project. It inspected relay configs and the listener process. Only the two relay configs had operational references; historical audit paths stay unchanged.

Baseline checks (Mac host):

```sh
test ! -e /Users/roy/.ssh/openshell-relay
/usr/sbin/sshd -t -f /Users/roy/.ssh/dr181-relay.VT3oa5/mle-week06-sshd.conf
ssh -o BatchMode=yes -o ConnectTimeout=15 mle-week06 'hostname; pwd'
```

Result: configuration valid; remote hostname `mle-week06`, working directory `/sandbox`.

Migration commands (Mac host; listener PID 49781 verified immediately before this migration):

```sh
set -eu
test ! -e /Users/roy/.ssh/openshell-relay
mkdir -p -m 700 /Users/roy/.ssh/archive-2026-11-30/relay-rename-backup
cp -p /Users/roy/.ssh/dr181-relay.VT3oa5/config /Users/roy/.ssh/archive-2026-11-30/relay-rename-backup/config
cp -p /Users/roy/.ssh/dr181-relay.VT3oa5/mle-week06-sshd.conf /Users/roy/.ssh/archive-2026-11-30/relay-rename-backup/mle-week06-sshd.conf
mv /Users/roy/.ssh/dr181-relay.VT3oa5 /Users/roy/.ssh/openshell-relay
perl -pi -e 's{/Users/roy/\.ssh/dr181-relay\.VT3oa5/}{/Users/roy/.ssh/openshell-relay/}g' /Users/roy/.ssh/openshell-relay/config /Users/roy/.ssh/openshell-relay/mle-week06-sshd.conf
/usr/sbin/sshd -t -f /Users/roy/.ssh/openshell-relay/mle-week06-sshd.conf
/usr/sbin/sshd -t -f /Users/roy/.ssh/openshell-relay/config
kill -TERM 49781
/usr/sbin/sshd -f /Users/roy/.ssh/openshell-relay/mle-week06-sshd.conf
```

Config backups contain the original paths and are intentionally retained outside the active relay directory. Keys and allowlists move unchanged; no credentials are logged.

First attempt stopped at `mkdir -m 700` because the archive parent directory no longer existed. No relay files were changed. Rechecked source/target directories and listener PID; retry creates the missing backup parents with `mkdir -p -m 700`.

## Recorded inspection and verification commands

```sh
rg -l --hidden --fixed-strings 'dr181-relay.VT3oa5' /Users/roy/.ssh /Users/roy/Library/LaunchAgents /Users/roy/Projects/Berlin/openshell-dev-guide /Users/roy/neue-fische/week_22/mle-mlops-project --glob '!*.log' --glob '!audit/**' --glob '!.git/**'; ps -axo pid,ppid,command | rg '[s]shd.*dr181|[s]sh-proxy.*mle-week06'; sed -n '1,120p' /Users/roy/.ssh/dr181-relay.VT3oa5/mle-week06-sshd.conf; cat /Users/roy/.ssh/dr181-relay.VT3oa5/config
ls -ld /Users/roy/.ssh/dr181-relay.VT3oa5 /Users/roy/.ssh/openshell-relay /Users/roy/.ssh/archive-2026-11-30 2>/dev/null
ps -p 49781 -o pid=,command=
lsof -nP -iTCP:22982 -sTCP:LISTEN; ssh -o BatchMode=yes -o ConnectTimeout=15 mle-week06 'hostname; pwd'; rg -l --fixed-strings 'dr181-relay.VT3oa5' /Users/roy/.ssh/config /Users/roy/.ssh/openshell-relay/config /Users/roy/.ssh/openshell-relay/mle-week06-sshd.conf || test "$?" -eq 1; ps -axo pid,command | rg '[s]shd.*openshell-relay|[s]sh-proxy.*mle-week06'
```

Result: both configs validate. Relay listener now uses the new path on the same address/port, the pre-existing proxy session remains alive, and a new Mac-to-OpenShell SSH check returned `mle-week06` and `/sandbox`. No old paths remain in the checked active configs. A fresh connection from Tart through the relay still needs user verification; the Mac direct SSH test does not exercise the Tart client credentials. Existing audit entries retain historical paths.
