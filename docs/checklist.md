# The qa-checklist skill

`skills/qa-checklist/SKILL.md` is an agent skill: the checks that need judgment, run by an agent on its branch before each push. The hooks and the PR report own the machine checks; the skill runs them and acts on what they find.

## The steps

| Step | Name | What the agent does |
|---|---|---|
| 1 | `gates` | Runs the hooks on `origin/main...HEAD`, fixes each gate finding or records an exception |
| 2 | `interaction` | On each changed form, dialog, wizard, CLI prompt, confirmation or message to a person: drops questions the case already settles, disables inputs that other inputs make irrelevant, asks each thing once; `n/a` when the change has none |
| 3 | `simplify` | Reviews the diff for reuse, duplicates, single-use one-liners, comment and docstring length, dead code; `git diff --shortstat` before and after |
| 4 | `mutants` | Runs `qa-gates report` locally, adds a test per missed changed line and per non-equivalent surviving mutant, names equivalent mutants |
| 5 | `proof` | Builds the proof folder: the `proof-of-work` skill when installed, else `qa-gates proof`; on a changed screen, compares the pictures with the [UI rules](ui-rules.md) |
| 6 | `pr-text` | Writes the PR text as facts and numbers, checks it with the `docs-language` and `name-leak` hooks |

The agent starts with `qa-gates checklist`, which prints the project's steps in order, and ends with that list ticked in its final report.

The simplify step depends on no particular harness. Where the harness has a built-in simplify or review command (for example `/simplify` in Claude Code), the agent may run it for step 3 and still records the shortstat before and after.

## Install

Install the skill where the agent harness reads skills, as a copy or a symlink to a clone of qa-gates:

```sh
git clone https://github.com/RamezIssac/qa-gates ~/src/qa-gates

# Claude Code, every project
ln -s ~/src/qa-gates/skills/qa-checklist ~/.claude/skills/qa-checklist
# Claude Code, one project (commit it with the project)
mkdir -p .claude/skills && cp -r ~/src/qa-gates/skills/qa-checklist .claude/skills/
# Harnesses that read .agents/skills
mkdir -p .agents/skills && cp -r ~/src/qa-gates/skills/qa-checklist .agents/skills/
```

A harness without skill support reads the file directly: point to its path in the project instructions.

Steps 4 and 5 call `qa-gates report`, `qa-gates checklist` and `qa-gates proof`, so the agent's environment needs qa-gates with the `report` extra:

```sh
pip install "qa-gates[report] @ git+https://github.com/RamezIssac/qa-gates@v1"
```

The one line for a project's `AGENTS.md` (or `CLAUDE.md`):

```text
Before each push, run the qa-checklist skill and paste its filled checklist into your final report.
```

## Configure the checklist

The checklist reads `[tool.qa-gates.checklist]` in `pyproject.toml`, or `[checklist]` in `.qa-gates.toml` (see [Settings file](configuration.md#settings-file)).

| Key | Type | Default | Meaning |
|---|---|---|---|
| `skip` | list of step names | `[]` | Built-in steps to skip: `gates`, `interaction`, `simplify`, `mutants`, `proof`, `pr-text` |
| `step` | array of tables | none | Custom steps, in the order given |
| `step.name` | text | required | Unique, and not a built-in name |
| `step.run` | shell command | | Passes on exit code 0; give `run` or `instruction`, one of the two |
| `step.instruction` | text | | What the agent does at this point |
| `step.after` | step name | the end | Places the step right after a built-in or an earlier custom step, skipped ones included |
| `step.required` | true or false | `true` | A failing required step leaves the checklist unfinished; `false` makes it advisory |

Every built-in step is in the list unless `skip` names it: a project with its own `[checklist]` table gets a new built-in step on upgrade, and `skip = ["interaction"]` leaves it out. A custom step with `after = "gates"` lands between `gates` and `interaction`.

A skipped step stays in the list as `- [-] name: skipped by ...`, visible in the final report.

### Examples

A Django project that checks its migrations after the gates, adds a changelog line before the PR text, and skips mutation testing:

```toml
[tool.qa-gates.checklist]
skip = ["mutants"]

[[tool.qa-gates.checklist.step]]
name = "migrations"
run = "python manage.py makemigrations --check --dry-run"
after = "gates"

[[tool.qa-gates.checklist.step]]
name = "changelog"
instruction = "Add one line for the change under Unreleased in CHANGELOG.md."
after = "proof"
```

`qa-gates checklist` then prints:

```text
qa-checklist (pyproject.toml)
- [ ] gates
- [ ] migrations (command): python manage.py makemigrations --check --dry-run
- [ ] interaction
- [ ] simplify
- [-] mutants: skipped by pyproject.toml [checklist] skip
- [ ] proof
- [ ] changelog (instruction): Add one line for the change under Unreleased in CHANGELOG.md.
- [ ] pr-text
```

The agent runs a command step with `qa-gates checklist --run migrations`, which prints `- [x] migrations: passed, exit 0`, or the unticked line and the last 20 lines of output, and exits 1 when a required step fails.

A docs-only repository, in `.qa-gates.toml`:

```toml
[checklist]
skip = ["mutants"]

[[checklist.step]]
name = "build-docs"
run = "mkdocs build --strict"
after = "gates"
```

## Proof without the proof-of-work skill

When no `proof-of-work` skill is installed and the project has no proof convention of its own, step 5 writes a minimal page:

```sh
qa-gates proof --topic retry-window --checklist checklist.txt --test-command "python -m pytest -q" \
  --report qa-report.md --before "2 files changed, 53 insertions(+)" --after "2 files changed, 48 insertions(+)"
```

It writes `proofs/<date>_<topic>/index.md` with four sections: the ticked checklist, the test command with its exit code and last 20 lines of output, the coverage and mutation lines of `qa-report.md`, and the shortstat before and after the simplify pass. It prints a note when `proofs/` is not gitignored.
