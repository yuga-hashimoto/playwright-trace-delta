"""Local comparison of Playwright Test action streams."""
import argparse
import json
import math
import unicodedata
import zlib
from dataclasses import asdict, dataclass
from difflib import SequenceMatcher
from pathlib import Path
from zipfile import BadZipFile, ZipFile

MAX_ARCHIVE = 512 * 1024 * 1024
MAX_MEMBER = 32 * 1024 * 1024
MAX_LINE = 1024 * 1024
MAX_STEPS = 2000


class TraceError(ValueError):
    """Unreadable or unexpected trace format."""


@dataclass(frozen=True)
class Step:
    index: int
    category: str
    title: str
    outcome: str
    duration_ms: float | None

    @property
    def key(self):
        return self.category, self.title


def number(value):
    if type(value) in (int, float) and 0 <= value <= 10**15:
        return float(value)
    return None


def read_trace(path):
    if path.stat().st_size > MAX_ARCHIVE:
        raise TraceError("archive exceeds 512 MiB")
    starts, ends = {}, {}
    with ZipFile(path) as archive:
        members = [entry for entry in archive.infolist() if entry.filename == "test.trace"]
        if len(members) != 1:
            raise TraceError("expected one test.trace member (take a Playwright Test trace.zip)")
        if members[0].file_size > MAX_MEMBER:
            raise TraceError("test.trace exceeds 32 MiB")
        with archive.open(members[0]) as stream:
            total = 0
            line_no = 0
            while line := stream.readline(MAX_LINE + 1):
                line_no += 1
                total += len(line)
                if len(line) > MAX_LINE or total > MAX_MEMBER:
                    raise TraceError("test.trace exceeds the line or stream size limit")
                if not line.strip():
                    continue
                try:
                    item = json.loads(line)
                except (ValueError, RecursionError) as exc:
                    raise TraceError(f"invalid JSON on line {line_no}") from exc
                if not isinstance(item, dict):
                    raise TraceError(f"expected an event object on line {line_no}")
                event = item.get("type")
                if event not in ("before", "after"):
                    continue
                call_id = item.get("callId")
                if not isinstance(call_id, str) or not call_id or len(call_id) > 256:
                    raise TraceError(f"invalid call ID on line {line_no}")
                if event == "before":
                    if call_id in starts or len(starts) >= MAX_STEPS:
                        raise TraceError("duplicate start or over 2,000 test steps")
                    title, category = item.get("title"), item.get("method")
                    if not isinstance(title, str) or not title or not isinstance(category, str):
                        raise TraceError(f"unsupported test step schema on line {line_no}")
                    if len(title) > 4096 or len(category) > 128:
                        raise TraceError(f"test step label exceeds size limit on line {line_no}")
                    starts[call_id] = (category, title, number(item.get("startTime")))
                else:
                    if call_id in ends or len(ends) >= MAX_STEPS:
                        raise TraceError("duplicate completion or over 2,000 test steps")
                    ends[call_id] = (
                        number(item.get("endTime")), item.get("error") is not None
                    )
    if not starts:
        raise TraceError("no test steps found")
    if ends.keys() - starts.keys():
        raise TraceError("completion event without a matching start")
    steps = []
    for index, (call_id, (category, title, start)) in enumerate(starts.items(), 1):
        if call_id not in ends:
            steps.append(Step(index, category, title, "incomplete", None))
            continue
        end, failed = ends[call_id]
        duration = end - start if end is not None and start is not None and end >= start else None
        steps.append(Step(index, category, title, "failed" if failed else "passed",
                          round(duration, 3) if duration is not None else None))
    return steps


def compare(base, target, min_ms, min_ratio):
    rows = []

    def emit(kind, before, after, delta=None):
        rows.append({"kind": kind, "before": asdict(before) if before else None,
                     "after": asdict(after) if after else None, "delta_ms": delta})

    align = SequenceMatcher(None, [s.key for s in base], [s.key for s in target], autojunk=False)
    for op, a1, a2, b1, b2 in align.get_opcodes():
        if op != "equal":
            for step in base[a1:a2]:
                emit("removed", step, None)
            for step in target[b1:b2]:
                emit("added", None, step)
            continue
        for a, b in zip(base[a1:a2], target[b1:b2]):
            if a.outcome != b.outcome:
                emit("outcome", a, b)
            elif a.duration_ms is not None and b.duration_ms is not None:
                delta = round(b.duration_ms - a.duration_ms, 3)
                enough_relative = not a.duration_ms or abs(delta) >= a.duration_ms * min_ratio
                if delta and abs(delta) >= min_ms and enough_relative:
                    emit("duration", a, b, delta)
    return {"schema_version": 1, "baseline_steps": len(base), "candidate_steps": len(target),
            "changes": rows}


def safe_text(label):
    cleaned = "".join(" " if c.isspace() else
                      "?" if unicodedata.category(c).startswith("C") else c for c in label)
    return cleaned if len(cleaned) <= 120 else cleaned[:117] + "..."


def show(report):
    rows = report["changes"]
    print(f'Trace Delta | {report["baseline_steps"]} -> {report["candidate_steps"]} steps')
    if not rows:
        print("No observable step changes at these thresholds.")
        return
    print(f"{len(rows)} change(s), in aligned start order:")
    for row in rows[:20]:
        a, b = row["before"], row["after"]
        label = safe_text((a or b)["title"])
        kind = row["kind"]
        marker = {"outcome": "!", "duration": "~", "added": "+", "removed": "-"}[kind]
        before = a["index"] if a else "-"
        after = b["index"] if b else "-"
        detail = {"added": (b or {}).get("outcome"), "removed": (a or {}).get("outcome")}.get(kind)
        if kind == "outcome":
            detail = f'{a["outcome"]} -> {b["outcome"]}'
        if kind == "duration":
            detail = f'{row["delta_ms"]:+.0f} ms ({a["duration_ms"]:.0f} -> {b["duration_ms"]:.0f} ms)'
        print(f"{marker} [{before}:{after}] {label}  {detail}")
    if len(rows) > 20:
        print("Showing first 20 changes. Use --json for all changes.")


def threshold(value):
    try:
        result = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("expected a number") from exc
    if not math.isfinite(result) or result < 0:
        raise argparse.ArgumentTypeError("expected a non-negative finite number")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(prog="trace-delta", description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--min-ms", type=threshold, default=250,
                        help="minimum timing delta in ms (default 250)")
    parser.add_argument("--min-pct", type=threshold, default=50,
                        help="minimum timing delta as percentage of baseline (default 50)")
    parser.add_argument("--json", action="store_true", help="emit all changes as JSON")
    args = parser.parse_args(argv)
    traces = []
    for label, file in (("baseline", args.baseline), ("candidate", args.candidate)):
        try:
            traces.append(read_trace(file))
        except TraceError as exc:
            parser.exit(2, f"trace-delta: {label}: {exc}\n")
        except (OSError, BadZipFile, RuntimeError, NotImplementedError, ValueError, zlib.error,
                EOFError):
            parser.exit(2, f"trace-delta: {label}: cannot read trace archive\n")
    report = compare(*traces, args.min_ms, args.min_pct / 100)
    if args.json:
        print(json.dumps(report, ensure_ascii=True, indent=2, allow_nan=False))
    else:
        show(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
