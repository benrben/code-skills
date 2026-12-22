# Release check for code-skills

This page is for maintainers of this repository. It describes the joint
release check, which needs four skills together: code-discipline,
project-brain, architecture-simplifier and agent-response. It does not run
prove-it. A user who installs one skill does not need this check, so it
lives here and not in a skill reference.

The check is `skills/code-discipline/scripts/verify_handoff.py`. The script
stays in the code-discipline folder because the installers download a fixed
list of files. Run every command below from the root of this checkout.

## What the check proves

The check ties a release claim to one Git revision and to the project's
quality policy. It runs these checks on the project, and each one must pass:

- The project-brain check. The project needs a `.brain/` folder, and the check
  must report `BRAIN_WARNINGS=0`.
- The strict delivery check of agent-response. The proposed answer must match
  the facts file exactly.
- The architecture scan from the repository root. The scan must be complete,
  and its import cycles must stay within the contract's limit.
- The whole-project quality loop, with installs disabled. It must print
  `QUALITY_LOOP=PASS`, and at least one test must run.

The check rejects warnings, partial scans, missing tests, stale inputs,
inconsistent claims, and disabled gates that the claim leaves out. It also
rejects input files that are the same file under two names, such as a hard
link. Afterwards it checks that no input file and no source file changed
during the run.

On success it prints a receipt with the digests of all input files. On
failure it prints `{"status": "blocked", "reason": "..."}` and exits 1.

## Prepare the contract

Use these four skills from one trusted checkout. When the skills are installed
separately, pass `--skills-dir` with the parent folder of their
folders. Always use the project interpreter, the same one for every command.
The examples use this checkout's `.venv/bin/python`, which has the pinned
tools. The script starts every other check with the interpreter that runs it.

For a release, keep the input JSON files outside the project. Agree on the
goal, the acceptance cases, and the largest allowed number of import cycles
with the owner before work starts. Then take a snapshot of the final inputs:

```bash
.venv/bin/python skills/code-discipline/scripts/verify_handoff.py --root ../project --snapshot
```

The snapshot prints two values: `revision` (the Git HEAD) and `inputs_sha256`
(a digest of the project's files and its `.quality/` policy). Copy both into the
contract to bind it to these inputs. The contract has exactly these fields:

```json
{"goal":"Keep cancellation correct","cases":["zero sum"],"max_cycles":0,
 "revision":"<HEAD>","inputs_sha256":"<inputs>"}
```

`max_cycles` is the largest number of import cycles the architecture scan may
find. The cases must be a non-empty list of distinct names.

## Write the facts and the answer

Build the facts file from independent observations. Prepare the proposed
answer separately. Both files must agree on every field:

```json
{"goal":"Keep cancellation correct","revision":"<HEAD>","inputs_sha256":"<inputs>",
 "cases":{"zero sum":true},"cycles":0,"verified_count":3,"disabled":[],"ready":true}
```

- `goal`, `revision`, and `inputs_sha256` repeat the contract.
- `cases` names every acceptance case, each with `true`.
- `cycles` is the number of import cycles the scan finds.
- `verified_count` is the number of tests the quality loop runs.
- `disabled` lists the gates saved as OFF.
- `ready` is `true`.

The check measures `cycles`, `verified_count`, and `disabled` itself and
compares them with the claim. Each acceptance case needs its own evidence.
Agreement of two booleans cannot prove business behavior or show who wrote
them.

## Run the check

```bash
.venv/bin/python skills/code-discipline/scripts/verify_handoff.py --root ../project \
  --contract ../contract.json --facts ../facts.json --answer ../answer.json
```

Take a fresh snapshot after any edit, because an edit changes the inputs. A
receipt never grants permission to release, edit, or commit.

## Independent review for Strict work

The general steps are in
[independent review](../skills/code-discipline/references/quality-loop.md#independent-review).
The script adds a review packet and checks the review report.

Choose the risk profile before work starts. For Strict work, add
`"review_author": "author-id"` to the frozen contract that the owner approved.
Keep this field in the contract alone; the facts and the answer keep their
usual fields. A contract without this field keeps the usual check. Keep the
original contract outside the implementation checkout.

Make the packet for the reviewer:

```bash
.venv/bin/python skills/code-discipline/scripts/verify_handoff.py --root ../project \
  --contract ../contract.json --review-packet > ../packet.json
```

The packet is the contract without the author's name, plus `contract_sha256`.
That value is the SHA-256 of the full contract. Give the reviewer the packet
in place of the contract. Have them save their actual observations in a
separate proof file.

The reviewer writes a report in this format and includes every acceptance
case. Replace the placeholders with the packet's `contract_sha256` and the
SHA-256 of the proof file:

```json
{
  "reviewer": "reviewer-id",
  "status": "pass",
  "contract_sha256": "<packet contract_sha256>",
  "evidence_sha256": "<proof digest>",
  "open_findings": [],
  "cases": {
    "zero sum": {
      "state": "fact",
      "status": "pass",
      "observation": "Both operand orders produced zero.",
      "counterexample": "Tried equal amounts with opposing signs."
    }
  }
}
```

Keep an unsupported case as `inference`, `assumption`, or `unknown`. Only
`fact` can pass. Add `--review ../review.json --proof ../review.log` to the
usual check command. A contract with `review_author` needs both files.

These block the claim: missing or blank evidence, open findings, changed
inputs, reused files, and the same name for author and reviewer. Recheck after
changes. Names and hashes do not authenticate people, prove independence, or
judge prose; enforce those in the review process. The command never starts an
agent, authorizes a release, or sends anything externally. The vulnerability
gate of the quality loop still queries the OSV database over the network.

## Tests of the check

`tests/test_cross_skill.py` covers the release check, and
`tests/test_learning.py` covers the review. The
[cross-skill verification notes](../evals/joint-verification.md) list the
stress runs and the regression probes.
