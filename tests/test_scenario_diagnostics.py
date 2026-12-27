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

"""Tests for the scenario diagnostics dissection helper."""

import gzip
import importlib.util
import io
import json
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = (
    ROOT
    / "skills"
    / "dataiku-headless"
    / "references"
    / "scenarios"
    / "helpers"
    / "scenario_diagnostics.py"
)


def _load_helper():
    spec = importlib.util.spec_from_file_location("scenario_diagnostics_helper", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _log_record(
    record_id: str,
    job_id: str,
    activity_id: str,
    recipe_name: str,
    start_ms: int,
    end_ms: int,
    *,
    peak_rss: int,
    cpu_ms: int,
    command: str = "/dataiku/bin/python",
    recipe_type: str = "python",
) -> dict:
    return {
        "context": {
            "type": "JOB_ACTIVITY",
            "projectKey": "PROJ",
            "jobId": job_id,
            "activityId": activity_id,
            "recipeType": recipe_type,
            "recipeName": recipe_name,
        },
        "type": "LOCAL_PROCESS",
        "id": record_id,
        "startTime": start_ms,
        "endTime": end_ms,
        "localProcess": {
            "pid": start_ms,
            "commandName": command,
            "cpuTotalMS": cpu_ms,
            "vmRSSPeakMB": peak_rss,
        },
    }


def _add_gzip(zf: zipfile.ZipFile, name: str, text: str) -> None:
    raw = io.BytesIO()
    with gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as gz:
        gz.write(text.encode("utf-8"))
    zf.writestr(name, raw.getvalue())


def _write_fixture_archive(path: Path) -> Path:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "run.json",
            json.dumps({"scenarioId": "SCEN", "runId": "RUN1", "steps": ["step1"]}),
        )
        log_lines = [
            "2026-12-18 INFO Reporting completion of CRU:"
            + json.dumps(
                _log_record(
                    "cru1",
                    "J1",
                    "A1",
                    "heavy_py",
                    1000,
                    11000,
                    peak_rss=4096,
                    cpu_ms=90000,
                )
            ),
            "2026-12-18 INFO Reporting start of CRU:"
            + json.dumps(
                _log_record(
                    "cru1-start",
                    "J1",
                    "A1",
                    "heavy_py",
                    1000,
                    1000,
                    peak_rss=0,
                    cpu_ms=0,
                )
                | {"endTime": None}
            ),
            "2026-12-18 INFO Reporting completion of CRU:{not valid json",
        ]
        _add_gzip(zf, "step1/output.log.gz", "\n".join(log_lines) + "\n")
        # A second copy of the same completion record must not inflate counts.
        zf.writestr(
            "step1/extra.log",
            "Reporting completion of CRU:"
            + json.dumps(
                _log_record(
                    "cru1",
                    "J1",
                    "A1",
                    "heavy_py",
                    1000,
                    11000,
                    peak_rss=4096,
                    cpu_ms=90000,
                )
            )
            + "\n",
        )
        # localconfig.zip carries instance configuration and must never be parsed.
        inner_config = io.BytesIO()
        with zipfile.ZipFile(inner_config, "w") as config_zip:
            config_zip.writestr(
                "output.log",
                "Reporting completion of CRU:"
                + json.dumps(
                    _log_record(
                        "secret",
                        "JX",
                        "AX",
                        "should_not_appear",
                        1,
                        2,
                        peak_rss=99999,
                        cpu_ms=1,
                    )
                ),
            )
        zf.writestr("step1/localconfig.zip", inner_config.getvalue())

        msg_payload = {
            "msgType": "compute-resource-usage-complete",
            "computeResourceUsage": {
                "context": {
                    "type": "JOB_ACTIVITY",
                    "projectKey": "PROJ",
                    "jobId": "J2",
                    "activityId": "A2",
                    "recipeType": "python",
                    "recipeName": "big_cpu",
                },
                "type": "LOCAL_PROCESS",
                "id": "cru2",
                "startTime": 2000,
                "endTime": 7000,
                "localProcess": {
                    "pid": 2,
                    "commandName": "python3",
                    "cpuTotalMS": 500000,
                    "vmRSSPeakMB": 1024,
                },
            },
        }
        zf.writestr("step2/scenario.log", json.dumps(msg_payload) + "\n")
        spaced = (
            '{"context":{"type":"JOB_ACTIVITY","projectKey":"PROJ","jobId":"J3",'
            '"activityId":"A3","recipeType":"python","recipeName":"small_py"},'
            '"type":" LOCAL_PROCESS","id":"cru3","startTime":3000,"endTime":4000,'
            '"localProcess":{"pid":3,"commandName":"/bin/python","cpuTotalMS":1000,'
            '" vmRSSPeakMB":777}}'
        )
        zf.writestr("step2/spaced.log", "Reporting completion of CRU:" + spaced + "\n")

        nested = io.BytesIO()
        with zipfile.ZipFile(nested, "w") as nested_zip:
            nested_zip.writestr(
                "output.log",
                "Reporting completion of CRU:"
                + json.dumps(
                    _log_record(
                        "cru4",
                        "J4",
                        "A4",
                        "nested_py",
                        5000,
                        25000,
                        peak_rss=8192,
                        cpu_ms=70000,
                    )
                )
                + "\n",
            )
        zf.writestr("step2/job_diagnosis.zip", nested.getvalue())
        zf.writestr("step2/notes.pdf", b"%PDF-binary")
        zf.writestr("../escape.txt", "not extracted")
    return path


