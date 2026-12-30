# qa-gates

QA gates for Python repositories, in three parts:

- **pre-commit hooks** that check docstrings, complexity, arguments, comments, private-name use and more on every commit;
- a **reusable GitHub workflow** that runs the same hooks on each pull request and posts one comment on the blast radius, line and branch coverage, mutation testing (mutmut 3), the public API and a project's own add-on section;
- the **`qa-checklist` agent skill** for the checks that need judgment, run by a coding agent before each push.

By default a gate fails only on the lines a change adds or edits. Legacy code outside the change passes.

## Adopt it

1. `.pre-commit-config.yaml`: one entry with `repo: https://github.com/RamezIssac/qa-gates`, `rev: v1` and the hook ids.
2. `.github/workflows/qa.yml`: a job with `uses: RamezIssac/qa-gates/.github/workflows/qa.yml@v1` on `pull_request`.
3. Write the complexity baseline and commit it: `pre-commit run complexity-baseline --hook-stage manual`, then `git add qa-baseline.json`.
4. Optional: install the skill where your agent reads skills, for example `ln -s ~/src/qa-gates/skills/qa-checklist ~/.claude/skills/qa-checklist`, and add one line to `AGENTS.md`. See [The qa-checklist skill](docs/checklist.md).

The full snippets are in [Getting started](docs/getting-started.md).

## The checks

| Gates (fail the commit or PR) | Advisory (print and pass) |
|---|---|
| Docstrings on public names, docstring length (1 to 3 sentences) | Type hints |
| Cognitive complexity at most 15, no rise over the baseline | Size: returns, branches, statements |
| At most 5 positional arguments | Hotspots: complexity times recent commits |
| Comment blocks of at most 2 lines | Dead code (opt-in) |
| Private functions used from outside, private one-liners called once | Dependency check with deptry (opt-in) |
| Docs pages: EN/AR twins in step; em dashes and prohibition wording when enabled | PR comment: blast radius, coverage, mutation testing, public API, add-on |
| Opt-in: private names in a public repository, test patch targets, duplicate code | |

Every hook and rule code is listed in the [Configuration reference](docs/configuration.md#hooks-and-rule-codes). Leave an id out of `hooks:` to opt out of it.

## Exceptions and the baseline

- `qa-exceptions.toml` at the repository root is the one place a function is allowed past a gate. Each entry names the function, the rule, a reason and a date. See [examples/qa-exceptions.toml](examples/qa-exceptions.toml).
- `qa-baseline.json` records every function over complexity 15 with its score. A change may not raise a recorded score or add an entry; when a function gets simpler, rerun the baseline hook to lock the lower score in.

Details: [Exceptions and the baseline](docs/configuration.md#exceptions-and-the-baseline).

## Documentation

| Page | Holds |
|---|---|
| [Getting started](docs/getting-started.md) | Adoption in 3 steps |
| [Configuration reference](docs/configuration.md) | Every hook and rule code, house rules, the settings file, which findings count, exceptions and the baseline, private names, the PR report and its blast radius, workflow inputs |
| [The qa-checklist skill](docs/checklist.md) | Steps, install per harness, the `AGENTS.md` line, custom steps |
| [Before and after pictures](docs/shots.md) | `qa-gates shots`: the project's screens on the old and the new version, changed ones marked, the proof page and the PR's Proof section |
| [UI rules](docs/ui-rules.md) | Numbered rules for the screens of a business application: forms, lists, reports, prints, every page |
| [FAQ](docs/faq.md) | Opting out, the exceptions file, the baseline, private names |

## Develop

```sh
python -m pip install -e ".[dev]"
python -m pytest
pre-commit try-repo /path/to/qa-gates complexity --all-files   # from another repository: one hook from this working copy
```

The test suite also runs every default gate on this repository in files mode.

## License

MIT, see [LICENSE](LICENSE).
