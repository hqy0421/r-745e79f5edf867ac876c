"""Relocate captions and markers through an editorial cut decision."""

from dataclasses import dataclass, replace

from ..model.project import Loss
from ..timing.timeline import Shot, Timeline, integer, label


@dataclass(frozen=True)
class Proposal:
    base: object
    project: object
    inherited_frames: int

    def accept(self, current):
        if current != self.base:
            raise ValueError("project changed after preview; load the cut decision again")
        return self.project


def preview(project, decision):
    if decision["base_version"] != project.version:
        raise ValueError("cut decision is for another project version")
    version = label(decision["version"], "new version")
    if version == project.version:
        raise ValueError("cut decision needs a distinct version")
    old = project.timeline
    links = {}
    shots = []
    frame_count = 0
    for entry in decision["shots"]:
        shot = Shot.from_dict(entry)
        previous = entry.get("retain")
        if previous is not None:
            old_start = old.shot_start(previous["shot"])
            offset = integer(previous["offset"], "retain offset")
            first = old.frames[old_start]
            length = len(shot.durations)
            if (offset + length > len(first.shot.durations)
                    or shot.media != first.shot.media
                    or shot.source_start != first.shot.source_start + offset):
                raise ValueError(f"{shot.id}: retained source mismatches the old shot range")
            for delta in range(length):
                source_index = old_start + offset + delta
                if source_index in links:
                    raise ValueError("a retained old frame may be used only once")
                links[source_index] = frame_count + delta
        shots.append(shot)
        frame_count += len(shot.durations)
    timeline = Timeline(old.clock, old.media, tuple(shots))
    output = []
    losses = list(project.losses)
    reserved = {cue.id for cue in project.cues}
    for cue in project.cues:
        segments = []
        removed = []
        last_source = None
        for source in range(cue.start, cue.end):
            if source not in links:
                removed.append(source)
                continue
            target = links[source]
            if segments and last_source == source - 1 and segments[-1][-1] + 1 == target:
                segments[-1].append(target)
            else:
                segments.append([target])
            last_source = source
        if removed:
            losses.append(Loss("cue", cue.id, project.version, tuple(removed)))
        if len(segments) == 1:
            start, end = segments[0][0], segments[0][-1] + 1
            output.append(replace(cue, start=start, end=end))
        elif segments:
            for index, segment in enumerate(segments, 1):
                child = f"{cue.id}~{index}"
                while child in reserved:
                    child += "~"
                reserved.add(child)
                output.append(replace(cue, id=child, parent=cue.id,
                                      start=segment[0], end=segment[-1] + 1))
    markers = []
    for marker in project.markers:
        if marker.frame in links:
            markers.append(replace(marker, frame=links[marker.frame]))
        else:
            losses.append(Loss("marker", marker.id, project.version, (marker.frame,)))
    revised = replace(project, version=version, timeline=timeline, cues=tuple(output),
                      markers=tuple(markers), losses=tuple(losses))
    return Proposal(project, revised, len(links))