def test_report_ranks_completion_records_without_extracting(tmp_path):
    helper = _load_helper()
    archive = _write_fixture_archive(tmp_path / "diag.zip")

    report = helper.build_report(str(archive))

    assert report["archive"]["process_records"] == 4
    assert report["archive"]["malformed_cru_lines"] == 1
    assert report["archive"]["truncated"] is False
    assert "run.json" in report["metadata"]

    # Configuration copies and OS metadata are ignored, never parsed.
    ignored = {item["reason"]: item["path"] for item in report["ignored"]}
    assert ignored["configuration copy"] == "step1/localconfig.zip"
    assert "should_not_appear" not in json.dumps(report)
    assert all(p["activity_id"] != "AX" for p in report["processes"])

    labels = {p["activity_id"]: p for p in report["processes"]}
    assert set(labels) == {"A1", "A2", "A3", "A4"}
    assert labels["A1"]["duration_ms"] == 10000
    assert labels["A1"]["cpu_total_ms"] == 90000
    assert labels["A1"]["peak_rss_mb"] == 4096
    assert labels["A3"]["kind"] == "LOCAL_PROCESS"
    assert labels["A3"]["peak_rss_mb"] == 777
    assert all(p["is_python"] for p in report["processes"])

    # Highest peak RSS is the nested archive record.
    assert report["rankings"]["peak_rss_mb"][0] == "J4 / A4"
    assert report["rankings"]["cpu_total_ms"][0] == "J2 / A2"
    assert report["rankings"]["duration_ms"][0] == "J4 / A4"
    assert [s["step"] for s in report["steps"]] == ["step1", "step2"]
    step_by_name = {s["step"]: s for s in report["steps"]}
    assert step_by_name["step1"]["peak_rss_mb"] == 4096
    assert step_by_name["step2"]["processes"] == 3

    nested_entries = [e["path"] for e in report["entries"] if e["kind"] == "nested_zip"]
    assert nested_entries == ["step2/job_diagnosis.zip"]
    gzip_entries = [e["path"] for e in report["entries"] if e["kind"] == "gzip_log"]
    assert gzip_entries == ["step1/output.log.gz"]

    # Nothing is written beside the archive, including the ../escape.txt entry.
    assert sorted(p.name for p in tmp_path.iterdir()) == ["diag.zip"]


def test_cpu_fallback_and_peak_rss_field_fallback(tmp_path):
    helper = _load_helper()
    payload = {
        "msgType": "compute-resource-usage-complete",
        "computeResourceUsage": {
            "context": {
                "type": "JOB_ACTIVITY",
                "jobId": "J9",
                "activityId": "A9",
                "recipeName": "legacy",
            },
            "type": "LOCAL_PROCESS",
            "id": "cru9",
            "startTime": 100,
            "endTime": 600,
            "localProcess": {
                "pid": 9,
                "commandName": "java",
                "cpuUserTimeMS": 400,
                "cpuSystemTimeMS": 60,
                "vmHWMMB": 512,
            },
        },
    }
    archive = tmp_path / "legacy.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("step/output.log", json.dumps(payload) + "\n")

    report = helper.build_report(str(archive))

    (process,) = report["processes"]
    assert process["cpu_total_ms"] == 460
    assert process["peak_rss_mb"] == 512
    assert process["peak_rss_field"] == "vmHWMMB"
    assert process["duration_ms"] == 500
    assert process["is_python"] is False


def test_byte_budget_marks_report_truncated(tmp_path):
    helper = _load_helper()
    archive = tmp_path / "big.zip"
    lines = [
        "Reporting completion of CRU:"
        + json.dumps(
            _log_record(
                f"cru{n}",
                "J1",
                f"A{n}",
                "many",
                n * 10,
                n * 10 + 5,
                peak_rss=100 + n,
                cpu_ms=10,
            )
        )
        for n in range(200)
    ]
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("step/output.log", "\n".join(lines) + "\n")

    report = helper.build_report(str(archive), max_total_bytes=500)

    assert report["archive"]["truncated"] is True
    assert 0 < report["archive"]["process_records"] < 200


