# Configuration reference

Gates fail the commit or the pull request. Advisory hooks print their findings and pass.
`.pre-commit-hooks.yaml` owns the rule list, `pyproject.toml` pins the tool versions, `qa_gates/` holds the custom checks and `qa_gates/config.py` the house-rule defaults.

## Hooks and rule codes

| Hook id | What it checks | Kind | Tool |
|---|---|---|---|
| `docstrings` | Docstring on public classes, methods, functions and nested classes (D101, D102, D103, D106); tests and migrations excluded | gate | ruff |
| `docstring-length` | Docstring prose of 1 to 3 sentences (`max-docstring-sentences`), counted before `Args:`/`Returns:`/`:param` sections (QA403) | gate, house rule on | qa_gates |
| `type-hints` | Missing annotations (ANN) | advisory | ruff |
| `complexity` | Cognitive complexity at most 15 on new and changed functions; a function in `qa-baseline.json` may not rise above its recorded score (QA601) | gate | complexipy |
| `complexity-baseline` | Writes `qa-baseline.json`: every function over 15 with its score (manual stage) | tool | complexipy |
| `positional-args` | At most 5 positional arguments (PLR0917); keyword-only arguments are free | gate | ruff |
| `size` | Returns over 6, branches over 12, statements over 50 per function (PLR0911, PLR0912, PLR0915) | advisory | ruff |
| `hotspots` | Functions in the changed files ranked by cognitive complexity times commits in the last 2 years | advisory | complexipy, git |
| `comment-blocks` | Comment blocks of at most 2 lines (`max-comment-lines`) (QA401) | gate, house rule on | qa_gates |
| `em-dash` | No em dash in Python or HTML outside `docs/` (QA402) | gate, house rule off | qa_gates |
| `docs-language` | On Markdown and reST pages and `docs/`: prohibitions such as `never`, `don't`, `do not`, `must not` and their Arabic forms (QA801, house rule off), em dashes (QA402, house rule off), an EN/AR twin page that is missing or holds a different number of headings (QA802) | gate | qa_gates |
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


## House rules

Four rules are a matter of house style. Each one can be switched on or off per project, and two take a limit.

| Rule | Hook | Default | Option | Option default |
|---|---|---|---|---|
| QA401 comment block length | `comment-blocks` | on | `max-comment-lines` | 2 |
| QA403 docstring sentence cap | `docstring-length` | on | `max-docstring-sentences` | 3 |
| QA402 em dash | `em-dash`, `docs-language` | off | | |
| QA801 prohibition wording | `docs-language` | off | | |

