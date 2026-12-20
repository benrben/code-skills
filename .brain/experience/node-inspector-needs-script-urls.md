# The Node recorder needs script urls and a busy worker

Status: Active
Applies to: skills/prove-it/scripts/proof_debug/runtime/record.mjs

**Trigger:** When you change how the JavaScript recorder pauses or stays alive.

**What Broke:** On newer Node a paused frame's `callFrame.url` is empty, so no
step matched a project file. And the worker exited at once: inspector messages
do not keep a thread alive, so its top-level await never settled.

**Rule:** Map each `scriptId` to its url from `Debugger.scriptParsed`. Keep the
worker alive with a `setInterval` until the main thread says it is done.
