"""The `qa-gates` command: one subcommand per check family, called by the hooks in .pre-commit-hooks.yaml."""

import argparse
import shlex
import sys

from . import callgraph, checklist, complexity, docs, extras, leaks, lint, patches, prose, report, shots


def build_parser():
    """Return the argument parser with one subcommand per check family."""
    parser = argparse.ArgumentParser(prog="qa-gates")
    commands = parser.add_subparsers(dest="command", required=True)

    ruff = commands.add_parser("ruff", help="ruff rules on the definitions or lines a change touches")
    ruff.add_argument("--select", required=True, help="comma-separated ruff rule codes")
    ruff.add_argument("--anchor", choices=lint.ANCHORS, default="line", help="what must change for a finding to count")
    ruff.add_argument("--advisory", action="store_true", help="print findings, never fail")
    ruff.add_argument("--ignore-noqa", action="store_true", help="refuse inline # noqa for these rules")
    ruff.add_argument("files", nargs="*")
    ruff.set_defaults(handler=lambda args: lint.run(args.files, args.select, args.anchor, advisory=args.advisory, ignore_noqa=args.ignore_noqa))

    text = commands.add_parser("prose", help="QA401 comment blocks, QA402 em dash, QA403 docstring sentences")
    text.add_argument("--select", required=True, help="comma-separated codes out of QA401, QA402, QA403")
    text.add_argument("files", nargs="*")
    text.set_defaults(handler=lambda args: prose.run(args.files, args.select))

    doc = commands.add_parser("docs", help="QA801 prohibitions, QA402 em dash, QA802 EN/AR twin parity on docs pages")
    doc.add_argument("files", nargs="*")
    doc.set_defaults(handler=lambda args: docs.run(args.files))

    leak = commands.add_parser("name-leak", help=f"QA701 private names from {leaks.NAMES_ENV} or {leaks.DEFAULT_FILE}")
    leak.add_argument("files", nargs="*")
    leak.set_defaults(handler=lambda args: leaks.run(args.files))

    cx = commands.add_parser("complexity", help=f"QA601 cognitive complexity over {complexity.LIMIT}, with a baseline ratchet")
    cx.add_argument("--update-baseline", action="store_true", help=f"write {complexity.BASELINE_FILE} and exit")
    cx.add_argument("files", nargs="*")
    cx.set_defaults(handler=lambda args: (complexity.update_baseline if args.update_baseline else complexity.run)(args.files))

    hot = commands.add_parser("hotspots", help="rank functions by cognitive complexity times recent commits")
    hot.add_argument("--since", default="2 years ago")
    hot.add_argument("--top", type=int, default=10)
    hot.add_argument("files", nargs="*")
    hot.set_defaults(handler=lambda args: complexity.hotspots(args.files, args.since, args.top))

    graph = commands.add_parser("callgraph", help="QA101/QA102 private names, QA201 single-use one-liners")
    graph.add_argument("--select", required=True, help="comma-separated codes out of QA101, QA102, QA201")
    graph.add_argument("--src", action="append", help="source root, repeatable (default: the repository)")
    graph.set_defaults(handler=lambda args: callgraph.run(args.src or ["."], args.select))

    patch = commands.add_parser("patches", help="QA501 patch targets in tests off the allowlist")
    patch.add_argument("--allow", action="append", default=[], help="extra allowed target prefix, repeatable")
    patch.add_argument("files", nargs="*")
    patch.set_defaults(handler=lambda args: patches.run(args.files, args.allow))

    dup = commands.add_parser("duplicates", help="new duplicate code (jscpd)")
    dup.add_argument("--ignore", action="append", default=[], help="extra glob to skip, repeatable")
    dup.set_defaults(handler=lambda args: extras.duplicates(args.ignore))

    dead = commands.add_parser("dead-code", help="new unused code (vulture), advisory")
    dead.add_argument("--src", action="append", help="source root, repeatable (default: the repository)")
    dead.set_defaults(handler=lambda args: extras.dead_code(args.src or ["."]))

    deps = commands.add_parser("deptry", help="dependency issues (deptry) seen from the project's environment, advisory")
    deps.add_argument("--python", default=".venv/bin/python", help="interpreter of the environment the project is installed in")
    deps.set_defaults(handler=lambda args: extras.deptry(args.python))

    add_report_command(commands)
    add_checklist_commands(commands)
    pictures = commands.add_parser("shots", help="before and after pictures of the screens in [tool.qa-gates.shots], changed ones framed")
    pictures.add_argument("--base", required=True, help="ref the old version is taken from (its merge base with HEAD)")
    pictures.add_argument("--output", default="proofs/shots", help="folder for index.html, sheet.png, proof.md and shots.json")
    pictures.add_argument("--publish", action="store_true", help="push proof.md's pictures to <branch>-proofs on GitHub and link them")
    pictures.set_defaults(handler=lambda args: shots.run(args.base, args.output, publish=args.publish))
    return parser


