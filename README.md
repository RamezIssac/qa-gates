# qa-gates

Shared QA gates for Python repositories: pre-commit hooks plus a reusable GitHub workflow.
`.pre-commit-hooks.yaml` owns the rule list, `pyproject.toml` pins the tool versions, `qa_gates/` holds the custom checks and the thresholds.
A repository adopts it with one pre-commit entry and a 3-line workflow.

## Adopt it

`.pre-commit-config.yaml`:

```yaml
repos:
  - repo: https://github.com/RamezIssac/qa-gates
    rev: v1
    hooks: [{id: docstrings}, {id: docstring-length}, {id: type-hints}, {id: complexity}, {id: complexity-baseline},
            {id: positional-args}, {id: size}, {id: hotspots}, {id: comment-blocks}, {id: em-dash},
            {id: private-names}, {id: single-use}]
```

`.github/workflows/qa.yml`:

```yaml
on: [pull_request]
jobs:
  qa: {uses: RamezIssac/qa-gates/.github/workflows/qa.yml@v1, secrets: inherit}
```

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
| `em-dash` | No em dash in Python, Markdown, reST or HTML (QA402) | gate | qa_gates |
| `private-names` | A private function called from a registered entry point (QA101) or used by another module (QA102) | gate | qa_gates |
| `single-use` | A private one-line function called exactly once (QA201) | gate | qa_gates |
| `test-patches` | Patch targets in tests (`mock.patch`, `mocker.patch`, pytest `monkeypatch`) outside the boundary allowlist (QA501); targets it cannot resolve are listed (QA502) | gate, opt-in | qa_gates |
| `duplicates` | New duplicate code | gate, opt-in | jscpd |
| `dead-code` | New unused code | advisory, opt-in | vulture |
| `deptry` | Imports missing from the declared dependencies, declared dependencies never imported | advisory, opt-in | deptry |

Opt-in hooks are left out of the adoption snippet; add their ids to use them.

- `test-patches` allows `urllib.request`, `requests`, `httpx`, `subprocess`, `smtplib`, `socket`, `os.environ`, `django.conf.settings`, `time`, `datetime` and `django.utils.timezone`. Add more with `args: [--allow=mypkg.clients]`.
- `deptry` runs with the interpreter of the project's own environment, `.venv/bin/python` by default (`args: [--python=path]`). In the workflow, the `install` input creates it, for example `install: python -m venv .venv && .venv/bin/pip install -e .`.
- `private-names`, `single-use` and `dead-code` read the whole repository; `args: [--src=mypkg]` limits them to source roots.

## Which findings count

By default (`lines` mode) a gate fails only on what the change adds or edits. Legacy findings outside the change pass.

- The change is measured against a base commit: the merge base of `--from-ref` and `--to-ref` when pre-commit runs on a ref range (the workflow does), otherwise `HEAD` (at commit time).
- Line rules (comment blocks, em dash, sentence cap, test patches) count when one of their lines changed.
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

## Workflow inputs

| Input | Default | Meaning |
|---|---|---|
| `mode` | `lines` | `lines` or `files`, see above |
| `python-version` | `3.12` | Python for pre-commit and the hook environments |
| `install` | empty | Shell command that installs the project into `.venv`, for `deptry` |
| secret `QA_GATES_TOKEN` | none | Read access to qa-gates while it is private |

Not built yet: a `mutation` input (mutation testing on the changed lines as an advisory PR comment) and a `public` input (public API surface comment for libraries).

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
| Platform | GitHub only for now |

## Develop

```sh
python -m pip install -e ".[dev]"
python -m pytest
pre-commit try-repo /path/to/qa-gates complexity --all-files   # from another repository: one hook from this working copy
```

The test suite also runs every default gate on this repository in files mode.
