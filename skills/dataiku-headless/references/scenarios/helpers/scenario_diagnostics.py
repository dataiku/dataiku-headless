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
import io
import json
import os
import re
import sys
import zipfile
import zlib
from typing import Any

DEFAULT_MAX_TOTAL_BYTES = 1024 * 1024 * 1024
MAX_JSON_METADATA_BYTES = 64 * 1024
MAX_ENTRIES = 2000
MAX_NESTED_ZIP_DEPTH = 2
MAX_LINE_CHARS = 1024 * 1024
READ_CHUNK_BYTES = 64 * 1024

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
# Canonical kind names: https://doc.dataiku.com/dss/latest/operations/compute-resource-usage-reporting.html
CRU_PROCESS_KINDS = {
    "localProcess": "LOCAL_PROCESS",
    "singleK8SJob": "SINGLE_K8S_JOB",
    "sparkK8SJob": "SPARK_K8S_JOB",
    "sqlConnection": "SQL_CONNECTION",
    "sqlQuery": "SQL_QUERY",
}


def _read_limited(zf: zipfile.ZipFile, info: zipfile.ZipInfo, limit: int) -> bytes:
    """Read at most limit uncompressed bytes from an archive entry."""
    if limit <= 0:
        return b""
    with zf.open(info) as handle:
        chunks = bytearray()
        while len(chunks) < limit:
            chunk = handle.read(min(READ_CHUNK_BYTES, limit - len(chunks)))
            if not chunk:
                break
            chunks.extend(chunk)
        return bytes(chunks)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _clean_str(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _normalize_keys(value: Any, depth: int = 0) -> Any:
    """Strip key whitespace; bound recursion for untrusted log records."""
    if depth > 128:
        raise RecursionError("CRU record nesting exceeds 128 levels")
    if isinstance(value, dict):
        return {str(k).strip(): _normalize_keys(v, depth + 1) for k, v in value.items()}
    if isinstance(value, list):
        return [_normalize_keys(v, depth + 1) for v in value]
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
    if msg_type in {"compute-resource-usage-start", "compute-resource-usage-update"}:
        return None
    if re.search(r"reporting (?:start|update) of cru\b", line.split("{", 1)[0], re.I):
        return None
    if not isinstance(obj.get("context"), dict):
        return None
    if not any(key in obj for key in CRU_PROCESS_KINDS):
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
    for user_field, system_field, child_user_field, child_system_field in (
        ("userTimeMS", "systemTimeMS", "cuserTimeMS", "csystemTimeMS"),
        (
            "cpuUserTimeMS",
            "cpuSystemTimeMS",
            "cpuChildrenUserTimeMS",
            "cpuChildrenSystemTimeMS",
        ),
    ):
        user = _metric(detail, user_field)
        system = _metric(detail, system_field)
        if user is not None and system is not None:
            child_user = _metric(detail, child_user_field)
            child_system = _metric(detail, child_system_field)
            if child_user is None and child_system is None:
                return user + system
            if child_user is not None and child_system is not None:
                return user + system + child_user + child_system
            return None
    return None


RSS_FIELDS = ("vmRSSPeakMB", "vmHWMMB", "vmRSSMB")


def _peak_rss(detail: dict | None) -> tuple[float | None, str | None]:
    for field in RSS_FIELDS:
        value = _metric(detail, field)
        if value is not None:
            return value, field
    return None, None


def _duration_ms(start: float | None, end: float | None) -> float | None:
    return (
        end - start if start is not None and end is not None and end >= start else None
    )


def _is_python(command: str, recipe_type: str) -> bool:
    if recipe_type:
        return recipe_type.lower() in {"python", "pyspark", "cpython"}
    return "python" in command.lower().rsplit("/", 1)[-1]


def _build_record(payload: dict, source: str) -> tuple[tuple, dict]:
    payload = _normalize_keys(payload)
    context = payload.get("context") if isinstance(payload.get("context"), dict) else {}
    kind = _clean_str(payload.get("type")).upper()
    detail: dict | None = None
    for key, canonical_kind in CRU_PROCESS_KINDS.items():
        if isinstance(payload.get(key), dict):
            detail = payload[key]
            kind = kind or canonical_kind
            break

    start = payload.get("startTime") if _is_number(payload.get("startTime")) else None
    end = payload.get("endTime") if _is_number(payload.get("endTime")) else None
    peak_rss, peak_field = _peak_rss(detail)

    command = _clean_str(detail.get("commandName")) if isinstance(detail, dict) else ""
    recipe_type = _clean_str(context.get("recipeType"))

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
        "command": command or None,
        "pid": detail.get("pid")
        if isinstance(detail, dict) and _is_number(detail.get("pid"))
        else None,
        "start_time_ms": start,
        "end_time_ms": end,
        "duration_ms": _duration_ms(start, end),
        "cpu_total_ms": _cpu_total_ms(detail),
        "peak_rss_mb": peak_rss,
        "peak_rss_field": peak_field,
        "is_python": _is_python(command, recipe_type),
    }
    record_id = _clean_str(payload.get("id"))
    if record_id:
        identity = ("id", record_id)
    else:
        # A PID and start time identify a process even when a log copy omits
        # the optional command. Retain the command discriminator otherwise.
        command_key = (
            None
            if record["pid"] is not None and record["start_time_ms"] is not None
            else record["command"]
        )
        # Distinguish resource kinds even when their process attributes are absent.
        identity = (
            "fallback",
            record["kind"],
            record["project_key"],
            record["job_id"],
            record["activity_id"],
            record["start_time_ms"],
            record["pid"],
            command_key,
        )
    return identity, record