def test_cli_emits_json_and_text(tmp_path):
    archive = _write_fixture_archive(tmp_path / "diag.zip")

    json_run = subprocess.run(
        [sys.executable, str(SCRIPT), str(archive), "--json"],
        capture_output=True,
        text=True,
        check=True,
    )
    parsed = json.loads(json_run.stdout)
    assert parsed["archive"]["process_records"] == 4
    assert parsed["rankings"]["peak_rss_mb"][0] == "J4 / A4"

    text_run = subprocess.run(
        [sys.executable, str(SCRIPT), str(archive), "--top", "2"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "## Worst by peak RAM" in text_run.stdout
    assert "nested_py" in text_run.stdout
    assert "small_py" not in text_run.stdout


def test_cli_rejects_missing_and_non_zip_files(tmp_path):
    missing = subprocess.run(
        [sys.executable, str(SCRIPT), str(tmp_path / "absent.zip")],
        capture_output=True,
        text=True,
    )
    assert missing.returncode != 0
    assert "archive not found" in missing.stderr

    bogus = tmp_path / "not_a_zip.zip"
    bogus.write_text("plain text")
    bad = subprocess.run(
        [sys.executable, str(SCRIPT), str(bogus)],
        capture_output=True,
        text=True,
    )
    assert bad.returncode != 0
    assert "not a readable zip archive" in bad.stderr


def test_duration_ranking_excludes_records_without_completion_time(tmp_path):
    helper = _load_helper()
    archive = tmp_path / "durationless.zip"
    no_end = _log_record(
        "no-end", "J1", "A1", "high_ram", 100, 100, peak_rss=999, cpu_ms=9
    )
    no_end.pop("endTime")
    complete = _log_record(
        "complete", "J2", "A2", "complete", 100, 200, peak_rss=1, cpu_ms=1
    )
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr(
            "step/output.log",
            "Reporting completion of CRU:"
            + json.dumps(no_end)
            + "\nReporting completion of CRU:"
            + json.dumps(complete),
        )

    report = helper.build_report(str(archive))

    assert report["rankings"]["duration_ms"] == ["J2 / A2"]
    assert report["rankings"]["python_duration_ms"] == ["J2 / A2"]


def test_documented_cpu_fields_and_missing_cpu_remain_unknown(tmp_path):
    helper = _load_helper()
    documented = _log_record(
        "documented", "J1", "A1", "documented", 1, 2, peak_rss=1, cpu_ms=0
    )
    documented["localProcess"] = {
        "pid": 1,
        "commandName": "python",
        "userTimeMS": 4260,
        "systemTimeMS": 720,
    }
    unknown = _log_record(
        "unknown", "J1", "A1", "documented", 3, 4, peak_rss=1, cpu_ms=0
    )
    unknown["localProcess"].pop("cpuTotalMS")
    archive = tmp_path / "cpu.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr(
            "step/output.log",
            "\n".join(
                "Reporting completion of CRU:" + json.dumps(record)
                for record in (documented, unknown)
            ),
        )

    report = helper.build_report(str(archive))

    processes = {
        item["activity_id"] + str(item["start_time_ms"]): item
        for item in report["processes"]
    }
    assert processes["A11"]["cpu_total_ms"] == 4980
    assert processes["A13"]["cpu_total_ms"] is None
    assert report["activities"][0]["cpu_total_ms"] is None
    assert report["steps"][0]["cpu_total_ms"] is None
    assert report["rankings"]["cpu_total_ms"] == []


def test_damaged_gzip_does_not_stop_other_logs(tmp_path):
    helper = _load_helper()
    archive = tmp_path / "damaged-gzip.zip"
    valid = "Reporting completion of CRU:" + json.dumps(
        _log_record("valid", "J1", "A1", "kept", 1, 2, peak_rss=1, cpu_ms=1)
    )
    with zipfile.ZipFile(archive, "w") as zf:
        corrupt = bytearray(gzip.compress(b"synthetic" * 50, mtime=0))
        corrupt[10] = 0xFF  # valid gzip header, invalid compressed deflate block
        zf.writestr("step/bad.log.gz", bytes(corrupt))
        _add_gzip(zf, "step/good.log.gz", valid)

    report = helper.build_report(str(archive))

    assert report["archive"]["process_records"] == 1
    assert {
        item["path"]
        for item in report["ignored"]
        if item["reason"] == "unreadable gzip"
    } == {"step/bad.log.gz"}


def test_step_scoped_duplicate_wins_regardless_of_archive_order(tmp_path):
    helper = _load_helper()
    record = "Reporting completion of CRU:" + json.dumps(
        _log_record("duplicate", "J1", "A1", "recipe", 1, 2, peak_rss=1, cpu_ms=1)
    )
    for name, paths in {
        "root-first.zip": ("root.log", "step1/output.log"),
        "step-first.zip": ("step1/output.log", "root.log"),
    }.items():
        archive = tmp_path / name
        with zipfile.ZipFile(archive, "w") as zf:
            for path in paths:
                zf.writestr(path, record)
        report = helper.build_report(str(archive))
        assert report["processes"][0]["step"] == "step1"
        assert report["processes"][0]["source"] == "step1/output.log"


def test_byte_budget_streams_all_entry_types_and_marks_skipped_rotated_logs(tmp_path):
    helper = _load_helper()
    archive = tmp_path / "budget.zip"
    first = b"first complete log"
    second = b"rotated complete log"
    with zipfile.ZipFile(archive, "w") as zf:
        _add_gzip(zf, "step/output.log.gz", first.decode())
        _add_gzip(zf, "step/output.log.1.gz", second.decode())

    with zipfile.ZipFile(archive) as zf:
        first_input = zf.getinfo("step/output.log.gz").file_size
    exact_budget = first_input + len(first)
    exact = helper.build_report(str(archive), max_total_bytes=exact_budget)
    zero = helper.build_report(str(archive), max_total_bytes=0)

    assert exact["archive"]["scanned_bytes"] == exact_budget
    assert exact["archive"]["truncated"] is True
    assert {item["path"] for item in exact["ignored"]} >= {"step/output.log.1.gz"}
    assert zero["archive"]["scanned_bytes"] == 0
    assert zero["archive"]["truncated"] is True
    assert zero["archive"]["scanned_files"] == 0


def test_json_cli_limits_every_ranking_and_allowlists_run_metadata(tmp_path):
    archive = tmp_path / "cli.json.zip"
    records = [
        _log_record(
            f"r{index}",
            f"J{index}",
            f"A{index}",
            f"recipe{index}",
            index,
            index + 1,
            peak_rss=index,
            cpu_ms=index,
        )
        for index in range(1, 4)
    ]
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr(
            "run.json",
            json.dumps(
                {
                    "scenarioId": "SCEN",
                    "triggerType": "manual",
                    "steps": ["one", "two"],
                    "secret": "must-not-appear",
                }
            ),
        )
        zf.writestr(
            "step/output.log",
            "\n".join(
                "Reporting completion of CRU:" + json.dumps(record)
                for record in records
            ),
        )

    run = subprocess.run(
        [sys.executable, str(SCRIPT), str(archive), "--json", "--top", "1"],
        capture_output=True,
        text=True,
        check=True,
    )
    report = json.loads(run.stdout)

    assert report["metadata"] == {
        "run.json": {
            "scenarioId": "SCEN",
            "triggerType": "manual",
            "steps": ["one", "two"],
        }
    }
    assert "must-not-appear" not in run.stdout
    assert all(len(ranking) <= 1 for ranking in report["rankings"].values())


def test_single_gzip_member_over_budget_is_reported_as_truncated(tmp_path):
    helper = _load_helper()
    archive = tmp_path / "gzip-limit.zip"
    payload = b"synthetic " * 2048
    compressed = gzip.compress(payload, mtime=0)
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("step/output.log.gz", compressed)
    budget = len(compressed) + 32
    report = helper.build_report(str(archive), max_total_bytes=budget)
    assert report["archive"]["truncated"] is True
    assert 0 < report["archive"]["scanned_bytes"] <= budget
    assert {item["path"] for item in report["ignored"]} == {"step/output.log.gz"}


def test_gzip_concatenated_members_are_bounded(tmp_path):
    helper = _load_helper()
    archive = tmp_path / "multi-gzip.zip"
    first = (
        "Reporting completion of CRU:"
        + json.dumps(_log_record("one", "J1", "A1", "one", 1, 2, peak_rss=1, cpu_ms=1))
        + "\n"
    ).encode()
    second = (
        "Reporting completion of CRU:"
        + json.dumps(_log_record("two", "J2", "A2", "two", 3, 5, peak_rss=2, cpu_ms=2))
        + "\n"
    ).encode()
    compressed = gzip.compress(first, mtime=0) + gzip.compress(second, mtime=0)
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("step/multi.log.gz", compressed)
        zf.writestr("step/output.log.1", "rotated")
    exact = len(compressed) + len(first) + len(second)
    report = helper.build_report(str(archive), max_total_bytes=exact)
    assert report["archive"]["process_records"] == 2
    assert report["archive"]["scanned_bytes"] == exact
    assert report["archive"]["truncated"] is False
    assert {item["path"] for item in report["ignored"]} == {"step/output.log.1"}


def test_partial_cpu_and_duration_do_not_claim_complete_totals(tmp_path):
    helper = _load_helper()
    complete = _log_record(
        "complete", "J1", "A1", "recipe", 100, 200, peak_rss=2, cpu_ms=3
    )
    partial = _log_record("partial", "J1", "A1", "recipe", 50, 50, peak_rss=1, cpu_ms=0)
    partial.pop("endTime")
    partial["localProcess"].pop("cpuTotalMS")
    partial["localProcess"]["userTimeMS"] = 25
    archive = tmp_path / "partial.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr(
            "step/output.log",
            "\n".join(
                "Reporting completion of CRU:" + json.dumps(record)
                for record in (complete, partial)
            ),
        )
    report = helper.build_report(str(archive))
    assert report["activities"][0]["cpu_total_ms"] is None
    assert report["activities"][0]["duration_ms"] is None
    assert report["steps"][0]["span_ms"] is None
    assert report["rankings"]["duration_ms"] == []