The other rules (docstrings, complexity, positional arguments, private names, single-use, EN/AR twin parity QA802, name leaks, test patches) are not configurable here. A function is let past them through [the exceptions file](#exceptions-and-the-baseline).

## Settings file

Settings live in `pyproject.toml` under `[tool.qa-gates]`, or, for a repository without `pyproject.toml`, at the top level of `.qa-gates.toml`. A repository keeps one of the two; with both present the hooks stop.

```toml
[tool.qa-gates]
enable = ["QA402", "QA801"]        # house rules that are off by default
disable = ["QA403"]                # house rules that are on by default
max-comment-lines = 3              # QA401
max-docstring-sentences = 4        # QA403

[tool.qa-gates.checklist]          # the qa-checklist skill, see checklist.md
skip = ["mutants"]

[tool.qa-gates.blast-radius]       # paths the report's blast radius reads
docs-source = "docs/source"
docs-templates = ["*/guide/templates/*"]
```

The same keys in `.qa-gates.toml` drop the `tool.qa-gates` prefix (`enable = [...]` at the top, `[checklist]` and `[blast-radius]` for the tables).

| Key | Type | Default | Meaning |
|---|---|---|---|
| `enable` | list of rule codes | `[]` | Switch on QA402 or QA801 |
| `disable` | list of rule codes | `[]` | Switch off QA401 or QA403 |
| `max-comment-lines` | whole number, at least 1 | `2` | Longest comment block QA401 accepts |
| `max-docstring-sentences` | whole number, at least 1 | `3` | Most docstring sentences QA403 accepts (the least is 1) |
| `checklist` | table | built-in steps | See [Configure the checklist](checklist.md#configure-the-checklist) |
| `blast-radius.docs-source` | path | the folder of the shallowest `conf.py` under `docs/`, else `docs` | Sphinx source directory; the docs pages are the `.rst` and `.md` files under it |
| `blast-radius.docs-templates` | list of globs | `["*docs/templates/*"]` | Templates that are in-app docs, listed under Docs in the blast radius |
| `blast-radius.locale` | list of globs | `["*locale/*/LC_MESSAGES/*.po"]` | gettext catalogs the translation facts read; the language is the folder above `LC_MESSAGES` |
| `shots` | table | none | The screens `qa-gates shots` photographs before and after, see [Before and after pictures](shots.md#the-list) |

Globs match the path from the repository root, and `*` also matches `/`.

An unknown key, a rule code outside the four house rules, a code in both lists or a limit below 1 stops the hook with the file and the key. In the report, a bad `blast-radius` table leaves the section with one line and the error in the job log.
The hooks read the settings of the repository they run in, locally and in the workflow's pre-commit job; the workflow has no inputs for them.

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

- **Blast radius** (`blast-radius: true`, the default). The code and docs in the repository the change reaches, with a high, medium or low rating. Advisory, see [Blast radius](#blast-radius).
- **Coverage.** The tests run with line and branch coverage in every Python process they start (coverage's `.pth` hook with `COVERAGE_PROCESS_START`). The comment gives changed-line and changed-branch coverage, total coverage, and per changed file the changed lines the tests run, the ones they miss and the changed-line branches taken. With `coverage-min` or `branch-coverage-min` set, the job fails below it, after posting the comment (unless `advisory` is on).
- **Mutation testing.** mutmut 3 mutates the lines the PR adds in source files and runs the tests against each mutant, in a `mutants/` copy of the repository the report deletes afterwards. A pytest test command runs through mutmut's own runner, which runs only the tests that reach each mutant. Any other test command (`python runtests.py`, `manage.py test`) runs whole, once per mutant, after a check that it fails when every mutated function raises. The comment counts killed, survived, timeout, not run and other mutants, and lists up to 40 survivors with `file:line`, the original and the mutant; a mutant no test reaches counts as survived. A survivor is a missing test, or an equivalent mutant to mark with `# pragma: no mutate` and a reason. After `mutation-minutes` it stops and counts the mutants it did not reach as not run. The project's `[tool.mutmut]` settings apply (for example `process_isolation`), except the files to mutate and the pytest arguments, which come from the change and `test-command`. Advisory.
- **Public API** (`public: true`). Public module-level names, classes and public methods that the PR adds, removes or re-signs. Public means no leading underscore and not imported; a literal `__all__` decides when the module has one. Test, migration and private modules are left out. Advisory.
- **Add-on** (`addon`). The markdown a project command prints becomes its own section, cut at 20,000 characters. The command runs in the project's environment with `QA_GATES_BASE` set to the merge base; it brings its own heading. A non-zero exit becomes one line.

Coverage and mutation leave out tests, migrations and the runner configuration files `noxfile.py`, `fabfile.py` and `runtests.py`; the `exclude` input adds globs, matched from the right of the path (`tasks.py`, `scripts/*.py`).
The comment ends with the commit, the base and the command that reruns the report locally, and stays under GitHub's 65,536-character limit: a longer report is cut on a line end.

The test command defaults to `python runtests.py` when the repository has one, `python -m pytest` when pytest is configured, `python manage.py test` for a Django project, and `python -m pytest` otherwise; `.venv/bin` comes first on `PATH`.
The report job starts the service containers the `services` input names, and `env` sets the environment the install, the tests and the add-on see:

```yaml
    with:
      services: >-
        {"postgres": {"image": "postgres:17", "env": {"POSTGRES_PASSWORD": "postgres"}, "ports": ["5432:5432"],
         "options": "--health-cmd pg_isready --health-interval 5s --health-retries 10"},
         "meilisearch": {"image": "getmeili/meilisearch:v1.60.1", "env": {"MEILI_MASTER_KEY": "test-master-key"}, "ports": ["7700:7700"]}}
      env: |
        DJANGO_SETTINGS_MODULE=tests.settings_services
        POSTGRES_HOST=localhost
        POSTGRES_PASSWORD=postgres
        MEILI_URL=http://localhost:7700
        MEILI_API_KEY=test-master-key
```

`services` takes the `jobs.<job_id>.services` mapping as JSON; the runner waits for each container's health check before the first step.
A pull request from a fork gets a read-only token: its report stays in the job summary.

Run the same report locally (needs the `report` extra):

```sh
pip install "qa-gates[report] @ git+https://github.com/RamezIssac/qa-gates@v1"
qa-gates report --base origin/main --public --output report.md
```

`--no-blast-radius`, `--no-coverage` and `--no-mutation` leave a section out; `--exclude`, `--branch-coverage-min` and `--addon` match the workflow inputs. The report installs its pinned coverage and mutmut into the project's `.venv` when that has other versions.

## Blast radius

The report opens with an advisory **Blast radius** section: the places in the repository the change reaches, read from the merge base and the head.
Each fact is one line that names the file and line (a fact about a whole file names the file) and carries a level: high, medium or low.
The section's rating is the highest level, followed by the facts that set it. Empty categories are left out.
The job passes whatever the section finds, `advisory` set or not; an error inside it becomes one line in the comment and a traceback in the job log.

Code facts:

| Fact | What it reads |
|---|---|
| Changed code | Each function or method whose source differs from the base, with the functions that call or reference it, directly and through their callers, and the subclasses that inherit a changed method. A name resolves through its import or module, `self`, `cls` or `super()` in the class hierarchy, `Class.name`, or a name one definition in the repository carries. Tests count and are shown apart |
| Changed defaults | Parameter defaults and class attribute values that differ from the base, with the subclasses that inherit them |
| Public API | The names the Public API section lists, counted as removed, re-signed and added; one computation feeds both sections |
| Migrations | New, edited or deleted files under `migrations/` outside tests, with their operations |
| Dependencies | `setup.cfg` and `pyproject.toml`: requirements and extras added or removed, bounds changed, a raised floor, Python's included |
| Templates | Changed Django templates with every template that extends or includes them, before or after the change, the Python modules that name them, and an `extends` or `include` that now names a variable. A template under a `docs-templates` glob is listed under Docs |

Docs facts:

| Fact | What it reads |
|---|---|
| Pages | reST and Markdown (MyST) pages under the Sphinx source directory added, renamed or deleted, with the pages still pointing at a gone one through `:doc:`, a toctree or an include |
| Labels | `.. _label:` and MyST `(label)=` targets removed, with the pages whose `:ref:` still names them |
| Toctree | Entries removed or added per page; an entry naming no page is marked |
| Moved sections | A heading that leaves one page and appears in another |
| Generated docs | Files a page pulls in with `include`, `literalinclude` or an autodoc directive (`automodule`, `autoclass` and the like), a CHANGELOG rendered as the release notes among them: a changed or deleted file lists the pages it feeds |
| Sphinx config | A change to the source directory's `conf.py` |
| In-app docs | Templates under `docs-templates`, read as in Templates |
| Translations | gettext messages (`gettext`, `_`, `pgettext` and their variants in Python; `trans`, `translate` and `blocktrans` in templates) that leave the source while a `.po` file under `locale` holds a translation for them, per language |

The rating rule, held in `qa_gates/blast.py` as the `KINDS` table:

| Level | Facts |
|---|---|
| high | a default value changed; a public name removed; a migration edited, deleted or holding `RemoveField`, `DeleteModel`, `RenameField`, `RenameModel`, `AlterField`, `RunSQL` or `RunPython`; a dependency floor raised; a requirement or extra removed; a deleted template still referenced; a docs page deleted or renamed; a label removed while pages refer to it; a deleted file a page still includes; a translated message gone from the source; changed code reaching 10 or more places outside tests |
| medium | changed code reaching 1 to 9 places outside tests; a changed or added template reaching 1 or more places outside tests; a public name re-signed; a new migration; a requirement or extra added or re-bounded; a label removed; a toctree entry removed; a section moved to another page; a changed file a page includes; a Sphinx config change |
| low | a public name added; a docs page added; a toctree entry added; a new include of an unchanged file; changed code or a changed template reaching only tests |

The section covers the repository under review. Which other projects and deployments pick the change up is outside its reach.

## Workflow inputs

| Input | Default | Meaning |
|---|---|---|
| `mode` | `lines` | `lines` or `files`, see [Which findings count](#which-findings-count) |
| `python-version` | `3.12` | Python for pre-commit, the hook environments and the report |
| `install` | empty | Shell command that installs the project and its test requirements into `.venv`, for `deptry` and the report |
| `coverage` | `true` | Changed-line and total coverage in the PR comment |
| `coverage-min` | empty | Changed-line coverage percentage the job fails below; empty reports only |
| `branch-coverage-min` | empty | Changed-branch coverage percentage the job fails below; empty reports only |
| `exclude` | empty | Comma-separated globs left out of coverage and mutation, on top of `noxfile.py`, `fabfile.py` and `runtests.py` |
| `mutation` | `true` | Mutation testing on the changed lines in the PR comment |
| `mutation-minutes` | `30` | Time budget for mutation testing; the mutants it does not reach count as not run. The job stops at 60 minutes |
| `public` | `false` | Public API added, removed or re-signed, in the PR comment |
| `blast-radius` | `true` | Advisory [blast radius](#blast-radius) in the PR comment; the job passes whatever it finds |
| `src` | empty | Comma-separated source roots for coverage, mutation and the public API; empty is the repository |
| `test-command` | detected | Shell command that runs the tests, see [The pull request report](#the-pull-request-report) |
| `advisory` | `false` | Report hook findings and coverage under `coverage-min` or `branch-coverage-min` in the job summary and PR comment without failing the run; pre-commit and report errors still fail |
| `services` | `{}` | Service containers for the report job, the `jobs.<job_id>.services` mapping as JSON |
| `env` | empty | Environment for the report job, one `KEY=VALUE` per line |
| `addon` | empty | Shell command whose markdown stdout becomes its own section of the PR comment, see [The pull request report](#the-pull-request-report) |
| secret `QA_GATES_TOKEN` | none | Optional token with read access to qa-gates, for a caller that cannot read it anonymously |
| secret `QA_PRIVATE_NAMES` | none | The `name-leak` deny list, comma separated (a variable of that name also works) |
| secret `QA_SSH_KEY` | none | SSH private key the `install` command reads private git dependencies with, see [Private dependencies](#private-dependencies) |

The report job installs qa-gates at the `rev` the caller's `.pre-commit-config.yaml` pins for its hooks.

An advisory caller, for a project adopting qa-gates before it gates on it:

```yaml
jobs:
  qa:
    uses: RamezIssac/qa-gates/.github/workflows/qa.yml@v1
    secrets: inherit
    permissions: {contents: read, pull-requests: write}
    with:
      advisory: true
      coverage-min: "80"
```

### Private dependencies

A project with a private git dependency passes an SSH key that reads it, without a passphrase:

```yaml
jobs:
  qa:
    uses: RamezIssac/qa-gates/.github/workflows/qa.yml@v1
    secrets:
      QA_SSH_KEY: ${{ secrets.QA_SSH_KEY }}
    permissions: {contents: read, pull-requests: write}
    with:
      install: python -m venv .venv && .venv/bin/pip install -e . "example-lib @ git+ssh://git@github.com/example-org/example-lib.git"
```

Each job's install step loads the key into an `ssh-agent`, runs `install`, then stops the agent. The key stays off disk, out of the step log and out of the environment of every process `install` can reach.

- `install`, and the build code it runs, can use the agent to read what the key reads. It cannot export the key from the agent.
- The hooks and the tests run after the agent stops: no key in the environment, on disk or in an agent. They use the private package `install` put into `.venv`.
- GitHub-hosted runners grant passwordless `sudo`, and root can read the runner's memory, which holds every secret the job receives.
- Without the secret, and on pull requests from forks (which receive no secrets), the step runs `install` as before.

Note: use a read-only deploy key of the private repository, not a personal key, because code running as root in the job can reach the key.

## Decisions

| Decision | Choice |
|---|---|
| Docstrings | ruff D101, D102, D103, D106: public names only |
| Changed lines or whole files | changed lines; `mode: files` for new projects |
| Docstring sentence cap | 1 to 3 sentences, cap set by `max-docstring-sentences` |
| Type hints | advisory |
| Complexity | complexipy 15 on new and changed functions, per-function ratchet against `qa-baseline.json` |
| Arguments | PLR0917 (positional) at 5 instead of PLR0913 (all arguments) |
| Size rules and hotspots | advisory |
| Exceptions | one `qa-exceptions.toml` per repository: function, rule, reason, date |
| Private-name and single-use rules | base against the change, new findings only; single-use on private names only |
| Test patch allowlist | opt-in per repository |
| Duplicate and dead code | opt-in |
| Dependency check (deptry) | opt-in, advisory, run with the project installed |
| Coverage | changed-line, changed-branch and total coverage in the PR comment; `coverage-min` and `branch-coverage-min` gate when set |
| Mutation testing | mutmut 3 on the lines the PR adds, advisory PR comment; pytest through mutmut's runner, other test commands once per mutant |
| Public API surface | opt-in advisory PR comment: names added, removed, re-signed |
| Blast radius | advisory PR comment, on by default: in-repository code and docs facts with a high, medium or low rating |
| Private names | opt-in gate for public repositories; the deny list lives outside qa-gates |
| Docs language | gate on Markdown, reST and `docs/`: EN/AR twin parity always; prohibitions and em dashes when enabled |
| House rules (em dash, prohibitions, comment length, docstring cap) | `[tool.qa-gates]` enable and disable lists; em dash and prohibitions off by default |
| Judgment checks (simplify, surviving mutants, proof of work, PR wording) | one `qa-checklist` skill, steps configurable in `[tool.qa-gates.checklist]` |
| Platform | GitHub only for now |