def _merge_duplicate(previous: dict, record: dict) -> dict:
    """Keep step provenance, supplementing missing values from the same CRU."""
    preferred, fallback = previous, record
    if (
        _step_of(record["source"]) != "(root)"
        and _step_of(previous["source"]) == "(root)"
    ):
        preferred, fallback = record, previous
    merged = {
        key: value if value is not None else fallback[key]
        for key, value in preferred.items()
    }
    # A true peak is more meaningful than an instantaneous RSS fallback, regardless
    # of which copy supplies the preferred step provenance.
    preferred_rss = preferred["peak_rss_field"]
    fallback_rss = fallback["peak_rss_field"]
    if fallback_rss is not None and (
        preferred_rss is None
        or RSS_FIELDS.index(fallback_rss) < RSS_FIELDS.index(preferred_rss)
    ):
        merged["peak_rss_mb"] = fallback["peak_rss_mb"]
        merged["peak_rss_field"] = fallback_rss
    # Duration and classification derive from the chosen component fields.
    merged["duration_ms"] = _duration_ms(merged["start_time_ms"], merged["end_time_ms"])
    merged["is_python"] = _is_python(
        merged["command"] or "", merged["recipe_type"] or ""
    )
    return merged


def _parse_cru_lines(
    text: str, source: str, records: dict[tuple, dict]
) -> tuple[int, int]:
    """Parse completions; return counts of malformed and oversized candidates."""
    malformed = oversized = 0
    for line in text.splitlines():
        if "{" not in line:
            continue
        lowered = line.lower()
        if (
            "cru" not in lowered
            and "compute-resource-usage" not in lowered
            and "computeresourceusage" not in lowered
        ):
            continue
        if len(line) > MAX_LINE_CHARS:
            oversized += 1
            continue
        try:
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
        except RecursionError:
            # A deeply nested candidate can defeat the JSON decoder or key
            # normalization well below the line/byte limits. Preserve later records.
            malformed += 1
            continue
        previous = records.get(record_id)
        records[record_id] = (
            record if previous is None else _merge_duplicate(previous, record)
        )
    return malformed, oversized


