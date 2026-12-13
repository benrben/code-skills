# Stale installer rules

Status: Active
Applies to: skills/code-discipline/scripts/install.py

**Trigger:** When you change the thresholds schema or the skill's file layout.

**What Broke:** Old copies of `install.py` checked downloads against their own schema and rejected every update with "downloaded quality-thresholds.json is invalid" (commit 864a4ac).

**Rule:** Never let a running installer judge a newer download. Keep the handoff of [0006](../decisions/0006-installer-handoff.md) working, and test an update from an old installer.