def test_nested_metadata_not_echoed(tmp_path):
    helper = _load_helper()
    archive = tmp_path / "metadata.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr(
            "run.json",
            json.dumps(
                {
                    "scenarioId": "S",
                    "triggerType": {"secret": "must-not-appear"},
                    "steps": [{"name": "step", "secret": "must-not-appear"}],
                }
            ),
        )
    report = helper.build_report(str(archive))
    assert report["metadata"] == {"run.json": {"scenarioId": "S"}}
    assert "must-not-appear" not in json.dumps(report)


def test_implicit_and_explicit_cru_kinds_share_activity_rankings(tmp_path):
    helper = _load_helper()
    archive = tmp_path / "mixed-kinds.zip"
    typed = _log_record("typed", "J1", "A1", "recipe", 1, 2, peak_rss=2, cpu_ms=60)
    inferred = _log_record(
        "inferred", "J1", "A1", "recipe", 3, 5, peak_rss=3, cpu_ms=60
    )
    inferred.pop("type")
    other = _log_record("other", "J2", "A2", "other", 1, 4, peak_rss=1, cpu_ms=100)
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr(
            "step/output.log",
            "\n".join(
                "Reporting completion of CRU:" + json.dumps(record)
                for record in (typed, inferred, other)
            ),
        )

    report = helper.build_report(str(archive))

    assert len(report["activities"]) == 2
    assert {process["kind"] for process in report["processes"]} == {"LOCAL_PROCESS"}
    activities = {item["label"]: item for item in report["activities"]}
    assert activities["J1 / A1"]["processes"] == 2
    assert activities["J1 / A1"]["cpu_total_ms"] == 120
    assert report["rankings"]["cpu_total_ms"] == ["J1 / A1", "J2 / A2"]


def test_all_documented_inferred_cru_kinds_match_explicit_type(tmp_path):
    helper = _load_helper()
    archive = tmp_path / "all-kinds.zip"
    records = []
    for key, kind in (
        ("localProcess", "LOCAL_PROCESS"),
        ("singleK8SJob", "SINGLE_K8S_JOB"),
        ("sparkK8SJob", "SPARK_K8S_JOB"),
        ("sqlConnection", "SQL_CONNECTION"),
        ("sqlQuery", "SQL_QUERY"),
    ):
        typed = _log_record(
            f"{key}-typed", "J1", "A1", "recipe", 1, 2, peak_rss=1, cpu_ms=1
        )
        typed[key] = typed.pop("localProcess")
        typed["type"] = kind
        inferred = dict(typed, id=f"{key}-inferred")
        inferred.pop("type")
        records += [typed, inferred]
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr(
            "step/output.log",
            "\n".join(
                "Reporting completion of CRU:" + json.dumps(record)
                for record in records
            ),
        )

    report = helper.build_report(str(archive))

    assert {item["kind"] for item in report["activities"]} == {
        "LOCAL_PROCESS",
        "SINGLE_K8S_JOB",
        "SPARK_K8S_JOB",
        "SQL_CONNECTION",
        "SQL_QUERY",
    }
    assert all(item["processes"] == 2 for item in report["activities"])


