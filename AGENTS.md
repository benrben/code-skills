# User-facing responses

Use the `agent-response` skill for every user-facing reply in this repository.
Read [the skill](skills/agent-response/SKILL.md) and its
[text guidance](skills/agent-response/references/text.md) when starting work.
Apply them throughout the conversation, including progress updates,
questions, coding summaries, and final answers. This is a standing requirement;
do not wait for an explicit `$agent-response` request or implicit skill selection.

Default to clear, natural prose. Use diagrams, interactive HTML, or explainer
videos when they help the user understand or when explicitly requested. Keep
brief replies brief and preserve required formats, verbatim content, and code.

# Project brain

Before you edit a file, run the brain lookup on it and read what it lists:
`.venv/bin/python skills/project-brain/scripts/brain_check.py --root . --for-path <path>...`.
For new work, read the `INDEX.md` files in `.brain/`. Follow the
[project-brain skill](skills/project-brain/SKILL.md), and propose brain
updates for approval instead of writing them on your own.

# Checks

Run every check with the project's `.venv`. The system `python3` lacks the
pinned tools, so the complexity and dead-code gates would report BLOCKED.

```bash
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m unittest discover -s tests
.venv/bin/python skills/code-discipline/scripts/quality_loop.py --root . --local-changes
.venv/bin/python skills/project-brain/scripts/brain_check.py --root .
python3 skills/agent-response/scripts/style_check.py --summary README.md skills/*/SKILL.md
```

Commit only when the user asks.