def add_report_command(commands):
    """Add `qa-gates report`: the pull request comment on blast radius, coverage, mutation testing and the public API."""
    pr = commands.add_parser("report", help="blast radius, coverage, mutation testing and public API of a change, as one markdown comment")
    pr.add_argument("--base", required=True, help="ref the change is measured against (its merge base with HEAD)")
    pr.add_argument("--test-command", default="", help="shell command that runs the tests (default: detected)")
    pr.add_argument("--no-coverage", dest="coverage", action="store_false")
    pr.add_argument("--no-mutation", dest="mutation", action="store_false")
    pr.add_argument("--public", action="store_true", help="list the public names added, removed or changed")
    pr.add_argument("--no-blast-radius", dest="blast_radius", action="store_false", help="leave out the advisory blast radius")
    pr.add_argument("--src", action="append", help="source root, repeatable (default: the repository)")
    pr.add_argument("--exclude", action="append", default=[], help=f"glob left out of coverage and mutation, repeatable, on top of {', '.join(report.EXCLUDE)}")
    pr.add_argument("--coverage-min", type=float, help="fail below this changed-line coverage percentage")
    pr.add_argument("--branch-coverage-min", type=float, help="fail below this changed-branch coverage percentage")
    pr.add_argument("--mutation-minutes", type=float, default=30, help="stop mutation testing after this many minutes")
    pr.add_argument("--addon", default="", help="shell command whose markdown stdout becomes a section of the comment")
    pr.add_argument("--output", default="qa-report.md", help="markdown file to write")
    pr.set_defaults(handler=lambda args: report.run(
        args.base, test_command=args.test_command, coverage=args.coverage, mutation=args.mutation, public=args.public,
        blast_radius=args.blast_radius, roots=args.src or ["."], minimum=args.coverage_min, branch_minimum=args.branch_coverage_min,
        exclude=args.exclude, addon=args.addon, rerun=rerun_command(args.argv), minutes=args.mutation_minutes,
        output=args.output,
    ))


def rerun_command(argv):
    """Return the `qa-gates report` command line of argv without --output, for the report's footer."""
    kept, skip = [], False
    for word in argv:
        if not skip and word.split("=")[0] != "--output":
            kept.append(word)
        skip = word == "--output"
    return shlex.join(["qa-gates", *kept])


def add_checklist_commands(commands):
    """Add `qa-gates checklist` (the ordered steps, custom command steps) and `qa-gates proof` (the fallback proof page)."""
    steps = commands.add_parser("checklist", help="the project's qa-checklist steps in order, from [tool.qa-gates.checklist]")
    steps.add_argument("--run", metavar="STEP", help="run this custom command step and print its checklist line")
    steps.set_defaults(handler=lambda args: checklist.run_step(args.run) if args.run else checklist.show())

    page = commands.add_parser("proof", help="write proofs/<date>_<topic>/index.md when no proof-of-work skill is installed")
    page.add_argument("--topic", required=True, help="short slug for the folder name")
    page.add_argument("--checklist", required=True, help="file holding the ticked checklist")
    page.add_argument("--test-command", required=True, help="shell command that runs the tests; its output tail goes in")
    page.add_argument("--report", default="qa-report.md", help="qa-gates report output to take the coverage and mutation lines from")
    page.add_argument("--before", required=True, help="git diff --shortstat before the simplify pass")
    page.add_argument("--after", required=True, help="git diff --shortstat after the simplify pass")
    page.set_defaults(handler=lambda args: checklist.proof(
        args.topic, args.checklist, args.test_command, args.report, (args.before, args.after)))


def main(argv=None):
    """Run the subcommand named in argv and exit with its code."""
    argv = sys.argv[1:] if argv is None else argv
    args = build_parser().parse_args(argv)
    args.argv = argv
    sys.exit(args.handler(args))