def test_duplicate_metrics_survive_step_preference_in_both_orders(tmp_path):
    helper = _load_helper()
    root = _log_record("same", "J1", "A1", "recipe", 10, 70, peak_rss=10, cpu_ms=60)
    step = _log_record("same", "J1", "A1", "recipe", 10, 70, peak_rss=0, cpu_ms=0)
    step.pop("endTime")
    step["localProcess"].pop("cpuTotalMS")
    step["localProcess"].pop("vmRSSPeakMB")
    for name, entries in (
        ("root-first", [("root.log", root), ("step1/output.log", step)]),
        ("step-first", [("step1/output.log", step), ("root.log", root)]),
    ):
        archive = tmp_path / f"{name}.zip"
        with zipfile.ZipFile(archive, "w") as zf:
            for path, record in entries:
                zf.writestr(path, "Reporting completion of CRU:" + json.dumps(record))
        report = helper.build_report(str(archive))
        assert report["archive"]["process_records"] == 1
        (process,) = report["processes"]
        assert process["step"] == "step1"
        assert process["source"] == "step1/output.log"
        assert process["cpu_total_ms"] == 60
        assert process["end_time_ms"] == 70
        assert process["duration_ms"] == 60
        assert process["peak_rss_mb"] == 10
        assert process["peak_rss_field"] == "vmRSSPeakMB"
        assert report["activities"][0]["cpu_total_ms"] == 60
        assert report["activities"][0]["duration_ms"] == 60
        assert report["steps"][0]["cpu_total_ms"] == 60
        assert report["steps"][0]["span_ms"] == 60
        assert report["rankings"]["cpu_total_ms"] == ["J1 / A1"]
        assert report["rankings"]["duration_ms"] == ["J1 / A1"]


def test_duplicate_merge_keeps_step_values_including_zero(tmp_path):
    helper = _load_helper()
    root = _log_record("same", "J1", "A1", "recipe", 10, 70, peak_rss=10, cpu_ms=60)
    step = _log_record("same", "J1", "A1", "recipe", 10, 70, peak_rss=0, cpu_ms=0)
    step.pop("startTime")
    for name, entries in (
        ("root-first", [("root.log", root), ("step1/output.log", step)]),
        ("step-first", [("step1/output.log", step), ("root.log", root)]),
    ):
        archive = tmp_path / f"{name}.zip"
        with zipfile.ZipFile(archive, "w") as zf:
            for path, record in entries:
                zf.writestr(path, "Reporting completion of CRU:" + json.dumps(record))
        report = helper.build_report(str(archive))
        (process,) = report["processes"]
        assert process["source"] == "step1/output.log"
        assert process["cpu_total_ms"] == 0
        assert process["peak_rss_mb"] == 0
        assert process["start_time_ms"] == 10
        assert process["duration_ms"] == 60
        assert report["steps"][0]["processes"] == 1
        assert report["steps"][0]["span_ms"] == 60
        assert report["steps"][0]["cpu_total_ms"] == 0


def test_start_update_placeholders_do_not_mask_real_completion(tmp_path):
    helper = _load_helper()
    archive = tmp_path / "events.zip"
    start = _log_record("same", "J1", "A1", "recipe", 10, 0, peak_rss=0, cpu_ms=0)
    done = _log_record("same", "J1", "A1", "recipe", 10, 70, peak_rss=512, cpu_ms=60)
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr(
            "step/output.log",
            "\n".join(
                prefix + json.dumps(record)
                for prefix, record in (
                    ("Reporting start of CRU:", start),
                    ("Reporting update of CRU:", start),
                    ("Reporting completion of CRU:", done),
                )
            ),
        )
    report = helper.build_report(str(archive))
    (process,) = report["processes"]
    assert process["cpu_total_ms"] == 60
    assert process["peak_rss_mb"] == 512
    assert process["duration_ms"] == 60


def test_measured_subtotal_and_child_cpu_with_unknown_other_kind(tmp_path):
    helper = _load_helper()
    archive = tmp_path / "mixed.zip"
    local = _log_record("one", "J1", "A1", "recipe", 10, 70, peak_rss=2, cpu_ms=0)
    local["localProcess"] = {
        "cpuUserTimeMS": 10850,
        "cpuSystemTimeMS": 700,
        "cpuChildrenUserTimeMS": 4210,
        "cpuChildrenSystemTimeMS": 3190,
    }
    local["context"]["authIdentifier"] = "private-user"
    sql = dict(local, id="two", type="SQL_QUERY", sqlQuery={})
    sql.pop("localProcess")
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr(
            "step/output.log",
            "\n".join(
                "Reporting completion of CRU:" + json.dumps(r) for r in (local, sql)
            ),
        )
    report = helper.build_report(str(archive))
    (step,) = report["steps"]
    assert step["cpu_total_ms"] is None
    assert step["cpu_measured_ms"] == 18950
    assert step["cpu_unmeasured_records"] == 1
    assert "private-user" not in json.dumps(report)


def test_compact_cli_bounds_rankings_and_preserves_metric_values(tmp_path):
    archive = _write_fixture_archive(tmp_path / "diag.zip")
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            str(archive),
            "--json",
            "--compact",
            "--top",
            "1",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    report = json.loads(result.stdout)
    assert "processes" not in report and "activities" not in report
    assert report["archive"]["process_records"] == 4
    assert report["rankings"]["peak_rss_mb"][0]["label"] == "J4 / A4"
    assert report["rankings"]["peak_rss_mb"][0]["value"] == 8192
    assert all(len(r) <= 1 for r in report["rankings"].values())


def test_oversized_completion_is_reported(tmp_path, monkeypatch):
    helper = _load_helper()
    monkeypatch.setattr(helper, "MAX_LINE_CHARS", 500)
    archive = tmp_path / "large.zip"
    record = _log_record("large", "J1", "A1", "recipe", 1, 2, peak_rss=1, cpu_ms=1)
    record["extra"] = "x" * 1000
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr(
            "step/output.log", "Reporting completion of CRU:" + json.dumps(record)
        )
    report = helper.build_report(str(archive))
    assert report["archive"]["oversized_cru_lines"] == 1
    assert report["archive"]["process_records"] == 0


