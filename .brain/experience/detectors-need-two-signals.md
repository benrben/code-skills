# Architecture detectors need two signals

Status: Active
Applies to: skills/architecture-simplifier/scripts/

**Trigger:** When you add or change a detector in the architecture analyzer.

**What Broke:** One signal alone flagged healthy code (commits 1a1ded5, cd672f3). Examples: `tasks: bool = True` counted twice, config modules in the Zone of Pain, composition roots as God-Hubs, and `TYPE_CHECKING` imports as cycles.

**Rule:** Flag only when two signals agree, exempt entry layers and config, and audit a real repository before you ship the change.