class _Walker:
    def __init__(self, max_total_bytes: int):
        self.max_total_bytes = max(max_total_bytes, 0)
        self.used_bytes = 0
        self.truncated = False
        self.entries: list[dict] = []
        self.ignored: list[dict] = []
        self.skipped_diagnostic_entries = 0
        self.metadata: dict[str, Any] = {}
        self.records: dict[tuple, dict] = {}
        self.malformed = 0
        self.oversized = 0
        self.scanned_files = 0

    def _skip_for_budget(self, path: str) -> None:
        self.truncated = True
        self._ignore(path, "byte budget exhausted")

    def _note(self, path: str, size: int, kind: str) -> None:
        if len(self.entries) < MAX_ENTRIES:
            self.entries.append({"path": path, "bytes": size, "kind": kind})

    def _ignore(self, path: str, reason: str) -> None:
        if reason not in {"configuration copy", "os metadata"}:
            self.skipped_diagnostic_entries += 1
        if len(self.ignored) < MAX_ENTRIES:
            self.ignored.append({"path": path, "reason": reason})

    def _consume(self, path: str, text: str) -> None:
        self.scanned_files += 1
        basename = path.rsplit("/", 1)[-1].rsplit("!", 1)[-1]
        if basename in METADATA_BASENAMES and len(text) <= MAX_JSON_METADATA_BYTES:
            try:
                parsed = json.loads(text)
                if isinstance(parsed, dict):
                    self.metadata[path] = {
                        field: parsed[field]
                        for field in ("scenarioId", "triggerType")
                        if isinstance(parsed.get(field), str)
                    }
                    steps = parsed.get("steps")
                    if isinstance(steps, list) and all(
                        isinstance(step, str) for step in steps
                    ):
                        self.metadata[path]["steps"] = steps
            except RecursionError:
                self._ignore(path, "metadata nesting exceeds decoder limit")
            except (json.JSONDecodeError, ValueError):
                pass
        malformed, oversized = _parse_cru_lines(text, path, self.records)
        self.malformed += malformed
        self.oversized += oversized

    def _scan_bytes(self, path: str, raw: bytes) -> None:
        self.used_bytes += len(raw)
        self._consume(path, raw.decode("utf-8", "replace"))

    def _walk_gzip(self, zf: zipfile.ZipFile, info: zipfile.ZipInfo, path: str) -> None:
        """Bound both gzip input read from the ZIP and its inflated output."""
        remaining = self.max_total_bytes - self.used_bytes
        if remaining <= info.file_size:
            self._skip_for_budget(path)
            return
        output_limit = remaining - info.file_size
        raw = bytearray()
        consumed = 0
        pending = b""
        decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
        member_finished = False
        try:
            with zf.open(info) as handle:
                while True:
                    if not pending:
                        if consumed >= info.file_size:
                            if not member_finished:
                                raise EOFError("incomplete gzip member")
                            break
                        amount = min(READ_CHUNK_BYTES, info.file_size - consumed)
                        try:
                            pending = handle.read(amount)
                        except (
                            OSError,
                            EOFError,
                            RuntimeError,
                            zipfile.BadZipFile,
                            zlib.error,
                        ):
                            # Conservatively account for the requested bytes on a failed read.
                            self.used_bytes += amount
                            raise
                        self.used_bytes += len(pending)
                        consumed += len(pending)
                        if not pending:
                            if not member_finished:
                                raise EOFError("incomplete gzip member")
                            break
                    if member_finished:
                        # RFC gzip permits concatenated members and zero padding.
                        pending = pending.lstrip(b"\x00")
                        if not pending:
                            continue
                        decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
                        member_finished = False
                    budget = output_limit - len(raw)
                    if budget <= 0:
                        self.truncated = True
                        self._ignore(path, "decompressed size capped")
                        break
                    chunk = decoder.decompress(
                        pending, max_length=min(READ_CHUNK_BYTES, budget)
                    )
                    self.used_bytes += len(chunk)
                    raw.extend(chunk)
                    member_finished = decoder.eof
                    pending = (
                        decoder.unused_data
                        if member_finished
                        else decoder.unconsumed_tail
                    )
                    if len(raw) >= output_limit and (
                        not member_finished
                        or pending.lstrip(b"\x00")
                        or consumed < info.file_size
                    ):
                        # If finishing would require further inflation, do not probe past the cap.
                        self.truncated = True
                        self._ignore(path, "decompressed size capped")
                        break
        except (OSError, EOFError, RuntimeError, zipfile.BadZipFile, zlib.error):
            self._ignore(path, "unreadable gzip")
            return
        # The byte budget already includes all output; do not double count it.
        self._consume(path, bytes(raw).decode("utf-8", "replace"))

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
                remaining = self.max_total_bytes - self.used_bytes
                if remaining <= 0 or info.file_size > remaining:
                    self._skip_for_budget(path)
                    continue
                # Reserve the declared ZIP-member size even if it is corrupt.
                self.used_bytes += info.file_size
                try:
                    raw = _read_limited(zf, info, info.file_size)
                    if len(raw) != info.file_size:
                        raise EOFError("incomplete nested archive")
                    nested = zipfile.ZipFile(io.BytesIO(raw))
                except (
                    zipfile.BadZipFile,
                    OSError,
                    EOFError,
                    RuntimeError,
                    zlib.error,
                ):
                    self._ignore(path, "unreadable nested archive")
                    continue
                self._note(path, info.file_size, "nested_zip")
                with nested:
                    self.walk_zip(nested, path, depth + 1)
                continue
            extension = "." + lower.rsplit(".", 1)[-1] if "." in basename else ""
            if lower.endswith(".gz"):
                self._note(path, info.file_size, "gzip_log")
                self._walk_gzip(zf, info, path)
                continue
            if re.search(r"\.log\.\d+$", lower):
                self._ignore(path, "unsupported rotated log")
                continue
            if extension and extension not in TEXT_EXTENSIONS:
                self._note(path, info.file_size, "other")
                continue
            self._note(path, info.file_size, "text")
            remaining = self.max_total_bytes - self.used_bytes
            if remaining <= 0:
                self._skip_for_budget(path)
                continue
            size = min(info.file_size, remaining)
            try:
                raw = _read_limited(zf, info, size)
            except (zipfile.BadZipFile, OSError, RuntimeError, zlib.error):
                self.used_bytes += size
                self._ignore(path, "unreadable entry")
                continue
            if info.file_size > size:
                self.truncated = True
                self._ignore(path, "byte budget capped")
            self._scan_bytes(path, raw)


