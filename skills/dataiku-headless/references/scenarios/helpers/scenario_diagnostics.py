#!/usr/bin/env python3
# Copyright 2026 Dataiku SAS
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""scenario diagnostics dissection · in: <scenario-diagnostics.zip> [--json] [--top N] → out: stdout report · deps: stdlib only

Reads a Dataiku scenario diagnostics archive in memory, without extracting it:
ignores localconfig.zip files, decompresses *.gz logs and nested archives, then
parses Compute Resource Usage (CRU) completion records to rank the processes
and activities behind step duration, CPU time and peak resident memory.

Usage:
    python scenario_diagnostics.py DIAGNOSTICS.zip [--json] [--top N]
"""

from __future__ import annotations

import argparse
import gzip
import io
import json
import os
import sys
import zipfile
from typing import Any

DEFAULT_MAX_TOTAL_BYTES = 1024 * 1024 * 1024
MAX_JSON_METADATA_BYTES = 64 * 1024
MAX_ENTRIES = 2000
MAX_NESTED_ZIP_DEPTH = 2
MAX_LINE_CHARS = 1024 * 1024

IGNORED_BASENAMES = {"localconfig.zip", ".ds_store"}
IGNORED_DIRS = {"__macosx"}
TEXT_EXTENSIONS = {
    ".log",
    ".txt",
    ".out",
    ".err",
    ".json",
    ".jsonl",
    ".csv",
    ".truncated",
}
METADATA_BASENAMES = {"run.json", "run-summary.json"}
CRU_PROCESS_KEYS = (
    "localProcess",
    "singleK8SJob",
    "sparkK8SJob",
    "sqlConnection",
    "sqlQuery",
)


def _read_limited(zf: zipfile.ZipFile, info: zipfile.ZipInfo, limit: int) -> bytes:
    """Read at most limit uncompressed bytes from an archive entry."""
    with zf.open(info) as handle:
        return handle.read(limit)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _clean_str(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _normalize_keys(value: Any) -> Any:
    """Strip surrounding whitespace from dict keys; Dataiku logs emit some."""
    if isinstance(value, dict):
        return {str(k).strip(): _normalize_keys(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_normalize_keys(v) for v in value]
    return value


def _extract_json(line: str) -> dict | None:
    start = line.find("{")
    end = line.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        parsed = json.loads(line[start : end + 1])
    except (json.JSONDecodeError, ValueError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _cru_payload(obj: dict, line: str) -> dict | None:
    """Return the CRU payload of a completion record, or None."""
    obj = _normalize_keys(obj)
    msg_type = _clean_str(obj.get("msgType")).lower()
    if msg_type == "compute-resource-usage-complete":
        payload = obj.get("computeResourceUsage")
        return payload if isinstance(payload, dict) else None
    if not isinstance(obj.get("context"), dict):
        return None
    if not any(key in obj for key in CRU_PROCESS_KEYS):
        return None
    # Log-file lines carry the event in prose; only count completion reports.
    if "completion of cru" in line.lower() or obj.get("endTime") is not None:
        return obj
    return None


def _metric(detail: dict | None, field: str) -> float | None:
    if not isinstance(detail, dict):
        return None
    value = detail.get(field)
    return value if _is_number(value) else None


def _cpu_total_ms(detail: dict | None) -> float | None:
    total = _metric(detail, "cpuTotalMS")
    if total is not None:
        return total
    user = _metric(detail, "cpuUserTimeMS")
    system = _metric(detail, "cpuSystemTimeMS")
    if user is not None or system is not None:
        return (user or 0) + (system or 0)
    return None


def _peak_rss(detail: dict | None) -> tuple[float | None, str | None]:
    for field in ("vmRSSPeakMB", "vmHWMMB", "vmRSSMB"):
        value = _metric(detail, field)
        if value is not None:
            return value, field
    return None, None


def _build_record(payload: dict, source: str) -> tuple[str, dict]:
    payload = _normalize_keys(payload)
    context = payload.get("context") if isinstance(payload.get("context"), dict) else {}
    kind = _clean_str(payload.get("type")).upper()
    detail: dict | None = None
    if not kind:
        for key in CRU_PROCESS_KEYS:
            if isinstance(payload.get(key), dict):
                kind = key.upper()
                detail = payload[key]
                break
    else:
        for key in CRU_PROCESS_KEYS:
            if isinstance(payload.get(key), dict):
                detail = payload[key]
                break
    if kind == "LOCAL_PROCESS" and detail is None:
        detail = (
            payload.get("localProcess")
            if isinstance(payload.get("localProcess"), dict)
            else None
        )

    start = payload.get("startTime") if _is_number(payload.get("startTime")) else None
    end = payload.get("endTime") if _is_number(payload.get("endTime")) else None
    duration = (
        end - start if start is not None and end is not None and end >= start else None
    )
    peak_rss, peak_field = _peak_rss(detail)

    command = _clean_str(detail.get("commandName")) if isinstance(detail, dict) else ""
    recipe_type = _clean_str(context.get("recipeType"))
    is_python = (
        "python" in command.lower().rsplit("/", 1)[-1]
        or recipe_type.lower() == "python"
    )

    record = {
        "source": source,
        "kind": kind or None,
        "context_type": _clean_str(context.get("type")) or None,
        "project_key": _clean_str(context.get("projectKey")) or None,
        "job_id": _clean_str(context.get("jobId")) or None,
        "activity_id": _clean_str(context.get("activityId")) or None,
        "activity_type": _clean_str(context.get("activityType")) or None,
        "recipe_name": _clean_str(context.get("recipeName")) or None,
        "recipe_type": recipe_type or None,
        "auth_identifier": _clean_str(context.get("authIdentifier")) or None,
        "command": command or None,
        "pid": detail.get("pid")
        if isinstance(detail, dict) and _is_number(detail.get("pid"))
        else None,
        "start_time_ms": start,
        "end_time_ms": end,
        "duration_ms": duration,
        "cpu_total_ms": _cpu_total_ms(detail),
        "peak_rss_mb": peak_rss,
        "peak_rss_field": peak_field,
        "is_python": is_python,
    }
    record_id = _clean_str(payload.get("id"))
    if not record_id:
        record_id = "|".join(
            str(part)
            for part in (
                record["job_id"],
                record["activity_id"],
                record["start_time_ms"],
                record["pid"],
                record["command"],
            )
        )
    return record_id, record


def _parse_cru_lines(text: str, source: str, records: dict[str, dict]) -> int:
    """Parse completion records from one text blob; return malformed candidates."""
    malformed = 0
    for line in text.splitlines():
        if len(line) > MAX_LINE_CHARS or "{" not in line:
            continue
        lowered = line.lower()
        if (
            "cru" not in lowered
            and "compute-resource-usage" not in lowered
            and "computeresourceusage" not in lowered
        ):
            continue
        obj = _extract_json(line)
        if obj is None:
            if (
                "completion of cru" in lowered
                or "compute-resource-usage-complete" in lowered
            ):
                malformed += 1
            continue
        payload = _cru_payload(obj, line)
        if payload is None:
            continue
        record_id, record = _build_record(payload, source)
        records.setdefault(record_id, record)
    return malformed


class _Walker:
    def __init__(self, max_total_bytes: int):
        self.max_total_bytes = max_total_bytes
        self.used_bytes = 0
        self.truncated = False
        self.entries: list[dict] = []
        self.ignored: list[dict] = []
        self.metadata: dict[str, Any] = {}
        self.records: dict[str, dict] = {}
        self.malformed = 0
        self.scanned_files = 0

    def _budget(self, size: int) -> int:
        remaining = self.max_total_bytes - self.used_bytes
        if size > remaining:
            self.truncated = True
            return max(remaining, 0)
        return size

    def _note(self, path: str, size: int, kind: str) -> None:
        if len(self.entries) < MAX_ENTRIES:
            self.entries.append({"path": path, "bytes": size, "kind": kind})

    def _ignore(self, path: str, reason: str) -> None:
        if len(self.ignored) < MAX_ENTRIES:
            self.ignored.append({"path": path, "reason": reason})

    def _consume(self, path: str, text: str) -> None:
        self.scanned_files += 1
        basename = path.rsplit("/", 1)[-1].rsplit("!", 1)[-1]
        if basename in METADATA_BASENAMES and len(text) <= MAX_JSON_METADATA_BYTES:
            try:
                self.metadata[path] = json.loads(text)
            except (json.JSONDecodeError, ValueError):
                pass
        self.malformed += _parse_cru_lines(text, path, self.records)

    def _scan_bytes(self, path: str, raw: bytes) -> None:
        self.used_bytes += len(raw)
        self._consume(path, raw.decode("utf-8", "replace"))

    def walk_zip(self, zf: zipfile.ZipFile, prefix: str, depth: int) -> None:
        for info in zf.infolist():
            if info.is_dir():
                continue
            name = info.filename
            path = f"{prefix}!/{name}" if prefix else name
            lower = name.lower()
            basename = lower.rsplit("/", 1)[-1]
            parts = {part.lower() for part in name.split("/")[:-1]}
            if basename in IGNORED_BASENAMES:
                self._ignore(
                    path,
                    "configuration copy"
                    if basename == "localconfig.zip"
                    else "os metadata",
                )
                continue
            if parts & IGNORED_DIRS:
                self._ignore(path, "os metadata")
                continue
            if lower.endswith(".zip"):
                if depth >= MAX_NESTED_ZIP_DEPTH:
                    self._ignore(path, "nested archive depth limit")
                    self._note(path, info.file_size, "ignored")
                    continue
                size = self._budget(info.file_size)
                if size <= 0:
                    self._ignore(path, "byte budget exhausted")
                    continue
                try:
                    raw = _read_limited(zf, info, size)
                    nested = zipfile.ZipFile(io.BytesIO(raw))
                except (zipfile.BadZipFile, OSError, EOFError, RuntimeError):
                    self._ignore(path, "unreadable nested archive")
                    continue
                self._note(path, info.file_size, "nested_zip")
                self.walk_zip(nested, path, depth + 1)
                continue
            extension = "." + lower.rsplit(".", 1)[-1] if "." in basename else ""
            if lower.endswith(".gz"):
                self._note(path, info.file_size, "gzip_log")
                remaining = self.max_total_bytes - self.used_bytes
                if remaining <= 0:
                    self._ignore(path, "byte budget exhausted")
                    continue
                try:
                    compressed = _read_limited(zf, info, info.file_size)
                    with gzip.GzipFile(fileobj=io.BytesIO(compressed)) as gz:
                        raw = gz.read(remaining + 1)
                except (OSError, EOFError, RuntimeError, zipfile.BadZipFile):
                    self._ignore(path, "unreadable gzip")
                    continue
                if len(raw) > remaining:
                    raw = raw[:remaining]
                    self.truncated = True
                    self._ignore(path, "decompressed size capped")
                self._scan_bytes(path, raw)
                continue
            if extension and extension not in TEXT_EXTENSIONS:
                self._note(path, info.file_size, "other")
                continue
            self._note(path, info.file_size, "text")
            size = self._budget(info.file_size)
            if size <= 0:
                self._ignore(path, "byte budget exhausted")
                continue
            try:
                raw = _read_limited(zf, info, size + 1)
            except (zipfile.BadZipFile, OSError, RuntimeError):
                self._ignore(path, "unreadable entry")
                continue
            if len(raw) > size:
                raw = raw[:size]
                self.truncated = True
            self._scan_bytes(path, raw)


def _step_of(path: str) -> str:
    outer = path.split("!/", 1)[0]
    return outer.split("/", 1)[0] if "/" in outer else "(root)"


def _sort_desc(values: list[dict], field: str) -> list[dict]:
    return sorted(
        values,
        key=lambda item: (item.get(field) is not None, item.get(field) or 0),
        reverse=True,
    )


def _activity_label(
    job_id: str | None, activity_id: str | None, recipe_name: str | None
) -> str:
    parts = [part for part in (job_id, activity_id or recipe_name) if part]
    return " / ".join(parts) if parts else "(unidentified)"


def _merge_process(summary: dict, process: dict) -> None:
    summary["processes"] += 1
    if process.get("is_python"):
        if "is_python" in summary:
            summary["is_python"] = True
        if "python_processes" in summary:
            summary["python_processes"] += 1
    if process.get("command") and "commands" in summary:
        if process["command"] not in summary["commands"]:
            summary["commands"].append(process["command"])
    if process.get("cpu_total_ms") is not None:
        summary["cpu_total_ms"] += process["cpu_total_ms"]
    if process.get("peak_rss_mb") is not None:
        summary["peak_rss_mb"] = max(
            summary["peak_rss_mb"] or 0, process["peak_rss_mb"]
        )
    start = process.get("start_time_ms")
    if start is not None:
        current = summary["start_time_ms"]
        summary["start_time_ms"] = start if current is None else min(current, start)
    end = process.get("end_time_ms")
    if end is not None:
        current = summary["end_time_ms"]
        summary["end_time_ms"] = end if current is None else max(current, end)


def _span_ms(summary: dict) -> float | None:
    start, end = summary["start_time_ms"], summary["end_time_ms"]
    if start is None or end is None or end < start:
        return None
    return end - start


def build_report(
    archive_path: str, max_total_bytes: int = DEFAULT_MAX_TOTAL_BYTES
) -> dict:
    archive_bytes = os.path.getsize(archive_path)
    walker = _Walker(max_total_bytes)
    with zipfile.ZipFile(archive_path) as zf:
        walker.walk_zip(zf, "", 0)

    processes = sorted(
        walker.records.values(),
        key=lambda rec: (
            rec.get("peak_rss_mb") is None,
            -(rec.get("peak_rss_mb") or 0),
            -(rec.get("cpu_total_ms") or 0),
        ),
    )
    for process in processes:
        process["step"] = _step_of(process["source"])

    activities: dict[str, dict] = {}
    for process in processes:
        key = "|".join(
            str(part)
            for part in (
                process.get("job_id"),
                process.get("activity_id"),
                process.get("recipe_name"),
                process.get("kind"),
            )
        )
        entry = activities.setdefault(
            key,
            {
                "label": _activity_label(
                    process.get("job_id"),
                    process.get("activity_id"),
                    process.get("recipe_name"),
                ),
                "job_id": process.get("job_id"),
                "activity_id": process.get("activity_id"),
                "recipe_name": process.get("recipe_name"),
                "recipe_type": process.get("recipe_type"),
                "activity_type": process.get("activity_type"),
                "kind": process.get("kind"),
                "steps": [],
                "processes": 0,
                "commands": [],
                "is_python": False,
                "cpu_total_ms": 0.0,
                "peak_rss_mb": None,
                "start_time_ms": None,
                "end_time_ms": None,
                "duration_ms": None,
            },
        )
        _merge_process(entry, process)
        if process["step"] not in entry["steps"]:
            entry["steps"].append(process["step"])
    for entry in activities.values():
        entry["duration_ms"] = _span_ms(entry)
    activity_list = list(activities.values())

    steps: dict[str, dict] = {}
    for process in processes:
        summary = steps.setdefault(
            process["step"],
            {
                "step": process["step"],
                "processes": 0,
                "python_processes": 0,
                "cpu_total_ms": 0.0,
                "peak_rss_mb": None,
                "start_time_ms": None,
                "end_time_ms": None,
                "span_ms": None,
            },
        )
        _merge_process(summary, process)
    for summary in steps.values():
        summary["span_ms"] = _span_ms(summary)

    by_rss = _sort_desc(activity_list, "peak_rss_mb")
    by_cpu = _sort_desc(activity_list, "cpu_total_ms")
    by_duration = _sort_desc(activity_list, "duration_ms")
    python = [entry for entry in activity_list if entry["is_python"]]

    return {
        "archive": {
            "path": archive_path,
            "bytes": archive_bytes,
            "scanned_files": walker.scanned_files,
            "process_records": len(processes),
            "truncated": walker.truncated,
            "malformed_cru_lines": walker.malformed,
        },
        "metadata": walker.metadata,
        "entries": walker.entries,
        "ignored": walker.ignored,
        "steps": sorted(steps.values(), key=lambda item: item["step"]),
        "activities": activity_list,
        "processes": processes,
        "rankings": {
            "peak_rss_mb": [entry["label"] for entry in by_rss],
            "cpu_total_ms": [entry["label"] for entry in by_cpu],
            "duration_ms": [entry["label"] for entry in by_duration],
            "python_peak_rss_mb": [
                entry["label"] for entry in _sort_desc(python, "peak_rss_mb")
            ],
            "python_cpu_total_ms": [
                entry["label"] for entry in _sort_desc(python, "cpu_total_ms")
            ],
            "python_duration_ms": [
                entry["label"] for entry in _sort_desc(python, "duration_ms")
            ],
        },
    }


def _seconds(ms: float | None) -> str:
    return "-" if ms is None else f"{ms / 1000:.1f}s"


def _mb(value: float | None) -> str:
    return "-" if value is None else f"{value:.0f}MB"


def _table(entries: list[dict], top: int) -> list[str]:
    lines = [
        f"  {'peak_rss':>9}  {'cpu':>8}  {'duration':>8}  "
        f"{'recipe (type)':<26}  {'job / activity':<28}  command"
    ]
    for entry in entries[:top]:
        recipe = f"{entry['recipe_name'] or '-'} ({entry['recipe_type'] or '-'})"
        lines.append(
            f"  {_mb(entry['peak_rss_mb']):>9}  {_seconds(entry['cpu_total_ms']):>8}  "
            f"{_seconds(entry['duration_ms']):>8}  {recipe:<26}  {entry['label']:<28}  "
            f"{', '.join(entry['commands'])[:60]}"
        )
    return lines


def render_text(report: dict, top: int) -> str:
    meta = report["archive"]
    lines = [
        f"# Scenario diagnostics: {meta['path']}",
        f"archive_bytes={meta['bytes']} scanned_files={meta['scanned_files']} "
        f"process_records={meta['process_records']} truncated={meta['truncated']} "
        f"malformed_cru_lines={meta['malformed_cru_lines']}",
        "",
        "## Run metadata",
    ]
    if report["metadata"]:
        for path, value in report["metadata"].items():
            audit = json.dumps(value, ensure_ascii=False)
            lines.append(f"  {path}: {audit[:2000]}")
    else:
        lines.append("  (no run.json or run-summary.json found)")
    lines += ["", "## Steps"]
    if report["steps"]:
        lines.append("  step            processes  python  peak_rss   cpu       span")
        for step in report["steps"]:
            lines.append(
                f"  {step['step']:<14}  {step['processes']:>9}  {step['python_processes']:>6}  "
                f"{_mb(step['peak_rss_mb']):>8}  {_seconds(step['cpu_total_ms']):>7}  {_seconds(step['span_ms']):>8}"
            )
    else:
        lines.append("  (no CRU completion records found)")
    lines += ["", "## Worst by peak RAM (vmRSSPeakMB)"] + _table(
        _sort_desc(report["activities"], "peak_rss_mb"), top
    )
    lines += ["", "## Worst by CPU time (cpuTotalMS)"] + _table(
        _sort_desc(report["activities"], "cpu_total_ms"), top
    )
    lines += ["", "## Worst by duration (CRU endTime - startTime)"] + _table(
        _sort_desc(report["activities"], "duration_ms"), top
    )
    python = [entry for entry in report["activities"] if entry["is_python"]]
    lines += ["", "## Python recipes by peak RAM"] + _table(
        _sort_desc(python, "peak_rss_mb"), top
    )
    lines += ["", "## Archive entries"]
    for entry in report["entries"]:
        lines.append(f"  {entry['bytes']:>10}  {entry['kind']:<13}  {entry['path']}")
    if report["ignored"]:
        lines += ["", "## Ignored entries"]
        for item in report["ignored"]:
            lines.append(f"  {item['reason']:<26}  {item['path']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Dissect a Dataiku scenario diagnostics archive and rank CRU process resource usage.",
    )
    parser.add_argument("archive", help="Path to the scenario diagnostics .zip file.")
    parser.add_argument(
        "--json", action="store_true", help="Emit the full structured report as JSON."
    )
    parser.add_argument(
        "--top", type=int, default=10, help="Rows per ranking table in the text report."
    )
    parser.add_argument(
        "--max-bytes",
        type=int,
        default=DEFAULT_MAX_TOTAL_BYTES,
        help="Cap on total decompressed bytes read from the archive.",
    )
    args = parser.parse_args(argv)
    if args.top < 1:
        parser.error("--top must be at least 1")
    if args.max_bytes < 1:
        parser.error("--max-bytes must be at least 1")
    try:
        report = build_report(args.archive, args.max_bytes)
    except FileNotFoundError:
        parser.error(f"archive not found: {args.archive}")
    except zipfile.BadZipFile:
        parser.error(f"not a readable zip archive: {args.archive}")
    except OSError as exc:
        parser.error(f"cannot read archive: {exc}")
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(render_text(report, args.top))
    return 0


if __name__ == "__main__":
    sys.exit(main())
