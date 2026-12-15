# FAQ

## How do I opt out of a hook?

Leave its id out of the `hooks:` list in `.pre-commit-config.yaml`. The workflow runs that same file, so the hook stops in both places.

## How do I switch a house rule on or off?

List it under `enable` or `disable` in `[tool.qa-gates]` (or `.qa-gates.toml`). Em dash (QA402) and prohibition wording (QA801) start off; comment-block length (QA401) and the docstring sentence cap (QA403) start on, with limits of 2 lines and 3 sentences. See [House rules](configuration.md#house-rules).

```toml
[tool.qa-gates]
enable = ["QA402"]
max-comment-lines = 4
```

## How do I skip a step of the qa-checklist skill?

`skip = ["mutants"]` under `[tool.qa-gates.checklist]`. The step stays in the agent's checklist, marked skipped. See [Configure the checklist](checklist.md#configure-the-checklist).

## One function has to stay over a limit. What do I do?

Add it to `qa-exceptions.toml` at the repository root with all four fields:

```toml
[[exception]]
function = "mypkg/reports.py::ReportBuilder.__init__"
rule = "PLR0917"
reason = "Public switch surface: callers pass these by keyword."
date = 2026-11-27
```

Note: record complexity and positional-argument exceptions in `qa-exceptions.toml` and not as `# noqa`, because those two gates ignore inline `# noqa` comments.
The other gates also accept `# noqa: CODE` on the finding's line. See [Exceptions and the baseline](configuration.md#exceptions-and-the-baseline).

## What is `qa-baseline.json` and when do I update it?

It records every function over cognitive complexity 15 with its score, written once by `pre-commit run complexity-baseline --hook-stage manual`. A change may not raise a recorded score or add an entry. When a function gets simpler the `complexity` hook prints a note: run the baseline hook again and commit the lower score.

## Legacy code fails the gates. Do I have to fix it all first?

No. In the default `lines` mode a gate fails only on what the change adds or edits. `mode: files` (workflow input) or `QA_GATES_MODE=files` (locally) reports every finding in the changed files, for new projects that start clean. See [Which findings count](configuration.md#which-findings-count).

## How do I keep private project names out of a public repository?

Add `{id: name-leak}` to the hooks and give it a deny list outside the repository: the secret or variable `QA_PRIVATE_NAMES` in the workflow, and `~/.config/qa-gates/private-names` or the `QA_PRIVATE_NAMES` environment variable locally. Matching ignores case and separators: `client-x` also catches `Client_X`. See [Private names in public repositories](configuration.md#private-names-in-public-repositories).

## Where is the PR comment for a pull request from a fork?

In the job summary. A fork gets a read-only token, so the report job cannot post a comment.

## My tests need Postgres. Does the report work?

Yes. Name the containers in the `services` input and their settings in `env`, see [The pull request report](configuration.md#the-pull-request-report). Postgres, Meilisearch, Elasticsearch and OpenSearch all start this way.
