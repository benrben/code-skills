# Plan review before coding

Use this checklist before writing code for a new feature, service, or
refactor. The goal is to remove accidental complexity while it is still cheap.

## Five questions to ask every proposal

When the project has `.brain/`, read its `INDEX.md` files first. For a plan
that changes existing files, also run the project-brain lookup on them. A
product contract, an ADR or an experience note can justify a boundary that
looks speculative. Never propose a design that an ADR lists under Rejected
Alternatives, because the team already weighed it and said no. Without the
project-brain skill, do the lookup by hand as the main skill file describes.

1. **What real change axis earns each boundary?**
   Keep an interface only when two implementations exist, or when it isolates
   external I/O. Cut single-implementation wrappers created "just in case."
2. **Where does the pure core live?**
   Separate pure domain rules from HTTP, CLI, and database code. If business
   rules need a running database to test, simplify the boundary first.
3. **Can one modular monolith replace extra services?**
   Do not add a service, queue, or package unless scaling, deployment, or
   security isolation truly needs it.
4. **Does the folder tree follow features?**
   Place files that change together in one feature folder. Reject new
   `utils/`, `common/`, `helpers/`, or `managers/` folders.
5. **Is every shared abstraction earned?**
   Apply the reuse quadrant. Share true business rules now; wait for three
   uses on technical helpers; never add boolean mode flags to merge two
   different flows.

## Output for a plan review

Keep the review short and visual:

1. Show the proposed modules and the simplified module graph side by side.
2. List each cut with the principle it applies and the layers it removes.
3. Ask the user to approve the simplified plan, then build with
   `code-discipline`. If it is not installed, write the tests first and
   run the project's own checks as you build.
4. Propose an ADR for each approved cut that passes the brain's blast
   radius filter. Write it only after the user approves.
