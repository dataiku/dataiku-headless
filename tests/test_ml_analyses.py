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

"""Tests for ML analysis inspection tools."""

from __future__ import annotations

import asyncio
import json

from dataiku_mcp.tools.machine_learning import analyses as ml_analyses
from tests.utils.fakes import FakeContext, FakeDSSClient


class _FakeDefinition:
    def __init__(self, name: str):
        self._name = name

    def get_raw(self) -> dict:
        return {"name": self._name}


class _FakeMLTaskSettings:
    def __init__(
        self,
        *,
        task_type: str = "PREDICTION",
        prediction_type: str = "BINARY_CLASSIFICATION",
        target_variable: str | None = "target",
    ):
        self._raw = {
            "taskType": task_type,
            "predictionType": prediction_type,
            "targetVariable": target_variable,
            "backendType": "PY_MEMORY",
            "modeling": {"metrics": {"evaluationMetric": "ROC_AUC"}},
        }

    def get_raw(self) -> dict:
        return self._raw

    def get_enabled_algorithm_names(self) -> list[str]:
        return ["LOGISTIC_REGRESSION"]


class _FakeMLTask:
    def __init__(self, settings: _FakeMLTaskSettings):
        self._settings = settings

    def get_settings(self) -> _FakeMLTaskSettings:
        return self._settings

    def get_status(self) -> dict:
        return {"guessing": False, "training": False, "fullModelIds": ["M1"]}


class _FakeAnalysis:
    def __init__(
        self,
        analysis_id: str,
        name: str,
        tasks: dict[str, _FakeMLTask],
        *,
        raw_ml_tasks: dict | None = None,
    ):
        self.analysis_id = analysis_id
        self._name = name
        self._tasks = tasks
        self._raw_ml_tasks = raw_ml_tasks

    def get_definition(self) -> _FakeDefinition:
        return _FakeDefinition(self._name)

    def list_ml_tasks(self) -> dict:
        if self._raw_ml_tasks is not None:
            return self._raw_ml_tasks
        return {"mlTasks": [{"mlTaskId": task_id} for task_id in self._tasks]}

    def get_ml_task(self, mltask_id: str) -> _FakeMLTask:
        return self._tasks[mltask_id]


class _FakeProject:
    def __init__(self, items: list[dict], analyses_map: dict[str, _FakeAnalysis]):
        self._items = items
        self._analyses = analyses_map

    def list_analyses(self) -> list[dict]:
        return self._items

    def get_analysis(self, analysis_id: str) -> _FakeAnalysis:
        return self._analyses[analysis_id]


def _rows_from_columnar(payload: dict) -> list[dict]:
    table = payload["analyses"]
    columns = table["columns"]
    return [dict(zip(columns, row)) for row in table["rows"]]


def _install(monkeypatch, project: _FakeProject) -> None:
    monkeypatch.setattr(
        ml_analyses, "get_dss_client", lambda: FakeDSSClient({"PROJ": project})
    )


def test_list_ml_analyses_skips_analyses_without_ml_tasks(monkeypatch):
    project = _FakeProject(
        items=[
            {"analysisId": "empty_a", "inputDataset": "ds_a"},
            {"analysisId": "valid_a", "inputDataset": "ds_b"},
        ],
        analyses_map={
            "empty_a": _FakeAnalysis("empty_a", "Prepare Only", {}),
            "valid_a": _FakeAnalysis(
                "valid_a",
                "Churn Model",
                {"task_1": _FakeMLTask(_FakeMLTaskSettings(target_variable="churn"))},
            ),
        },
    )
    _install(monkeypatch, project)

    result = json.loads(
        asyncio.run(ml_analyses.list_ml_analyses("PROJ", FakeContext()))
    )
    rows = _rows_from_columnar(result)

    assert len(rows) == 1
    assert rows[0]["analysis_id"] == "valid_a"
    assert rows[0]["analysis_name"] == "Churn Model"
    assert rows[0]["mltask_id"] == "task_1"
    assert rows[0]["target_column"] == "churn"


def test_list_ml_analyses_includes_all_tasks_in_multi_task_analysis(monkeypatch):
    project = _FakeProject(
        items=[{"analysisId": "multi_a", "inputDataset": "ds_multi"}],
        analyses_map={
            "multi_a": _FakeAnalysis(
                "multi_a",
                "Multi-Task Lab",
                {
                    "task_1": _FakeMLTask(
                        _FakeMLTaskSettings(
                            task_type="PREDICTION", target_variable="y1"
                        )
                    ),
                    "task_2": _FakeMLTask(
                        _FakeMLTaskSettings(
                            task_type="CLUSTERING",
                            prediction_type="CLUSTERING",
                            target_variable=None,
                        )
                    ),
                },
            ),
        },
    )
    _install(monkeypatch, project)

    result = json.loads(
        asyncio.run(ml_analyses.list_ml_analyses("PROJ", FakeContext()))
    )
    rows = _rows_from_columnar(result)

    assert len(rows) == 2
    assert [row["mltask_id"] for row in rows] == ["task_1", "task_2"]
    assert [row["analysis_id"] for row in rows] == ["multi_a", "multi_a"]
    assert [row["task_type"] for row in rows] == ["PREDICTION", "CLUSTERING"]
    assert [row["target_column"] for row in rows] == ["y1", None]


def test_list_ml_analyses_handles_empty_project_and_none_ml_tasks(monkeypatch):
    project = _FakeProject(
        items=[{"analysisId": "none_a", "inputDataset": "ds_a"}],
        analyses_map={
            "none_a": _FakeAnalysis(
                "none_a", "No Tasks Key", {}, raw_ml_tasks={"mlTasks": None}
            ),
        },
    )
    _install(monkeypatch, project)

    result = json.loads(
        asyncio.run(ml_analyses.list_ml_analyses("PROJ", FakeContext()))
    )
    assert _rows_from_columnar(result) == []


def test_list_ml_analyses_filters_by_input_dataset(monkeypatch):
    project = _FakeProject(
        items=[
            {"analysisId": "a1", "inputDataset": "ds_1"},
            {"analysisId": "a2", "inputDataset": "ds_2"},
        ],
        analyses_map={
            "a1": _FakeAnalysis(
                "a1",
                "A1",
                {"t1": _FakeMLTask(_FakeMLTaskSettings(target_variable="y1"))},
            ),
            "a2": _FakeAnalysis(
                "a2",
                "A2",
                {"t2": _FakeMLTask(_FakeMLTaskSettings(target_variable="y2"))},
            ),
        },
    )
    _install(monkeypatch, project)

    result = json.loads(
        asyncio.run(
            ml_analyses.list_ml_analyses("PROJ", FakeContext(), input_dataset="ds_2")
        )
    )
    rows = _rows_from_columnar(result)

    assert len(rows) == 1
    assert rows[0]["analysis_id"] == "a2"
    assert rows[0]["input_dataset"] == "ds_2"
