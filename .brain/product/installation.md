# Installation and distribution

Status: Active
Applies to: skills/code-discipline/scripts/install.py, skills/code-discipline/scripts/install_local.py, .claude-plugin/plugin.json, .codex-plugin/plugin.json
Source: README.md, project-setup-chat.md, commits cfa2037, edb3c97, 3a5cfde, 864a4ac, 2861058, 066366b

## Personas

### Developer installing the skill

Installs code-discipline into one repository or for every repository on the
computer. Expects Codex and Claude Code to see the same copy.

## Invariants

### One copy serves both agents

Codex reads `.agents/skills/code-discipline`. Claude Code reads a
`.claude/skills` link to the same files. A global install creates the same
paths under `$HOME`. Source: README.md, "Install and set up".

### Updates keep the project's work

An update keeps the repository's configuration, refreshes the pinned
toolchains and the saved HTML, and restores the `.claude/skills` link.
Source: README.md, "Update"; commit 3a5cfde.

### Every recorded install can update

Each install is recorded in `~/.agents/code-discipline-installs.json`.
`--update-all` refreshes every recorded copy that is still a code-discipline
install, and skips the rest. One copy that fails does not stop the others;
the command names it and fails at the end. When an install cannot be
recorded, the skill still works, and a warning says that `--update-all` will
skip it. Source: commits 3a5cfde, 066366b.

### Old installers can still update

An installer from any earlier version can update to the current one. The
handoff to the downloaded installer covers both `--update-current` and
`--update-all`. Decision: [0006](../decisions/0006-installer-handoff.md).
Source: commit 3a5cfde; `update_flag` in install.py.

### One install uses one revision

The installer first turns the requested ref into one full commit hash. It
then downloads every skill file from that commit. Every file of one install
comes from the same commit, even when the branch moves meanwhile.
Source: commit edb3c97; `resolve_reference` in install.py.

### Downloads survive a broken Python HTTPS

When Python cannot fetch a URL, the installer retries with `curl` under the
same size limit. An install does not fail only because the system Python
cannot do HTTPS. Source: commit cfa2037; `download_with_curl` in install.py.

### An unmanaged path is never replaced

The installer replaces only a copy it manages. When the Claude Code path
already leads to the installed files through a link, it stays as it is.
Source: project-setup-chat.md; commit 066366b.

### Run results stay out of commits

`--init` adds `.quality/.gitignore` when there is none. It also checks saved
settings and exits 2 on a value that would stop a run.
Source: quality-loop.md; commit 066366b.

### The installer copies code-discipline only

`install.py` installs code-discipline alone. agent-response,
architecture-simplifier, project-brain and prove-it arrive only through the
plugin.
Source: `SKILL_FILES` in install.py.

## Contracts

### Plugin manifests

`.claude-plugin/plugin.json` and `.codex-plugin/plugin.json` name the plugin
`code-skills`, version 3.0.0, and ship every skill under `./skills/`. Both
must validate against `schemas/plugin-manifest.schema.json`.

### Published image

Every skill change is also published as
`oci://ghcr.io/benrben/code-skills.code-discipline:latest`.
Source: README.md, "Update".

## Acceptance Criteria

### A verified install

Given an install from a local checkout, when it finishes, then both the Codex
copy and the Claude Code link exist and answer `--version`.
Source: project-setup-chat.md; README.md install prompt.
