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
