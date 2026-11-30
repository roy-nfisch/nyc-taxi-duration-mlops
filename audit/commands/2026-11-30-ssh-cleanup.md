# Mac SSH cleanup

Chat ID: `01a21d47-7197-7fb2-b890-f0b3538a517a`

Purpose: inventory SSH configuration safely and reduce obsolete backup clutter without interrupting working connections. Private keys and authorized-key contents were not printed.

## Inspection commands (Mac host)

```sh
ls -ld /Users/roy/.ssh
find /Users/roy/.ssh -maxdepth 2 -type f -exec stat -f '%Sp %Sm %N' -t '%Y-%m-%d' {} \;
cat /Users/roy/.ssh/config
ssh -G mle-week06 | awk '$1 ~ /^(hostname|user|proxycommand|identityfile|userknownhostsfile)$/'
ps -axo pid,command | rg '[s]shd|[o]penshell.*ssh'
lsof -nP -iTCP:22982 -iTCP:22983 -sTCP:LISTEN
```

Also inspected configuration directives only in `dr181-relay.VT3oa5/config` and `mle-week06-sshd.conf`, and selected Host/connection directives from the main config. The first process-list attempt was sandbox-denied; the authorized retry succeeded.

Findings: the active relay uses `mle-week06-sshd.conf` on port 22982, not the older `config` targeting `berlin-dev`. Both share a host key: do not remove the directory. The Mac client alias is `mle-week06`; `develop-workspace` is the guide's example. The `demologic-dev` client entry disables host-key verification; flag for separate review rather than changing it blindly.

## Recoverable cleanup commands

```sh
mkdir -m 700 /Users/roy/.ssh/archive-2026-11-30
mv /Users/roy/.ssh/known_hosts.old /Users/roy/.ssh/archive-2026-11-30/known_hosts.old
mv /Users/roy/.ssh/config.before-mle-week06-1795814642764371000 /Users/roy/.ssh/archive-2026-11-30/config.before-mle-week06-1795814642764371000
ssh -G mle-week06 >/dev/null
ssh -G github.com-neuefische >/dev/null
ssh -G github.com >/dev/null
```

Outcome: two backup files archived, nothing deleted. All three SSH config-resolution checks passed; these checks do not authenticate or prove remote connectivity. Keys, active config, known-host files, and running sessions were preserved. Do not archive older relay settings or LAN aliases until their owners confirm retirement.
