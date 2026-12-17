# Principles, reuse, and sources

This reference defines the six architecture principles, the reuse decision
quadrant, and the sources behind `architecture-simplifier`.

## Six pillars

### 1. Cut accidental complexity and unbraid concerns
- **Sources:** Fred Brooks, *No Silver Bullet* (1986); Rich Hickey, *Simple
  Made Easy* (2011).
- **Rule:** Separate essential problem difficulty from accidental boilerplate.
  Do not tangle business rules with database, HTTP, or framework lifecycles.
- **Cut:** Speculative layers and framework types inside core logic.

### 2. Hide design decisions in deep modules
- **Sources:** David Parnas (1972); John Ousterhout, *A Philosophy of
  Software Design* (2018).
- **Rule:** Group code around secrets that may change, not around execution
  steps. Prefer deep modules (small interface, real work inside) over shallow
  pass-through wrappers.
- **Cut:** Pass-through service layers, single-implementation interfaces that
  do not isolate I/O, and tiny fragmented helpers.

### 3. Discipline reuse
- **Sources:** Hunt and Thomas, *The Pragmatic Programmer* (DRY); Robert C.
  Martin, *Clean Architecture* (REP, CCP, CRP); Sandi Metz, *The Wrong
  Abstraction* (2016); Kent C. Dodds (AHA); Martin Fowler (Rule of Three);
  Gamma et al. (Composition over Inheritance).
- **Rule:** DRY applies to business knowledge, not similar-looking code.
  Small duplication is cheaper than coupling unrelated callers into a wrong
  abstraction. Compose small units instead of building deep class trees.
- **Component reuse rules:**
  - **REP:** Group code that ships and versions together.
  - **CCP:** Group code that changes for the same reason.
  - **CRP:** Do not force callers to depend on code they never use.

### 4. Keep dependencies clean and one-way
- **Sources:** Robert C. Martin (SOLID, ADP, SDP, SAP); Karl Lieberherr,
  *Law of Demeter* (1987); Meilir Page-Jones, *Connascence* (1992).
- **Rule:** Allow zero import cycles (ADP). Depend toward more stable policy
  (SDP). Talk to direct neighbors instead of deep object chains.
- **Cut:** Circular imports, policy modules that import storage or UI, and
  long call chains (`a.b.c.d()`).

### 5. Group by feature and keep the core pure
- **Sources:** Jimmy Bogard, *Vertical Slice Architecture*; Gary Bernhardt,
  *Boundaries* (Functional Core, Imperative Shell); Alexis King, *Parse,
  Don't Validate* (2019).
- **Rule:** Organize folders by feature or domain, not by technical layer
  (`controllers/`, `services/`, `utils/`). Keep core rules pure; push I/O to
  a thin shell. Parse external input once at the edge.
- **Cut:** Horizontal layer sprawl and grab-bag `utils/` folders.

### 6. Use change history and delete safely
- **Sources:** Adam Tornhill, *Your Code as a Crime Scene* (2015); John Gall
  (Gall's Law); Melvin Conway (Conway's Law); G. K. Chesterton (Chesterton's
  Fence).
- **Rule:** Files in distant folders that change together in git history
  share a leaked secret. Grow complex systems from simple working ones. Always
  learn why a boundary exists before removing it. In a project with
  `.brain/`, the project-brain lookup finds the reason: a pointer target or
  a record whose `Applies to:` covers the file.

## Reuse decision quadrant

| Situation | Principle | Action |
| --- | --- | --- |
| Same business rule appears in two places | Knowledge DRY | Extract one shared source of truth now. |
| Similar code serves two different domains | AHA / Sandi Metz | Keep separate; do not couple them. |
| Same technical helper appears three times | Rule of Three + CRP | Extract a focused, zero-baggage module. |
| Shared helper grows flags per caller | Wrong Abstraction | Inline into callers, then keep only the core. |
| Helper lives in `utils/` with one caller | CRP | Move it into the owning domain folder. |

## Design judgment

The principles above come from established software literature. Combining
them into one simplification workflow and heuristic score is a practical
design judgment. Every script finding needs code inspection before editing.
