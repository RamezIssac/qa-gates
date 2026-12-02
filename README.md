# qa-gates

Shared QA gates for Python repositories: pre-commit hooks plus a reusable GitHub workflow that also posts one PR comment on coverage, mutation testing and the public API.
The `qa-checklist` agent skill in `skills/` covers the checks that need judgment; agents run it before each push.

## Adopt it

1. `.pre-commit-config.yaml`: one entry for `https://github.com/RamezIssac/qa-gates` with the hook ids.
2. `.github/workflows/qa.yml`: `uses: RamezIssac/qa-gates/.github/workflows/qa.yml@v1`.
3. `pre-commit run complexity-baseline --hook-stage manual`, then commit `qa-baseline.json`.

The full snippets are in [Getting started](docs/getting-started.md).

## Documentation

| Page | Holds |
|---|---|
| [Getting started](docs/getting-started.md) | Adoption in 3 steps, access while qa-gates is private |
| [Configuration reference](docs/configuration.md) | Every hook and rule code, house rules and their defaults, the settings file, which findings count, exceptions and the baseline, private names, the PR report, workflow inputs, decisions |
| [The qa-checklist skill](docs/checklist.md) | Steps, install per harness, the `AGENTS.md` line, checklist configuration and custom steps, the proof fallback |
| [FAQ](docs/faq.md) | Opting out, the exceptions file, the baseline, private names |

## Develop

```sh
python -m pip install -e ".[dev]"
python -m pytest
pre-commit try-repo /path/to/qa-gates complexity --all-files   # from another repository: one hook from this working copy
```

The test suite also runs every default gate on this repository in files mode.