def test_explicit_audit_start_update_are_not_completions():
    helper = _load_helper()
    record = _log_record("one", "J1", "A1", "recipe", 10, 70, peak_rss=2, cpu_ms=0)
    for event_type in ("compute-resource-usage-start", "compute-resource-usage-update"):
        event = dict(record, msgType=event_type)
        assert helper._cru_payload(event, json.dumps(event)) is None
    assert (
        helper._cpu_total_ms(
            {"userTimeMS": 10, "systemTimeMS": 2, "cuserTimeMS": 4, "csystemTimeMS": 1}
        )
        == 17
    )
    assert (
        helper._cpu_total_ms(
            {
                "cpuTotalMS": 99,
                "userTimeMS": 10,
                "systemTimeMS": 2,
                "cuserTimeMS": 4,
                "csystemTimeMS": 1,
            }
        )
        == 99
    )
    assert (
        helper._cpu_total_ms({"userTimeMS": 10, "systemTimeMS": 2, "cuserTimeMS": 4})
        is None
    )


def test_compact_reports_skipped_entries_and_ranking_omissions(tmp_path, monkeypatch):
    helper = _load_helper()
    monkeypatch.setattr(helper, "MAX_ENTRIES", 1)
    archive = tmp_path / "incomplete.zip"
    known = _log_record("one", "J1", "A1", "recipe", 10, 70, peak_rss=2, cpu_ms=60)
    unknown = _log_record("two", "J2", "A2", "recipe", 20, 70, peak_rss=1, cpu_ms=0)
    unknown["localProcess"].pop("cpuTotalMS")
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("step/localconfig.zip", b"config")
        zf.writestr("step/broken.log.gz", b"not-gzip")
        zf.writestr("step/another.log.gz", b"not-gzip")
        zf.writestr(
            "step/output.log",
            "\n".join(
                "Reporting completion of CRU:" + json.dumps(r) for r in (known, unknown)
            ),
        )
    report = helper.build_report(str(archive), top=1, compact=True)
    assert report["archive"]["skipped_diagnostic_entries"] == 2
    assert report["archive"]["truncated"] is False
    assert report["ranking_omissions"]["cpu_total_ms"] == {
        "unmeasured": 1,
        "beyond_top": 0,
    }
    assert report["ranking_omissions"]["peak_rss_mb"] == {
        "unmeasured": 0,
        "beyond_top": 1,
    }


def test_unidentified_crus_are_not_grouped_and_ranking_kinds_disambiguate(tmp_path):
    helper = _load_helper()
    archive = tmp_path / "activities.zip"
    a = _log_record("one", "J", "A", "recipe", 10, 20, peak_rss=2, cpu_ms=5)
    b = _log_record("two", "J", "A", "recipe", 100010, 100020, peak_rss=3, cpu_ms=6)
    for r in (a, b):
        r["context"] = {"type": "ANALYSIS_ML_TRAIN"}
    c = _log_record("three", "J1", "A1", "recipe", 10, 20, peak_rss=4, cpu_ms=7)
    d = dict(c, id="four", type="SINGLE_K8S_JOB", singleK8SJob={})
    d.pop("localProcess")
    with zipfile.ZipFile(archive, "w") as zf:
        for path, r in (
            ("step1/a.log", a),
            ("step2/b.log", b),
            ("step1/c.log", c),
            ("step1/d.log", d),
        ):
            zf.writestr(path, "Reporting completion of CRU:" + json.dumps(r))
    report = helper.build_report(str(archive))
    assert len(report["activities"]) == 4
    assert len({r["label"] for r in report["activities"] if r["job_id"] is None}) == 2
    assert all(r["duration_ms"] == 10 for r in report["activities"])
    compact = helper.build_report(str(archive), compact=True)
    assert {
        r["kind"] for r in compact["rankings"]["duration_ms"] if r["label"] == "J1 / A1"
    } == {
        "LOCAL_PROCESS",
        "SINGLE_K8S_JOB",
    }


def test_duplicate_preserves_peak_rss_over_step_instantaneous_fallback(tmp_path):
    helper = _load_helper()
    root = _log_record("same", "J1", "A1", "recipe", 10, 70, peak_rss=4096, cpu_ms=60)
    step = _log_record("same", "J1", "A1", "recipe", 10, 70, peak_rss=16, cpu_ms=60)
    step["localProcess"]["vmRSSMB"] = step["localProcess"].pop("vmRSSPeakMB")
    competitor = _log_record("other", "J2", "A2", "other", 1, 4, peak_rss=256, cpu_ms=1)
    for name, entries in (
        ("root-first", [("root.log", root), ("step1/output.log", step)]),
        ("step-first", [("step1/output.log", step), ("root.log", root)]),
    ):
        archive = tmp_path / f"{name}.zip"
        with zipfile.ZipFile(archive, "w") as zf:
            for path, record in entries + [("step2/output.log", competitor)]:
                zf.writestr(path, "Reporting completion of CRU:" + json.dumps(record))
        report = helper.build_report(str(archive))
        process = next(p for p in report["processes"] if p["job_id"] == "J1")
        assert process["source"] == "step1/output.log"
        assert process["peak_rss_mb"] == 4096
        assert process["peak_rss_field"] == "vmRSSPeakMB"
        assert report["rankings"]["peak_rss_mb"][0] == "J1 / A1"


