"""Command line interface for local generation, prediction and scoring."""

import argparse
import json
from pathlib import Path
from zipfile import BadZipFile

from . import __version__, evaluate, generate, predict, score


def _render(report):
    return json.dumps(report, indent=2, sort_keys=True)


def main():
    parser = argparse.ArgumentParser(
        prog="dasta-invoice-benchmark",
        description="Synthetic three-way match, 2027 edition",
    )
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="action", required=True)
    for name, help_text in [
        ("generate", "Create fixtures, answer key and results in a NEW directory"),
        ("evaluate", "Verify inputs and print a fresh report as JSON"),
        ("predict", "Print JSONL predictions using only fixtures.zip"),
        ("score", "Score a predictions JSONL file against cases.jsonl"),
    ]:
        command = commands.add_parser(name, help=help_text)
        command.add_argument("directory", type=Path)
        if name == "score":
            command.add_argument("predictions", type=Path)
    args = parser.parse_args()
    directory = args.directory
    try:
        if args.action == "generate":
            generate(directory)
            report = evaluate(directory)
            (directory / "results.json").write_bytes((_render(report) + "\n").encode())
            print(f"Wrote {len(report['observations'])} cases to {directory}")
        elif args.action == "evaluate":
            print(_render(evaluate(directory)))
        elif args.action == "predict":
            for row in predict(directory):
                print(json.dumps(row, sort_keys=True))
        else:
            print(_render(score(directory, args.predictions)))
    except (ValueError, KeyError, TypeError, OSError, BadZipFile) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
