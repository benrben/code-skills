# Answer behavior questions

First, find the branch that decides each outcome. Read the implementation,
the shipped example and the relevant tests before drafting. Answer each
question with its condition and result in the same sentence. For a yes/no
question, test the opening word against the proposition.

Use the matching checks. Fill the blanks with verified facts in the user's
language. Preserve every branch that changes what the reader should do.

- **Different installations.** “The default is __, so __. The example file
  sets __, so __. Compare __ on each device.” Look up both values directly.
  Never assume a user copied the example.
- **Privacy.** State what stays local by default, what opt-in sends data,
  which records persist by default, how much and what gets deleted.
- **Identity.** State whether a retry refers to the original or latest state.
  Specify exactly which new items qualify for a rule. Name the exemption
  for an existing item, the override and the audit trail. In a batch,
  distinguish one failed item from the rest.
- **Picker.** Cover order, exclusions, manual override and no match. Explain
  the saved view's data source and the pending view's fallback separately.
  End with what a preview cannot guarantee.
- **Modes.** Trace which stage owns each operation, what it replaces and
  how many calls remain. Say explicitly which stages replace others
  and which run in sequence. Reread the answer in the target language.
  Check direction, negation and grammar around embedded product labels.
- **Performance.** Match each figure to its workload, units and baseline.
  State how many runs support the figures. Compare the gap to reported
  noise. Keep incomplete runs visible. Give a repeatable check.

For additive comparisons, **run this before drafting**. Use one row per
workload, including fixed rows. Enter counts and both per-unit measurements
in the same units. `<skill-directory>` is the folder that holds `SKILL.md`.

```bash
python3 <skill-directory>/scripts/compare_totals.py --row COUNT A B --row COUNT A B --replace 1 2
```

Repeat `--row` as needed. Omit `--replace` unless moving units between
two rows. Rows start at 1. Check every input against the source.
The first strict reversal excludes ties. Compare the printed totals, gap
and adjacent cases with the final text.

For other calculations, run an independent expression when possible.
Preserve units, round only at the end and verify the direction of change.
