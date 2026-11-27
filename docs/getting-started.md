# Getting started

qa-gates is a set of pre-commit hooks plus a reusable GitHub workflow. A repository adopts it in three steps.

## 1. Add the hooks

`.pre-commit-config.yaml`:

```yaml
repos:
  - repo: https://github.com/RamezIssac/qa-gates
    rev: v1
    hooks: [{id: docstrings}, {id: docstring-length}, {id: type-hints}, {id: complexity}, {id: complexity-baseline},
            {id: positional-args}, {id: size}, {id: hotspots}, {id: comment-blocks}, {id: em-dash},
            {id: docs-language}, {id: private-names}, {id: single-use}]
```

A public repository adds `{id: name-leak}`, see [Private names in public repositories](configuration.md#private-names-in-public-repositories).
The em dash and prohibition rules are off until the project enables them, see [House rules](configuration.md#house-rules).

## 2. Add the workflow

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
The inputs are listed in [Workflow inputs](configuration.md#workflow-inputs).

## 3. Write the complexity baseline

```sh
pre-commit run complexity-baseline --hook-stage manual
git add qa-baseline.json
```

Commit it with the two files above. From then on a function in the baseline may not get more complex, see [Exceptions and the baseline](configuration.md#exceptions-and-the-baseline).

## While qa-gates is private

A calling repository needs two things:

1. In qa-gates, Settings > Actions > General > Access: "Accessible from repositories owned by the user". This lets callers use the workflow.
2. A secret `QA_GATES_TOKEN` in the calling repository (fine-grained token, read access to qa-gates contents). pre-commit clones the hook repository with it; the caller's own `GITHUB_TOKEN` cannot read another private repository.

## Next

- [Configuration reference](configuration.md): every hook, rule code, option and default.
- [The qa-checklist skill](checklist.md): the checks that need judgment, run by an agent before each push.
- [FAQ](faq.md): opting out, the exceptions file, the baseline, private names.