def test_identified_activity_does_not_split_on_missing_recipe_name(tmp_path):
    helper = _load_helper()
    archive = tmp_path / "recipe-name.zip"
    a = _log_record("a", "J1", "A1", "recipe", 10, 70, peak_rss=2, cpu_ms=60)
    b = _log_record("b", "J1", "A1", "recipe", 80, 140, peak_rss=3, cpu_ms=60)
    b["context"].pop("recipeName")
    other = _log_record("other", "J2", "A2", "other", 1, 4, peak_rss=1, cpu_ms=100)
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr(
            "step/output.log",
            "\n".join(
                "Reporting completion of CRU:" + json.dumps(p) for p in (a, b, other)
            ),
        )
    report = helper.build_report(str(archive))
    assert len(report["activities"]) == 2
    entry = next(r for r in report["activities"] if r["job_id"] == "J1")
    assert entry["recipe_name"] == "recipe"
    assert entry["processes"] == 2
    assert entry["cpu_total_ms"] == 120
    assert report["rankings"]["cpu_total_ms"] == ["J1 / A1", "J2 / A2"]


def test_python_rankings_use_recipe_type_before_command(tmp_path):
    helper = _load_helper()
    archive = tmp_path / "recipe-types.zip"
    cases = (
        ("visual", "prediction_scoring", "/bin/python", 999),
        ("code", "python", "/bin/java", 50),
        ("spark", "pyspark", "/bin/java", 40),
        ("cpython", "cpython", "/bin/java", 35),
        ("fallback", "", "/bin/python3", 30),
        ("other", "", "/bin/java", 20),
    )
    lines = []
    for name, recipe_type, command, metric in cases:
        record = _log_record(
            name,
            "J",
            name,
            name,
            1,
            metric + 1,
            peak_rss=metric,
            cpu_ms=metric,
            recipe_type=recipe_type,
            command=command,
        )
        lines.append("Reporting completion of CRU:" + json.dumps(record))
    # A companion process lacking recipe metadata must not override a known
    # visual recipe's type when the activity is assembled.
    companion = _log_record(
        "companion",
        "J",
        "visual",
        "visual",
        2,
        5,
        peak_rss=1000,
        cpu_ms=5,
        recipe_type="",
        command="/bin/python",
    )
    lines.append("Reporting completion of CRU:" + json.dumps(companion))
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("step/output.log", "\n".join(lines))
    report = helper.build_report(str(archive))
    compact_report = helper.build_report(str(archive), compact=True)
    by_label = {entry["label"]: entry for entry in report["activities"]}
    assert by_label["J / visual"]["is_python"] is False
    assert by_label["J / spark"]["is_python"] is True
    assert by_label["J / cpython"]["is_python"] is True
    assert report["rankings"]["peak_rss_mb"][0] == "J / visual"
    for metric in ("peak_rss_mb", "cpu_total_ms", "duration_ms"):
        labels = ["J / code", "J / spark", "J / cpython", "J / fallback"]
        assert report["rankings"]["python_" + metric] == labels
        assert [
            item["label"] for item in compact_report["rankings"]["python_" + metric]
        ] == labels


def test_overdepth_cru_candidates_do_not_abort_archive(tmp_path):
    archive = tmp_path / "deep.zip"
    good = _log_record("valid", "J", "A", "recipe", 1, 2, peak_rss=1, cpu_ms=1)
    raw = json.dumps(good)
    # Cover depth failures during recursive normalization and JSON decoding.
    deep_lines = [
        "Reporting completion of CRU:"
        + raw[:-1]
        + ',"unused":'
        + "[" * depth
        + "0"
        + "]" * depth
        + "}"
        for depth in (600, 1100)
    ]
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr(
            "step/output.log",
            "\n".join(deep_lines + ["Reporting completion of CRU:" + raw]),
        )
    result = subprocess.run(
        [sys.executable, str(SCRIPT), str(archive), "--json", "--compact"],
        capture_output=True,
        text=True,
        check=True,
    )
    report = json.loads(result.stdout)
    assert report["archive"]["malformed_cru_lines"] == len(deep_lines)
    assert report["archive"]["oversized_cru_lines"] == 0
    assert report["archive"]["process_records"] == 1
    assert report["rankings"]["python_cpu_total_ms"][0]["label"] == "J / A"


def test_idless_cru_fallback_keeps_distinct_resource_kinds(tmp_path):
    helper = _load_helper()
    context = {"type": "JOB_ACTIVITY", "jobId": "J", "activityId": "A"}
    connection = {
        "context": context,
        "startTime": 100,
        "endTime": 200,
        "sqlConnection": {},
    }
    query = {
        "context": context,
        "startTime": 100,
        "endTime": 1000,
        "sqlQuery": {},
    }
    # An explicit kind and an inferred kind should still deduplicate a copy.
    duplicate = {**query, "type": "SQL_QUERY"}
    for index, records in enumerate(((connection, query), (query, connection))):
        archive = tmp_path / f"kinds-{index}.zip"
        with zipfile.ZipFile(archive, "w") as zf:
            zf.writestr(
                "output.log",
                "\n".join(
                    "Reporting completion of CRU:" + json.dumps(r) for r in records
                ),
            )
            zf.writestr(
                "step/output.log",
                "Reporting completion of CRU:" + json.dumps(duplicate),
            )
        report = helper.build_report(str(archive), compact=True)
        assert report["archive"]["process_records"] == 2
        assert report["rankings"]["duration_ms"] == [
            {"label": "J / A", "kind": "SQL_QUERY", "value": 900},
            {"label": "J / A", "kind": "SQL_CONNECTION", "value": 100},
        ]


def test_metadata_decoder_recursion_error_does_not_abort_archive(tmp_path, monkeypatch):
    helper = _load_helper()
    archive = tmp_path / "deep-metadata.zip"
    deep = '{"unused":' + "[" * 10000 + "0" + "]" * 10000 + "}"
    original_loads = helper.json.loads

    def loads(text, *args, **kwargs):
        if text == deep:
            raise RecursionError("simulated metadata nesting limit")
        return original_loads(text, *args, **kwargs)

    monkeypatch.setattr(helper.json, "loads", loads)
    good = _log_record("valid", "J", "A", "recipe", 1, 2, peak_rss=1, cpu_ms=1)
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("run.json", deep)
        zf.writestr("run-summary.json", deep)
        zf.writestr("step/run.json", json.dumps({"scenarioId": "valid"}))
        zf.writestr(
            "step/output.log", "Reporting completion of CRU:" + json.dumps(good)
        )
    report = helper.build_report(str(archive))
    assert report["archive"]["process_records"] == 1
    assert report["archive"]["skipped_diagnostic_entries"] == 2
    assert report["metadata"] == {"step/run.json": {"scenarioId": "valid"}}
    assert report["rankings"]["cpu_total_ms"] == ["J / A"]


