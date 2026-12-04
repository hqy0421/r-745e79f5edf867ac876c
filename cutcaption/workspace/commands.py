"""Run existing CutCaption review and delivery routines without a display."""

import argparse
from pathlib import Path
import sys

from ..model.project import load_project
from ..quality.checks import inspect
from ..quality.summary import summarize_tracks
from ..release.inspection import inspect_release
from ..release.package import publish, publish_dual
from ..release.tables import finding_report, save_csv, summary_report, text_csv


def languages(project, requested):
    chosen = tuple(dict.fromkeys(requested)) if requested else tuple(track.language for track in project.tracks)
    for language in chosen:
        project.track(language)
    return chosen


def make_parser():
    result = argparse.ArgumentParser(prog="python -m cutcaption")
    commands = result.add_subparsers(dest="command", required=True)
    for name, help_text in (
        ("findings", "write caption check results as CSV"),
        ("coverage", "write language coverage as CSV"),
        ("publish", "publish the selected tracks to a new folder"),
        ("publish-imsc", "publish paired WebVTT and IMSC files to a new folder"),
    ):
        command = commands.add_parser(name, help=help_text)
        command.add_argument("project", type=Path)
        command.add_argument("--language", action="append")
        if name in ("publish", "publish-imsc"):
            command.add_argument("destination", type=Path)
        else:
            command.add_argument("--out", type=Path)
    check = commands.add_parser("verify", help="verify a published delivery against its review evidence")
    check.add_argument("folder", type=Path)
    check.add_argument("--out", type=Path)
    return result


def emit(data, path):
    if path:
        save_csv(path, data)
    else:
        sys.stdout.write(data)


def verify_folder(folder, output):
    result = inspect_release(folder)
    rows = [(row.language, row.file, row.result, row.expected, row.observed, row.first, row.last)
            for row in result.tracks]
    rows.extend(("", name, "unlisted", "", "", "", "") for name in result.unlisted)
    columns = ("language", "file", "status", "expected_captions", "actual_captions", "first", "last")
    emit(text_csv(columns, rows), output)
    return 0 if result.valid else 1


def main(argv):
    args = make_parser().parse_args(argv)
    try:
        if args.command == "verify":
            return verify_folder(args.folder, args.out)
        project = load_project(args.project)
        chosen = languages(project, args.language)
        if args.command == "publish":
            publish(project, args.destination, chosen)
        elif args.command == "publish-imsc":
            publish_dual(project, args.destination, chosen)
        elif args.command == "coverage":
            tracks, _ = summarize_tracks(project, chosen)
            emit(summary_report(project, tracks), args.out)
        else:
            emit(finding_report(project, inspect(project, chosen)), args.out)
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        print(f"CutCaption: {error}", file=sys.stderr)
        return 2
    return 0
