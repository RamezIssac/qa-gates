---
name: qa-checklist
description: The QA pass an agent runs on its own branch before pushing or opening a pull request. It runs the qa-gates hooks on the change, does a simplify pass, kills surviving mutants, builds the proof folder and writes the PR text by the wording rules, plus any steps the project adds, then reports a ticked checklist. Use it when the work is committed locally and about to be pushed, when asked to "run the qa-checklist", "get this ready to push", "prepare the PR" or "close out the job", and as the last step of every feature or fix.
---

# QA checklist

qa-gates owns every check a machine can run: the pre-commit hooks and the pull request report.
This skill owns the rest, the checks that need judgment, in the order the project's checklist gives.
Reference: [docs/checklist.md](https://github.com/RamezIssac/qa-gates/blob/main/docs/checklist.md).

## 0. The project's checklist

Commit the work locally first; the hooks measure the change on the `$BASE...HEAD` range.

```sh
BASE=origin/main                      # the branch the PR will target
git fetch origin && git diff --shortstat "$BASE"...HEAD
qa-gates checklist                    # the steps in order, from [tool.qa-gates.checklist] or .qa-gates.toml
```

Work down that list. It holds the six built-in steps below plus the project's custom steps:

- `- [-] name: skipped by ...`: the project skips it. Keep the line as printed in the final checklist.
- `(command)`: run `qa-gates checklist --run <name>` at that point; it prints the ticked or unticked line. Fix and rerun until a required step passes.
- `(instruction)`: do what it says at that point, then tick it with one line on what was done.
- `(…, advisory)`: a failure is reported in the checklist and does not hold the push.

With no `qa-gates` installed: `pip install "qa-gates[report] @ git+https://github.com/RamezIssac/qa-gates@v1"`.

## 1. gates

```sh
pre-commit run --from-ref "$BASE" --to-ref HEAD
```

- Fix each gate finding in the code. Hooks, rule codes and limits: [Configuration reference](https://github.com/RamezIssac/qa-gates/blob/main/docs/configuration.md#hooks-and-rule-codes); what counts as part of the change: [Which findings count](https://github.com/RamezIssac/qa-gates/blob/main/docs/configuration.md#which-findings-count).
- A finding that stays gets a `qa-exceptions.toml` entry with a reason a reviewer accepts ([Exceptions and the baseline](https://github.com/RamezIssac/qa-gates/blob/main/docs/configuration.md#exceptions-and-the-baseline)). Count these entries.
- Read the advisory output too (`type-hints`, `size`, `hotspots`). A hotspot the change touches is the first candidate for step 3.
- A repository that has not adopted qa-gates: copy the hook list from [Getting started](https://github.com/RamezIssac/qa-gates/blob/main/docs/getting-started.md#1-add-the-hooks) into an untracked file such as `.git/qa-gates.yaml` and add `-c .git/qa-gates.yaml`.

Commit the fixes and run the hooks again until they pass.

## 2. interaction

The step covers what the change adds or alters in how the product deals with a person: web forms, dialogs, wizards, CLI prompts, confirmations, messages an agent sends a person. A change with none of these ticks it `n/a` with one line saying so. On each changed interaction, look for:

| Look for | Action |
|---|---|
| A question, confirmation or prompt whose answer the case already settles (known state, an earlier input, a value the rules fix) | drop it, use the settled answer |
| An input that the values of other inputs make irrelevant | disable it while irrelevant, enable it when it applies |
| The same thing asked twice, in one flow or across steps | ask once, reuse the answer |

Fix each in the change and commit. The tick line names the interactions checked and what was removed or disabled.

Credit: Ankit Jain (Aviator) brought the redundancy idea to the surface in his AI Engineer talk "Fighting Slop", https://youtu.be/Hs6nyeN5-bw.

## 3. simplify

Record `git diff --shortstat "$BASE"...HEAD`. The pass needs no particular harness: a built-in such as `/simplify` in Claude Code may do it. Otherwise read the whole diff as a reviewer and look for:

| Look for | Action |
|---|---|
| Logic an existing helper, model method or library call already does | call the existing one, delete the copy |
| The same block in two places in the change | one function, two callers |
| A one-line function with exactly one caller | inline it at the call site |
| Comments and docstrings over the project's limits (`max-comment-lines`, `max-docstring-sentences`, defaults 2 and 3) | make the code say it, cut to what tells this thing from its neighbours |
| Unused parameters, imports, branches, settings, files | delete them |
| A flag or parameter with one value at every call site | drop it |
| Names that need a comment to be understood | rename |

Run the tests and the hooks, commit, and record the shortstat again. The checklist carries both.

## 4. mutants

Run the PR report locally ([The pull request report](https://github.com/RamezIssac/qa-gates/blob/main/docs/configuration.md#the-pull-request-report)):

```sh
qa-gates report --base "$BASE" --output qa-report.md --mutation-minutes 10
```

Export the environment the tests need first (settings, secrets, database). `--test-command` narrows the tests when the suite is slow. After the push, the PR comment is the same report.

- **Changed lines the tests miss.** Add a test for each, or list the lines with the reason they stay untested.
- **Each surviving mutant.** Read its diff and decide:
  - *Non-equivalent*: some input gives a different result. Write a test that passes on the original and fails on the mutant: apply the mutant by hand, watch the test fail, revert.
  - *Equivalent*: no input can tell the two apart. Mark the line `# pragma: no mutate`, name it in the PR text as `file:line` with one line of reason.
- **Mutants not run** (budget ran out): raise `--mutation-minutes` or narrow `--test-command`, run again.

Repeat until every survivor is killed or named equivalent. Record coverage and killed, survived, equivalent counts before and after; keep `qa-report.md` for step 5, then delete it.

## 5. proof

- With a `shots` table in the project's settings: take the before and after pictures with `qa-gates shots --base <base>` (`--publish` on a public repository), look once at `proofs/shots/sheet.png`, and paste `proofs/shots/proof.md` into the PR text as its Proof section. See [Before and after pictures](../../docs/shots.md).
- Before building or changing a screen: read the [UI rules](https://github.com/RamezIssac/qa-gates/blob/main/docs/ui-rules.md), then look up the matching guide with the [modern-web-guidance](https://github.com/GoogleChrome/modern-web-guidance) skill when it is installed; where the two disagree, the UI rule wins. Check that a suggested feature works in the browsers the project supports. Afterwards compare the pictures with the rules and name the number of each rule left open on the `proof` line.
- With the `proof-of-work` skill installed: invoke it. Add the numbers from steps 3 and 4 and the ticked checklist.
- With a project proof convention: follow it, with the same numbers.
- With neither: save the ticked checklist to a file and write the minimal page:

```sh
qa-gates proof --topic <slug> --checklist checklist.txt --test-command "<the test command>" \
  --report qa-report.md --before "<shortstat before step 3>" --after "<shortstat after step 3>"
```

It writes `proofs/<date>_<topic>/index.md`. Keep the proof folder out of the commit.

## 6. pr-text

Write the title and body as facts:

- What changed, with paths, identifiers, commands, flags and numbers.
- Cut clauses that justify a choice (starting with `so`, `so that`, `rather than`, `instead of`, `which means`, `avoiding`, `allowing`) and sentences that only reassure.
- Caveats and things not done stay in, one line each.
- Equivalent mutants and new `qa-exceptions.toml` entries are listed with their reasons.
- The house wording rules the project enables (em dash QA402, prohibitions QA801, see [House rules](https://github.com/RamezIssac/qa-gates/blob/main/docs/configuration.md#house-rules)) apply to the PR text too.
- A public repository: no private project, client or server names ([Private names](https://github.com/RamezIssac/qa-gates/blob/main/docs/configuration.md#private-names-in-public-repositories)).

From the repository root, where the project settings are read:

```sh
QA_GATES_MODE=files qa-gates docs pr-body.md          # the enabled wording rules
QA_GATES_MODE=files qa-gates name-leak pr-body.md     # public repositories, needs the deny list
```

## Checklist

Paste the `qa-gates checklist` lines into the final report, filled in. Every line is ticked, skipped as printed, or unticked with the reason on the same line.

```text
qa-checklist (pyproject.toml)
- [x] gates: pre-commit clean on origin/main...HEAD; 3 findings fixed; 0 exceptions added
- [x] migrations: passed, exit 0
- [x] interaction: signup form, delete prompt; dropped the repeat email field, company size disabled for personal accounts
- [x] simplify: before +142 -18, after +117 -21
- [x] mutants: coverage 96% (app/client.py:40-41 missed, live API only); 11 killed, 3 survived -> 14 killed, 0 survived
- [x] proof: proofs/2026-01-15_retry/index.md
- [x] pr-text: docs and name-leak hooks clean
```

## Done means

- The hooks pass on `$BASE...HEAD`; each new exception has a reason.
- Every changed interaction asks only what the case leaves open, asks it once, and disables the inputs other inputs make irrelevant.
- Both shortstats are in the report.
- Every surviving mutant is killed or named equivalent, every missed changed line is tested or named.
- The proof folder exists and holds the checklist.
- The PR text passes the docs-language and name-leak hooks.
- Every required custom step is ticked; skipped steps show as skipped.

A step that does not apply (no Python changed, no tests) says so on its line, with the reason.
