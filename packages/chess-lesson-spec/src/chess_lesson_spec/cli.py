from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import cast

from chess_lesson_spec.conformance import PROFILES, Profile, RendererLoadError, run_conformance
from chess_lesson_spec.validation import check_lesson


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Check LessonSpec lessons and run the conformance cases against a renderer."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    run_parser = subparsers.add_parser(
        "run", help="Run every published conformance case for one profile."
    )
    run_parser.add_argument(
        "--renderer",
        required=True,
        type=Path,
        help="Directory containing a renderer.py adapter.",
    )
    run_parser.add_argument(
        "--profile",
        required=True,
        choices=PROFILES,
        help="The conformance profile the renderer claims (SPEC.md section 8).",
    )
    check_parser = subparsers.add_parser(
        "check", help="Check lesson files with the reference validator."
    )
    check_parser.add_argument("lessons", nargs="+", type=Path, help="LessonSpec JSON files.")
    arguments = parser.parse_args()

    if arguments.command == "run":
        try:
            report = run_conformance(arguments.renderer, cast(Profile, arguments.profile))
        except RendererLoadError as error:
            parser.error(str(error))
        for failure in report.failures:
            print(f"FAIL {failure.case} (step {failure.step}): {failure.message}")
        print(report.summary())
        sys.exit(0 if report.passed else 1)

    refused = False
    for path in arguments.lessons:
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            print(f"{path}: refused: malformed: {error}")
            refused = True
            continue
        problems = check_lesson(document)
        if not problems:
            print(f"{path}: valid (schema_version {document['schema_version']})")
            continue
        refused = True
        for problem in problems:
            where = problem.location or "lesson"
            print(f"{path}: refused: {problem.code} at {where}: {problem.message}")
    sys.exit(1 if refused else 0)
