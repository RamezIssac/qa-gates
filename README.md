# qa-gates

Shared QA gates for Python repositories: pre-commit hooks plus a reusable GitHub workflow that also posts one PR comment on coverage, mutation testing and the public API.
`.pre-commit-hooks.yaml` owns the rule list, `pyproject.toml` pins the tool versions, `qa_gates/` holds the custom checks and the thresholds.
A repository adopts it with one pre-commit entry and a short workflow.
The `qa-checklist` skill in `skills/` covers the checks that need judgment; agents run it before each push.

## Adopt it

`.pre-commit-config.yaml`:

```yaml
repos:
  - repo: https://github.com/RamezIssac/qa-gates
    rev: v1
    hooks: [{id: docstrings}, {id: docstring-length}, {id: type-hints}, {id: complexity}, {id: complexity-baseline},
            {id: positional-args}, {id: size}, {id: hotspots}, {id: comment-blocks}, {id: em-dash},
            {id: docs-language}, {id: private-names}, {id: single-use}]
```

A public repository adds `{id: name-leak}`, see [Private names in public repositories](#private-names-in-public-repositories).

`.github/workflows/qa.yml`:

```yaml
on: [pull_request]
jobs:
  qa:
    uses: RamezIssac/qa-gates/.github/workflows/qa.yml@v1
    secrets: inherit
    permissions: {contents: read, pull-requests: write}
    with:
      install: python -m venv .venv && .venv/bin/pip install -e . -r tests/requirements.txt
```

`pull-requests: write` lets the report job post its comment; `install` puts the project and its test requirements into `.venv`, where the report runs the tests.

Then write the complexity baseline once and commit it:

```sh
pre-commit run complexity-baseline --hook-stage manual
git add qa-baseline.json
```

While qa-gates is private, a calling repository needs two things:

1. In qa-gates, Settings > Actions > General > Access: "Accessible from repositories owned by the user". This lets callers use the workflow.
2. A secret `QA_GATES_TOKEN` in the calling repository (fine-grained token, read access to qa-gates contents). pre-commit clones the hook repository with it; the caller's own `GITHUB_TOKEN` cannot read another private repository.

## The checks

Gates fail the commit or the pull request. Advisory hooks print their findings and pass.

| Hook id | What it checks | Kind | Tool |
|---|---|---|---|
| `docstrings` | Docstring on public classes, methods, functions and nested classes (D101, D102, D103, D106); tests and migrations excluded | gate | ruff |
| `docstring-length` | Docstring prose of 1 to 3 sentences, counted before `Args:`/`Returns:`/`:param` sections (QA403) | gate | qa_gates |
| `type-hints` | Missing annotations (ANN) | advisory | ruff |
| `complexity` | Cognitive complexity at most 15 on new and changed functions; a function in `qa-baseline.json` may not rise above its recorded score (QA601) | gate | complexipy |
| `complexity-baseline` | Writes `qa-baseline.json`: every function over 15 with its score (manual stage) | tool | complexipy |
| `positional-args` | At most 5 positional arguments (PLR0917); keyword-only arguments are free | gate | ruff |
| `size` | Returns over 6, branches over 12, statements over 50 per function (PLR0911, PLR0912, PLR0915) | advisory | ruff |
| `hotspots` | Functions in the changed files ranked by cognitive complexity times commits in the last 2 years | advisory | complexipy, git |
| `comment-blocks` | Comment blocks of at most 2 lines (QA401) | gate | qa_gates |
| `em-dash` | No em dash in Python or HTML outside `docs/` (QA402) | gate | qa_gates |
| `docs-language` | On Markdown and reST pages and `docs/`: prohibitions such as `never`, `don't`, `do not`, `must not` and their Arabic forms (QA801), em dashes (QA402), an EN/AR twin page that is missing or holds a different number of headings (QA802) | gate | qa_gates |
| `name-leak` | No private project, client or server name from a deny list kept outside the repository (QA701) | gate, opt-in | qa_gates |
| `private-names` | A private function called from a registered entry point (QA101) or used by another module (QA102) | gate | qa_gates |
| `single-use` | A private one-line function called exactly once (QA201) | gate | qa_gates |
| `test-patches` | Patch targets in tests (`mock.patch`, `mocker.patch`, pytest `monkeypatch`) outside the boundary allowlist (QA501); targets it cannot resolve are listed (QA502) | gate, opt-in | qa_gates |
| `duplicates` | New duplicate code | gate, opt-in | jscpd |
| `dead-code` | New unused code | advisory, opt-in | vulture |
| `deptry` | Imports missing from the declared dependencies, declared dependencies no module imports | advisory, opt-in | deptry |

Opt-in hooks are left out of the adoption snippet; add their ids to use them.

- `docs-language` skips fenced code blocks, reST literal blocks and inline code. Its fix hint for a prohibition: state what the product does, or write "Note: do X, and not Y, because Z.". An Arabic page lives under an `ar/` directory at any ancestor of its English twin (`docs/guide/costing.md` and `docs/ar/guide/costing.md`); a page without an `ar/` directory beside its ancestors has no twin. `<!-- noqa: QA801 -->` (`.. noqa: QA801` in reST) on the line accepts quoted data.

- `test-patches` allows `urllib.request`, `requests`, `httpx`, `subprocess`, `smtplib`, `socket`, `os.environ`, `django.conf.settings`, `time`, `datetime` and `django.utils.timezone`. Add more with `args: [--allow=mypkg.clients]`.
- `deptry` runs with the interpreter of the project's own environment, `.venv/bin/python` by default (`args: [--python=path]`). In the workflow, the `install` input creates it, for example `install: python -m venv .venv && .venv/bin/pip install -e .`.
- `private-names`, `single-use` and `dead-code` read the whole repository; `args: [--src=mypkg]` limits them to source roots.

## Which findings count

By default (`lines` mode) a gate fails only on what the change adds or edits. Legacy findings outside the change pass.

- The change is measured against a base commit: the merge base of `--from-ref` and `--to-ref` when pre-commit runs on a ref range (the workflow does), otherwise `HEAD` (at commit time).
- Line rules (comment blocks, em dash, sentence cap, test patches, docs language, name leak) count when one of their lines changed.
- Definition rules anchor on the part that matters: docstrings, positional arguments and type hints on the signature (editing a body leaves them alone, adding a parameter does not), complexity and size on the whole function.
- Call-graph rules (`private-names`, `single-use`) and `dead-code` compare findings keyed by `path::function` at the base and now, and report the new ones. Removing a caller elsewhere still surfaces the function it leaves single-use.
- `duplicates` reports clones absent at the base (jscpd `--baseline-from-ref`).

`files` mode reports every finding in the changed files (call-graph rules: in the whole tree). It suits new projects that start clean. Set it with the workflow input `mode: files`, or locally with `QA_GATES_MODE=files`.

## Exceptions and the baseline

`qa-exceptions.toml` at the repository root is the one place a function is allowed past a gate; every gate reads it. Each `[[exception]]` needs all four fields, and anything else stops the hook:

```toml
[[exception]]
function = "mypkg/reports.py::ReportBuilder.__init__"   # path::Class.method, or a bare path for module-level findings
rule = "PLR0917"
reason = "Public switch surface: callers pass these by keyword."
date = 2026-11-27
```

`examples/qa-exceptions.toml` holds a fuller example.

Note: record a complexity or positional-argument exception in `qa-exceptions.toml` and not as `# noqa`, because those two gates ignore inline `# noqa` comments.
The other gates also honour `# noqa: CODE` on the finding's line, and `single-use` honours `# hook` on the `def` line.

The `complexity-baseline` hook writes `qa-baseline.json`. The `complexity` hook reads it at the base commit, lowered by the working-tree copy: a change cannot add or raise its own entries. The adoption change, whose base has no baseline, uses the working-tree copy.
When a baseline function gets simpler, the `complexity` hook prints a note; run the baseline hook again to lock the lower score in.

## Private names in public repositories

The `name-leak` hook fails on a changed line holding a name from a deny list: private projects, clients, servers.
The list lives outside qa-gates and outside the checked repository, and the finding gives the list position, not the name.

- Workflow: a repository or organisation secret `QA_PRIVATE_NAMES` (or a variable of that name), comma separated, for example `acme,client-x,build-01`.
- pre-commit: the environment variable `QA_PRIVATE_NAMES`, plus the file `~/.config/qa-gates/private-names` (or the path in `QA_PRIVATE_NAMES_FILE`), one name per line or comma separated, `#` for comments.

Matching ignores case, needs whole words, and treats `-`, `_`, `.` and a space inside a name as the same or absent: `client-x` also catches `Client_X` and `clientx`.
Note: keep the names file in your home directory and not in the repository, because a tracked copy publishes the list; the hook stops when the file is tracked.

## The pull request report

On a pull request the `report` job runs `qa-gates report` and posts one comment, updated in place on each push:

- **Coverage.** The tests run with coverage in every Python process they start (coverage's `.pth` hook with `COVERAGE_PROCESS_START`). The comment gives changed-line coverage, total coverage, and per changed file the changed lines the tests run and the ones they miss. With `coverage-min` set, the job fails below it, after posting the comment.
- **Mutation testing.** mutmut 2 mutates the lines the PR adds in source files (tests and migrations left out) and runs the tests against each mutant. The comment counts killed, survived, timeout and untested mutants, and lists each survivor with its `file:line` and diff. A survivor is a missing test, or an equivalent mutant to mark with `# pragma: no mutate` and a reason. After `mutation-minutes` it stops, restores the sources and counts the mutants it did not reach as untested. Advisory.
- **Public API** (`public: true`). Public module-level names, classes and public methods that the PR adds, removes or re-signs. Public means no leading underscore and not imported; a literal `__all__` decides when the module has one. Test, migration and private modules are left out. Advisory.

The test command defaults to `python runtests.py` when the repository has one, `python -m pytest` when pytest is configured, `python manage.py test` for a Django project, and `python -m pytest` otherwise; `.venv/bin` comes first on `PATH`.
The job's Python has no database service: a project whose tests need Postgres points its test settings at SQLite for this job, or keeps its own CI for the database tests.
A pull request from a fork gets a read-only token: its report stays in the job summary.

Run the same report locally (needs the `report` extra):

```sh
pip install "qa-gates[report] @ git+https://github.com/RamezIssac/qa-gates@v1"
qa-gates report --base origin/main --public --output report.md
```

## Workflow inputs

| Input | Default | Meaning |
|---|---|---|
| `mode` | `lines` | `lines` or `files`, see above |
| `python-version` | `3.12` | Python for pre-commit, the hook environments and the report |
| `install` | empty | Shell command that installs the project and its test requirements into `.venv`, for `deptry` and the report |
| `coverage` | `true` | Changed-line and total coverage in the PR comment |
| `coverage-min` | empty | Changed-line coverage percentage the job fails below; empty reports only |
| `mutation` | `true` | Mutation testing on the changed lines in the PR comment |
| `mutation-minutes` | `30` | Time budget for mutation testing; the mutants it does not reach count as untested. The job stops at 60 minutes |
| `public` | `false` | Public API added, removed or re-signed, in the PR comment |
| `src` | empty | Comma-separated source roots for coverage, mutation and the public API; empty is the repository |
| `test-command` | detected | Shell command that runs the tests, see above |
| secret `QA_GATES_TOKEN` | none | Read access to qa-gates while it is private |
| secret `QA_PRIVATE_NAMES` | none | The `name-leak` deny list, comma separated (a variable of that name also works) |

The report job installs qa-gates at the `rev` the caller's `.pre-commit-config.yaml` pins for its hooks.

## The qa-checklist skill

`skills/qa-checklist/SKILL.md` is an agent skill: the steps an agent runs on its branch before pushing, in order.

1. The qa-gates hooks on `origin/main...HEAD`; fix each gate finding or record an exception.
2. A simplify pass over the diff: reuse, single-use one-liners, comment and docstring length, dead code; `git diff --shortstat` before and after.
3. `qa-gates report` locally: a test for each missed changed line and each non-equivalent surviving mutant, equivalent mutants named.
4. The proof-of-work folder.
5. The PR text by the wording rules, checked with the `docs-language` and `name-leak` hooks.

The agent ends with a ticked checklist in its final report.

Install it where the agent harness reads skills, as a copy or a symlink to a clone of qa-gates:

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

The one line for a project's `AGENTS.md` (or `CLAUDE.md`):

```text
Before each push, run the qa-checklist skill and paste its filled checklist into your final report.
```

The step 3 report needs the `report` extra installed where the agent runs, see [The pull request report](#the-pull-request-report).

## Decisions

| Decision | Choice |
|---|---|
| Docstrings | ruff D101, D102, D103, D106: public names only |
| Changed lines or whole files | changed lines; `mode: files` for new projects |
| Docstring sentence cap | 1 to 3 sentences |
| Type hints | advisory |
| Complexity | complexipy 15 on new and changed functions, per-function ratchet against `qa-baseline.json` |
| Arguments | PLR0917 (positional) at 5 instead of PLR0913 (all arguments) |
| Size rules and hotspots | advisory |
| Exceptions | one `qa-exceptions.toml` per repository: function, rule, reason, date |
| Private-name and single-use rules | base against the change, new findings only; single-use on private names only |
| Test patch allowlist | opt-in per repository |
| Duplicate and dead code | opt-in |
| Dependency check (deptry) | opt-in, advisory, run with the project installed |
| Coverage | changed-line and total coverage in the PR comment; `coverage-min` gates when set |
| Mutation testing | mutmut 2 on the lines the PR adds, advisory PR comment |
| Public API surface | opt-in advisory PR comment: names added, removed, re-signed |
| Private names | opt-in gate for public repositories; the deny list lives outside qa-gates |
| Docs language | gate on Markdown, reST and `docs/`: prohibitions, em dashes, EN/AR twin parity |
| Judgment checks (simplify, surviving mutants, proof of work, PR wording) | one `qa-checklist` skill, run by the agent before each push |
| Platform | GitHub only for now |

## Develop

```sh
python -m pip install -e ".[dev]"
python -m pytest
pre-commit try-repo /path/to/qa-gates complexity --all-files   # from another repository: one hook from this working copy
```

The test suite also runs every default gate on this repository in files mode.