def _step_of(path: str) -> str:
    outer = path.split("!/", 1)[0]
    return outer.split("/", 1)[0] if "/" in outer else "(root)"


def _sort_desc(values: list[dict], field: str) -> list[dict]:
    values = [item for item in values if item.get(field) is not None]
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
    if process.get("cpu_total_ms") is None:
        summary["cpu_unmeasured_records"] += 1
    else:
        summary["cpu_measured_ms"] += process["cpu_total_ms"]
    if process.get("peak_rss_mb") is not None:
        summary["peak_rss_mb"] = max(
            summary["peak_rss_mb"] or 0, process["peak_rss_mb"]
        )
    if process.get("duration_ms") is None:
        summary["_span_complete"] = False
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
    if not summary["_span_complete"] or start is None or end is None or end < start:
        return None
    return end - start


def _finalize_summary(summary: dict) -> None:
    missing = summary["cpu_unmeasured_records"]
    summary["cpu_total_ms"] = None if missing else summary["cpu_measured_ms"]
    if missing == summary["processes"]:
        summary["cpu_measured_ms"] = None
    summary.pop("_span_complete")


def build_report(
    archive_path: str,
    max_total_bytes: int = DEFAULT_MAX_TOTAL_BYTES,
    top: int = 10,
    compact: bool = False,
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

    activities: dict[tuple, dict] = {}
    for index, process in enumerate(processes, 1):
        identifiers = (
            process.get("job_id"),
            process.get("activity_id"),
            process.get("recipe_name"),
        )
        job_id, activity_id, recipe_name = identifiers
        # Job/activity identifiers are project-scoped; recipe is metadata for
        # a known pair. Missing project metadata stays in its own unknown scope.
        key = (
            process.get("project_key"),
            job_id,
            activity_id,
            None if job_id and activity_id else recipe_name,
            process.get("kind"),
        )
        if any(identifiers):
            label = _activity_label(*identifiers)
        else:
            # No business identifier establishes a shared activity. Each deduplicated
            # CRU is independent; do not infer a duration spanning unrelated runs.
            key = (*key, index)
            label = f"(unidentified) / {process['step']} / CRU {index}"
        entry = activities.setdefault(
            key,
            {
                "label": label,
                "project_key": process.get("project_key"),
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
                "cpu_measured_ms": 0.0,
                "cpu_unmeasured_records": 0,
                "_span_complete": True,
                "peak_rss_mb": None,
                "start_time_ms": None,
                "end_time_ms": None,
                "duration_ms": None,
            },
        )
        for field in ("recipe_name", "recipe_type", "activity_type"):
            if entry[field] is None:
                entry[field] = process[field]
        _merge_process(entry, process)
        if process["step"] not in entry["steps"]:
            entry["steps"].append(process["step"])
    for entry in activities.values():
        if entry["recipe_type"]:
            entry["is_python"] = _is_python("", entry["recipe_type"])
        entry["duration_ms"] = _span_ms(entry)
        _finalize_summary(entry)
    activity_list = list(activities.values())
    # Preserve ordinary labels for a single project, but distinguish colliding
    # labels in a multi-project report (including the unknown-project scope).
    projects_by_label: dict[str, set[str | None]] = {}
    for entry in activity_list:
        projects_by_label.setdefault(entry["label"], set()).add(entry["project_key"])
    for entry in activity_list:
        if len(projects_by_label[entry["label"]]) > 1:
            project = entry["project_key"] or "(unknown)"
            entry["label"] += f" [project {project}]"

    steps: dict[str, dict] = {}
    for process in processes:
        summary = steps.setdefault(
            process["step"],
            {
                "step": process["step"],
                "processes": 0,
                "python_processes": 0,
                "cpu_total_ms": 0.0,
                "cpu_measured_ms": 0.0,
                "cpu_unmeasured_records": 0,
                "_span_complete": True,
                "peak_rss_mb": None,
                "start_time_ms": None,
                "end_time_ms": None,
                "span_ms": None,
            },
        )
        _merge_process(summary, process)
    for summary in steps.values():
        summary["span_ms"] = _span_ms(summary)
        _finalize_summary(summary)

    python = [entry for entry in activity_list if entry["is_python"]]
    rankings = {}
    ranking_omissions = {}
    for prefix, candidates in (("", activity_list), ("python_", python)):
        for field in ("peak_rss_mb", "cpu_total_ms", "duration_ms"):
            measured = _sort_desc(candidates, field)
            ranked = measured[:top]
            ranking_omissions[prefix + field] = {
                "unmeasured": len(candidates) - len(measured),
                "beyond_top": len(measured) - len(ranked),
            }
            rankings[prefix + field] = (
                [
                    {
                        "label": entry["label"],
                        "kind": entry["kind"],
                        "value": entry[field],
                    }
                    for entry in ranked
                ]
                if compact
                else [entry["label"] for entry in ranked]
            )
    archive = {
        "path": archive_path,
        "bytes": archive_bytes,
        "scanned_files": walker.scanned_files,
        "process_records": len(processes),
        "scanned_bytes": walker.used_bytes,
        "truncated": walker.truncated,
        "malformed_cru_lines": walker.malformed,
        "oversized_cru_lines": walker.oversized,
        "skipped_diagnostic_entries": walker.skipped_diagnostic_entries,
    }
    if compact:
        return {
            "archive": archive,
            "rankings": rankings,
            "ranking_omissions": ranking_omissions,
        }
    return {
        "archive": archive,
        "metadata": walker.metadata,
        "entries": walker.entries,
        "ignored": walker.ignored,
        "steps": sorted(steps.values(), key=lambda item: item["step"]),
        "activities": activity_list,
        "processes": processes,
        "rankings": rankings,
        "ranking_omissions": ranking_omissions,
    }


def _seconds(ms: float | None) -> str:
    return "-" if ms is None else f"{ms / 1000:.1f}s"


def _mb(value: float | None) -> str:
    return "-" if value is None else f"{value:.0f}MB"


def _cpu_display(summary: dict) -> str:
    if summary["cpu_unmeasured_records"]:
        return f"{_seconds(summary['cpu_measured_ms'])} ({summary['cpu_unmeasured_records']} unknown)"
    return _seconds(summary["cpu_total_ms"])


def _table(entries: list[dict], top: int) -> list[str]:
    lines = [
        f"  {'peak_rss':>9}  {'cpu':>8}  {'duration':>8}  "
        f"{'recipe (type)':<26}  {'job / activity':<28}  command"
    ]
    for entry in entries[:top]:
        recipe = f"{entry['recipe_name'] or '-'} ({entry['recipe_type'] or '-'})"
        lines.append(
            f"  {_mb(entry['peak_rss_mb']):>9}  {_cpu_display(entry):>8}  "
            f"{_seconds(entry['duration_ms']):>8}  {recipe:<26}  {entry['label']:<28}  "
            f"{', '.join(entry['commands'])[:60]}"
        )
    return lines


def render_text(report: dict, top: int) -> str:
    meta = report["archive"]
    lines = [
        f"# Scenario diagnostics: {meta['path']}",
        f"archive_bytes={meta['bytes']} scanned_bytes={meta['scanned_bytes']} scanned_files={meta['scanned_files']} "
        f"process_records={meta['process_records']} truncated={meta['truncated']} "
        f"malformed_cru_lines={meta['malformed_cru_lines']} oversized_cru_lines={meta['oversized_cru_lines']}",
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
                f"{_mb(step['peak_rss_mb']):>8}  {_cpu_display(step):>7}  {_seconds(step['span_ms']):>8}"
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
        "--compact",
        action="store_true",
        help="With --json, emit only archive summary and ranked metric values.",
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
    if args.compact and not args.json:
        parser.error("--compact requires --json")
    if args.top < 1:
        parser.error("--top must be at least 1")
    if args.max_bytes < 1:
        parser.error("--max-bytes must be at least 1")
    try:
        report = build_report(
            args.archive, args.max_bytes, args.top, compact=args.compact
        )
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
