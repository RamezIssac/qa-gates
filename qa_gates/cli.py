"""The `qa-gates` command: one subcommand per check family, called by the hooks in .pre-commit-hooks.yaml."""

import argparse
import sys

from . import callgraph, complexity, extras, lint, patches, prose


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
    return parser


def main(argv=None):
    """Run the subcommand named in argv and exit with its code."""
    args = build_parser().parse_args(argv)
    sys.exit(args.handler(args))
