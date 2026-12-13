# Tests need the pinned dev tools

Status: Active
Applies to: requirements-dev.txt, skills/code-discipline/scripts/quality

**Trigger:** When tests or gates fail with `No module named 'lizard_ext.lizardcognitive'` or `No module named 'lizard'`.

**What Broke:** `.venv` had an old lizard, and the `scripts/quality` launcher picks the system `python3`. Fixing the gate code would not help.

**Rule:** Run `.venv/bin/python -m pip install -r requirements-dev.txt`. Run tests and gates with `.venv/bin/python`, such as `.venv/bin/python skills/code-discipline/scripts/quality_loop.py --root . --local-changes`.
