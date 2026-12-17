# Glossary

Status: Active
Source: README.md and the skill files

## Gate

One check that judges a change, such as Tests or Duplication. code-discipline
has twelve.

## Flat folder

A folder that a project keeps out of the Folder size gate on purpose, named in
`folder_size.flat`.

## Fast run

`--local-changes --fast`. It defers only the vulnerability lookup, and it
never certifies.

## Ship report

The full run with no check flags. Only it can print `QUALITY_LOOP=PASS`.

## Local-changes scope

The lines and functions the uncommitted change added or touched.

## BLOCKED

A gate that could not measure. It names the missing prerequisite and is never
a pass.

## OFF

A gate the project disabled. It is never shown as PASS or N/A.

## CRAP

Change Risk Anti-Patterns. It grows with complexity and falls with coverage.

## Fan-out

Splitting repair work across up to four sub-agents, one file each.

## Brain

The `.brain/` folder: `product/`, `decisions/`, and `experience/`.

## Pointer

One comment line, `@brain: <path>`, that links code to a brain file.

## Scar

One `experience/` entry: a past failure and the rule that prevents it.

## Blast radius filter

The test for an ADR: a cross-cutting decision, or one whose reversal would
cause a regression.
