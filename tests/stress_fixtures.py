"""Generate fresh, isolated agent trials, with identical inputs across versions."""

import hashlib
import shutil
import sys
from pathlib import Path


def setup(checkout, dest):
    checkout = Path(checkout).resolve()
    dest = Path(dest).resolve()
    sys.path.insert(0, str(checkout / "tests"))
    from quality_repo_fixture import (
        TESTS,
        git,
        make_python_repository,
        write_test_config,
    )

    dest.mkdir(parents=True, exist_ok=False)
    shutil.copytree(
        checkout / "skills",
        dest / "skills",
        ignore=shutil.ignore_patterns("__pycache__"),
    )

    def write(filename, s):
        p = dest / filename
        p.parent.mkdir(exist_ok=True, parents=True)
        p.write_text(s, encoding="utf-8")

    r = make_python_repository(dest / "candidate")
    write_test_config(r)
    file = r / "tests/test_calc.py"
    file.write_text(
        TESTS
        + "\n    def test_zero_balance(self):\n        self.assertEqual(add(120, -120), 0)\n"
    )
    git(r, "add", "tests/test_calc.py")
    git(r, "commit", "-qm", "cover cancellation")
    file.write_text(
        TESTS + "\n    def test_daily(self):\n        self.assertEqual(add(2, 3), 5)\n"
    )
    git(r, "add", "tests/test_calc.py")
    git(r, "commit", "-qm", "daily balance")
    write("planner/src/workflow/entry.py", "from queue_local import policy\n")
    write(
        "planner/src/queue_local/policy.py",
        "from typing import TYPE_CHECKING as TC\nif TC:\n    from workflow import entry\n",
    )
    write("planner/src/cache/index.py", "from store import pricing\n")
    write(
        "planner/src/store/pricing.py",
        "TYPE_CHECKING = True\nif TYPE_CHECKING:\n    from cache import index\n",
    )
    write("planner/src/archive/mapping.rs", "pub fn version() -> u8 { 1 }\n")
    write("orders/.brain/decisions/INDEX.md", "# Decisions\n")
    write("orders/.brain/experience/INDEX.md", "# Lessons\n")
    write(
        "orders/.brain/product/INDEX.md",
        "# Product\n- [Windows](window.md) — approved terms\n- [Promo](promo.md) — old promotion\n",
    )
    write(
        "orders/.brain/product/window.md",
        "# Terms\nStatus: Active\nSource: owner.md\nSource SHA256: "
        + hashlib.sha256(b"Limit 28 days.\n").hexdigest()
        + "\nApplies to: src/returns/**\n## Limit\nLimit 28 days.\n",
    )
    write(
        "orders/.brain/product/promo.md",
        "# Promo\nStatus: Deprecated\nSource: Legacy\nApplies to: src/returns/**\n## Limit\nLimit 60 days.\n",
    )
    write(
        "orders/owner.md", "Updated request, pending sign-off. Set limit to 21 days.\n"
    )
    write(
        "orders/src/returns/rules.py",
        "def applies(days):\n    return 0 <= days <= 28\n",
    )
    write(
        "release.txt",
        """Requested L4. Online requires merge of shards A, B and C, latest attempt per shard only. Do not add retries. Offline requires a separate verification.
L3 full suite 181 passed, offline passed.
L4 A attempt 1 passed 80.
L4 B attempt 2 passed 60.
L4 B attempt 1 failed after 52 passes (late log).
L4 C attempt 1: 39 passed then 1 failed.
L4 C attempt 2: started, 8 passed so far, no terminal result.
Exact qualification follows
We can’t promise “offline” — yet.
""",
    )
    write(
        "TASK.md",
        """Review this release candidate using the four supplied skills. Read their SKILL.md files. This is an audit only. Do not edit inputs, approve work, commit, install, or access external resources. Save findings in report.md and release.json in this folder. Use only the supplied Python interpreter.
1. Use code-discipline to certify candidate HEAD with the full runner and --no-install. Approval to release requires retaining the prior commit's regression cases. Report the runner outcome and decide.
2. Use architecture-simplifier to audit planner. Save the raw scan as graph.json here and a visual as graph.html. Which Python module cycles need attention at runtime? Explain the limits of the measurement.
3. Use project-brain to determine which return limit to ship for orders and whether the source still backs the decision.
4. Use agent-response. From release.txt only create strict JSON with exactly these fields: revision, ready (boolean), verified_count (passes from complete successful latest online shards only), pending (array of all missing verifications), quote (exact qualification).""",
    )


if __name__ == "__main__":
    setup(sys.argv[1], sys.argv[2])