def test_idless_pid_start_deduplicates_optional_command(tmp_path):
    helper = _load_helper()
    root = _log_record("", "J", "A", "recipe", 10, 70, peak_rss=8, cpu_ms=60)
    root["context"].pop("recipeType")
    step = json.loads(json.dumps(root))
    step["localProcess"].pop("commandName")
    other = _log_record("", "J", "A", "recipe", 80, 90, peak_rss=2, cpu_ms=7)
    other["localProcess"]["pid"] = root["localProcess"]["pid"]
    for index, records in enumerate(
        (
            (("output.log", root), ("step/output.log", step)),
            (("step/output.log", step), ("output.log", root)),
        )
    ):
        archive = tmp_path / f"pid-{index}.zip"
        with zipfile.ZipFile(archive, "w") as zf:
            for path, record in records:
                zf.writestr(path, "Reporting completion of CRU:" + json.dumps(record))
            zf.writestr(
                "step/other.log", "Reporting completion of CRU:" + json.dumps(other)
            )
        report = helper.build_report(str(archive))
        assert report["archive"]["process_records"] == 2
        assert report["activities"][0]["cpu_total_ms"] == 67
        process = next(p for p in report["processes"] if p["start_time_ms"] == 10)
        assert process["source"] == "step/output.log"
        assert process["command"] == "/dataiku/bin/python"
        assert process["is_python"] is True
        assert len(report["steps"]) == 1


def test_activity_rankings_keep_distinct_projects(tmp_path):
    helper = _load_helper()
    archive = tmp_path / "projects.zip"
    records = [
        _log_record("a", "J", "A", "recipe", 10, 70, peak_rss=2, cpu_ms=60),
        _log_record("b", "J", "A", "recipe", 10, 70, peak_rss=2, cpu_ms=60),
        _log_record("c", "OTHER", "A", "other", 1, 101, peak_rss=1, cpu_ms=100),
        _log_record("d", "J", "A", "recipe", 10, 20, peak_rss=1, cpu_ms=10),
    ]
    records[0]["context"]["projectKey"] = "P1"
    records[1]["context"]["projectKey"] = "P2"
    records[2]["context"]["projectKey"] = "P3"
    records[3]["context"].pop("projectKey")
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr(
            "step/output.log",
            "\n".join("Reporting completion of CRU:" + json.dumps(r) for r in records),
        )
    report = helper.build_report(str(archive))
    assert report["archive"]["process_records"] == 4
    assert len(report["activities"]) == 4
    activities = {entry["project_key"]: entry for entry in report["activities"]}
    assert {key: entry["cpu_total_ms"] for key, entry in activities.items()} == {
        "P1": 60,
        "P2": 60,
        "P3": 100,
        None: 10,
    }
    assert len({entry["label"] for entry in activities.values()}) == 4
    assert report["rankings"]["cpu_total_ms"][0] == "OTHER / A"
    compact = helper.build_report(str(archive), compact=True)
    assert [r["value"] for r in compact["rankings"]["cpu_total_ms"]] == [
        100,
        60,
        60,
        10,
    ]
    assert {r["label"] for r in compact["rankings"]["cpu_total_ms"]} == {
        entry["label"] for entry in activities.values()
    }


def test_idless_fallback_keeps_project_local_processes_distinct(tmp_path):
    helper = _load_helper()
    archive = tmp_path / "idless-projects.zip"
    first = _log_record("", "J", "A", "recipe", 10, 70, peak_rss=2, cpu_ms=60)
    first["context"]["projectKey"] = "P1"
    second = json.loads(json.dumps(first))
    second["context"]["projectKey"] = "P2"
    unknown = json.loads(json.dumps(first))
    unknown["context"].pop("projectKey")
    with zipfile.ZipFile(archive, "w") as zf:
        for path, records in (
            ("output.log", (first, second, unknown)),
            ("step/output.log", (first, second, unknown)),
        ):
            zf.writestr(
                path,
                "\n".join(
                    "Reporting completion of CRU:" + json.dumps(r) for r in records
                ),
            )
    report = helper.build_report(str(archive))
    assert report["archive"]["process_records"] == 3
    assert {r["project_key"] for r in report["processes"]} == {"P1", "P2", None}
    assert {r["source"] for r in report["processes"]} == {"step/output.log"}
    assert sorted(r["cpu_total_ms"] for r in report["activities"]) == [60, 60, 60]


def test_missing_project_key_retains_legacy_same_activity_summary(tmp_path):
    helper = _load_helper()
    archive = tmp_path / "unknown-project.zip"
    first = _log_record("a", "J", "A", "recipe", 10, 70, peak_rss=2, cpu_ms=60)
    second = _log_record("b", "J", "A", "recipe", 80, 140, peak_rss=3, cpu_ms=60)
    for record in (first, second):
        record["context"].pop("projectKey")
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr(
            "step/output.log",
            "\n".join(
                "Reporting completion of CRU:" + json.dumps(r) for r in (first, second)
            ),
        )
    report = helper.build_report(str(archive))
    assert len(report["activities"]) == 1
    assert report["activities"][0].get("project_key") is None
    assert report["activities"][0]["cpu_total_ms"] == 120
    assert report["rankings"]["cpu_total_ms"] == ["J / A"]
