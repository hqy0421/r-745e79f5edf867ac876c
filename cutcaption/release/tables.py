"""CSV reports from the editable cut."""

import csv
from io import StringIO
from pathlib import Path
from tempfile import NamedTemporaryFile


def literal(value):
    if value is None:
        return ""
    if isinstance(value, str) and value.lstrip("\ufeff \t\n\r").startswith(("=", "-", "+", "@")):
        return "'" + value
    return value


def text_csv(columns, records):
    buffer = StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(columns)
    for record in records:
        writer.writerow(tuple(map(literal, record)))
    return buffer.getvalue()


def save_csv(path, table):
    target = Path(path)
    staged = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8-sig", newline="", dir=target.parent,
                                prefix=".cutcaption-", suffix=".csv", delete=False) as stream:
            staged = Path(stream.name)
            stream.write(table)
        staged.replace(target)
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)


def caption_search_report(project, hits):
    columns = ("cut", "caption", "language", "speaker", "start_frame", "end_frame", "start_tick",
               "end_tick", "characters_per_second", "widest_line", "shots", "text")
    rows = ((project.version, hit.cue.id, hit.cue.language, hit.speaker, hit.cue.start, hit.cue.end,
             hit.start_tick, hit.end_tick, round(hit.speed, 2), hit.width, ", ".join(hit.shots), hit.cue.text)
            for hit in hits)
    return text_csv(columns, rows)


def timeline_report(project, shots):
    columns = ("cut", "shot", "source", "title", "start_frame", "end_frame", "source_start", "source_end",
               "start_tick", "end_tick", "captions", "markers")
    rows = ((project.version, row.id, row.medium, row.title, row.start, row.stop, row.source_start,
             row.source_stop, row.first_tick, row.through_tick, row.captions, row.markers) for row in shots)
    return text_csv(columns, rows)


def finding_report(project, findings):
    rows = ((project.version, row.language, row.cue, row.rule, row.frame,
             project.timeline.tick(row.frame), row.related, row.detail) for row in findings)
    return text_csv(("cut", "language", "caption", "check", "frame", "tick", "related", "detail"), rows)


def summary_report(project, reports):
    columns = ("cut", "language", "captions", "characters", "occupied_ticks", "empty_ticks",
               "longest_gap_ticks", "weighted_cps", "findings")
    rows = ((project.version, row.language, row.captions, row.characters, row.occupied_ticks, row.empty_ticks,
             row.longest_gap_ticks, round(float(row.weighted_cps), 2),
             ", ".join(f"{kind}={count}" for kind, count in row.finding_counts)) for row in reports)
    return text_csv(columns, rows)
