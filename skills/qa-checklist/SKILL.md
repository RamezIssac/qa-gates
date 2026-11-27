---
name: qa-checklist
description: The QA pass an agent runs on its own branch before pushing or opening a pull request. It runs the qa-gates hooks on the change, does a simplify pass, kills surviving mutants, builds the proof-of-work folder and writes the PR text by the wording rules, then reports a ticked checklist. Use it when the work is committed locally and about to be pushed, when asked to "run the qa-checklist", "get this ready to push", "prepare the PR" or "close out the job", and as the last step of every feature or fix.
---

# QA checklist

qa-gates owns every check a machine can run: the pre-commit hooks and the pull request report.
This skill owns the rest, the checks that need judgment, in a fixed order before each push.

Set two values first and reuse them in every step:

```sh
BASE=origin/main            # the branch the PR will target
git fetch origin && git diff --shortstat "$BASE"...HEAD
```

Commit the work locally before step 1. The hooks measure the change on the `$BASE...HEAD` range.

## 1. Gates on the diff

```sh
pre-commit run --from-ref "$BASE" --to-ref HEAD
```

- Fix each gate finding in the code. The hook ids, rules and thresholds: [The checks](https://github.com/RamezIssac/qa-gates#the-checks); what counts as part of the change: [Which findings count](https://github.com/RamezIssac/qa-gates#which-findings-count).
- A finding that stays gets an entry in `qa-exceptions.toml` with a reason a reviewer accepts, see [Exceptions and the baseline](https://github.com/RamezIssac/qa-gates#exceptions-and-the-baseline). Count these entries for the checklist.
- Read the advisory output too (`type-hints`, `size`, `hotspots`). A hotspot the change touches is the first candidate for step 2.
- A repository that has not adopted qa-gates yet: copy the hook list from [Adopt it](https://github.com/RamezIssac/qa-gates#adopt-it) into an untracked file such as `.git/qa-gates.yaml` and add `-c .git/qa-gates.yaml` to the command.

Commit the fixes and run the hooks again until they pass.

## 2. Simplify pass

Record `git diff --shortstat "$BASE"...HEAD` now. Read the whole diff (`git diff "$BASE"...HEAD`) as a reviewer and look for:

| Look for | Action |
|---|---|
| Logic that an existing helper, model method or library call already does | call the existing one, delete the copy |
| The same block in two places in the change | one function, two callers |
| A one-line function with exactly one caller | inline it at the call site |
| A comment over 2 lines | make the code say it (a name, a smaller function), keep 2 lines at most |
| Docstrings, help text, test names and descriptions over 3 sentences | cut to what the reader needs to tell this thing from its neighbours |
| Unused parameters, imports, branches, settings, files | delete them |
| A flag or parameter with one value at every call site | drop it |
| Names that need a comment to be understood | rename |

Run the tests and the hooks, commit, and record the shortstat again. The checklist carries both shortstat lines.

## 3. Coverage and surviving mutants

Before the first push, run the PR report locally (it needs the `report` extra, see [The pull request report](https://github.com/RamezIssac/qa-gates#the-pull-request-report)):

```sh
qa-gates report --base "$BASE" --output qa-report.md --mutation-minutes 10
```

The report runs the tests: export the environment they need first (settings, secrets, database). `--test-command` narrows them to the ones the change touches when the full suite is slow. After the push, the PR comment is the same report.

- **Changed lines the tests miss.** Add a test for each, or list the lines with the reason they stay untested (for example, a branch that needs a live external service).
- **Each surviving mutant.** Read its diff and decide:
  - *Non-equivalent*: some input gives a different result. Write a test that passes on the original and fails on the mutant: apply the mutant by hand, watch the test fail, revert.
  - *Equivalent*: no input can tell the two apart (for example, `<` against `<=` at a bound no input reaches). Mark the line `# pragma: no mutate`, name it in the PR text as `file:line` with one line of reason.
- **Untested mutants** (the time budget ran out): raise `--mutation-minutes` or narrow `--test-command`, and run again.

Run the report again until every survivor is killed or named equivalent. Record killed, survived and equivalent counts before and after, then delete `.mutmut-cache` and `qa-report.md`.

## 4. Proof of work

Invoke the `proof-of-work` skill, or follow the project's own proof convention when that skill is not installed. Keep the proof folder out of the commit (gitignored or outside the repository).

- One section per feature or fix: the file it lives in, what was wrong before, the before and after numbers.
- Add the numbers from steps 2 and 3: shortstat before and after, coverage, mutants killed.
- Put the ticked checklist below in the report.

## 5. PR text

Write the title and body as facts:

- What changed, with paths, identifiers, commands, flags and numbers. Precision stays in.
- Cut clauses that justify a choice, the ones that start with `so`, `so that`, `rather than`, `instead of`, `which means`, `avoiding`, `allowing`. Cut sentences that only reassure.
- Caveats and things not done stay in, one line each.
- Use a colon, comma, parentheses or two sentences where an em dash would go.
- An instruction reads "Note: do X, and not Y, because Z." in place of a bare prohibition.
- In a public repository: no private project, client or server names, see [Private names in public repositories](https://github.com/RamezIssac/qa-gates#private-names-in-public-repositories).
- Equivalent mutants and qa-exceptions entries from steps 1 and 3 are listed with their reasons.

Check the text with the same hooks before posting it:

```sh
QA_GATES_MODE=files qa-gates docs pr-body.md          # prohibitions and em dashes
QA_GATES_MODE=files qa-gates name-leak pr-body.md     # public repositories, needs the deny list
```

## Checklist

Paste this into the final report, filled in. Every line is ticked, or unticked with the reason on the same line.

```text
qa-checklist (base: origin/main)
- [x] gates: pre-commit clean on origin/main...HEAD; 3 findings fixed; 0 exceptions added
- [x] simplify: before +142 -18, after +117 -21
- [x] coverage: changed lines 96% (2 missed: app/client.py:40-41, live API only)
- [x] mutants: 11 killed, 3 survived -> 14 killed, 0 survived; equivalent: none
- [x] proof: proofs/session_2026-01-15_retry/index.html
- [x] PR text: facts and numbers; docs and name-leak hooks clean
```

## Done means

- The hooks pass on `$BASE...HEAD` with no new exception lacking a reason.
- The shortstat after the simplify pass is in the report.
- Every surviving mutant is killed or named equivalent with a reason, and every missed changed line is tested or named.
- The proof folder exists and holds the checklist.
- The PR text passes the docs-language and name-leak hooks.

When a step does not apply (no Python changed, no tests in the repository), its line says so and why.
