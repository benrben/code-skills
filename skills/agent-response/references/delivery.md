# Delivery checks

Use these checks for a saved reply, a word cap, required labels, strict
JSON or exact text.

Check the requested format, the real behavior and the reader's decision
as three separate questions. To repair a reply, change only the part that
failed. Then rerun the failed check and each check that passed before, on
the saved output, because a repair can break a check that passed. Report
a block for any required condition you cannot meet.

## Saved replies, word caps and labels

For a saved reply, resolve the exact target first. A sibling goes in the
parent directory. Reopen that path after writing. For a word cap or required
labels, run the relevant options.
`<skill-directory>` is the folder that holds `SKILL.md`.

```bash
python3 <skill-directory>/scripts/verify_delivery.py <answer> --max-words <limit> --require '<exact label>'
```

Repeat `--require` for each required literal from the source. Omit unused
options. Check the final text against each relevant branch in
[behavior answers](behavior.md). Restore missing conditions before delivery.
Remove speculation and process notes.

## Strict JSON and exact text

When an output contract is explicit, first compare required literal spans
against the source. Parse structured outputs with the target parser and
validate the requested schema, required keys, types and bounds. For strict JSON,
reject duplicate keys and non-finite values. If a number exceeds the
parser’s range, report the limit and preserve the source value. Check factual meaning before
style. State any unverified requirement without breaking the requested format.

Use [delivery checks](../scripts/verify_delivery.py) for strict JSON or exact
text. Run `python3 <skill-directory>/scripts/verify_delivery.py answer.json --json`.
Use `--facts expected.json` for fields derived independently from the source.

Select at least one fact for partial comparisons. Never derive a reference
by copying the answer, because then the check compares the answer with
itself. The checker rejects shared file identities. It cannot establish
the origin of a separate copy.

Add `--exact` to reject keys that the facts file does not list. Compare
quotes inside JSON as decoded fields, because JSON escapes can change the
raw bytes of a quote. For raw text, use `--literal quote.txt` to compare
exact bytes.

These checks cover supplied evidence only. Use a schema validator separately
when the user supplies a schema.
