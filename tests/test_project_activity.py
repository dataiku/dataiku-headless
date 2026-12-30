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

"""Project-wide activity comes from timelines, never project-object tags."""

import asyncio
import json
import threading

import pytest

from dataiku_mcp.tools import projects


class Context:
    async def info(self, _message):
        pass


class Project:
    def __init__(self, timeline, metadata=None, error=None):
        self.timeline = timeline
        self.metadata = metadata or {
            "description": "Project description",
            "tags": ["demo"],
        }
        self.error = error
        self.timeline_calls = []

    def get_timeline(self, *, item_count):
        assert threading.current_thread() is not threading.main_thread()
        self.timeline_calls.append(item_count)
        if self.error:
            raise self.error
        return self.timeline

    def get_metadata(self):
        assert threading.current_thread() is not threading.main_thread()
        return self.metadata


@pytest.fixture
def client(monkeypatch):
    class Client:
        def __init__(self):
            self.projects = {
                "ONE": Project(
                    {"lastModifiedOn": 200, "lastModifiedBy": {"login": "asset-editor"}}
                ),
                "TWO": Project(
                    {"lastModifiedOn": 300, "lastModifiedBy": {"login": "colleague"}}
                ),
            }
            self.rows = [
                {
                    "projectKey": "ONE",
                    "name": "First",
                    "ownerLogin": "owner",
                    "ownerDisplayName": "Owner Name",
                    "shortDesc": "Retail analysis",
                    "versionTag": {
                        "lastModifiedOn": 1,
                        "lastModifiedBy": {"login": "project-editor"},
                    },
                },
                {
                    "projectKey": "TWO",
                    "name": "Second",
                    "ownerLogin": "another",
                    "shortDesc": "Other work",
                },
            ]
            self.factory_calls = 0

        def list_projects(self):
            assert threading.current_thread() is not threading.main_thread()
            return self.rows

        def get_project(self, key):
            assert threading.current_thread() is not threading.main_thread()
            return self.projects[key]

    instance = Client()

    def get_client():
        assert threading.current_thread() is not threading.main_thread()
        instance.factory_calls += 1
        return instance

    monkeypatch.setattr(projects, "get_dss_client", get_client)
    return instance


def listing(**kwargs):
    payload = json.loads(asyncio.run(projects.list_projects(Context(), **kwargs)))
    table = payload["projects"]
    return table["columns"], [dict(zip(table["columns"], row)) for row in table["rows"]]


def test_default_listing_is_discovery_only_without_misleading_activity(client):
    columns, rows = listing()
    assert [row["projectKey"] for row in rows] == ["ONE", "TWO"]
    assert "lastModifiedOn" not in columns
    assert "lastModifiedBy" not in columns
    assert all(not project.timeline_calls for project in client.projects.values())


def test_activity_search_filters_before_reading_timelines(client):
    _, rows = listing(search="FIRST", include_activity=True)
    assert len(rows) == 1
    assert rows[0]["lastModifiedOn"] == 200
    assert rows[0]["lastModifiedBy"] == "asset-editor"
    assert rows[0]["activityAvailable"] is True
    assert client.projects["ONE"].timeline_calls == [1]
    assert client.projects["TWO"].timeline_calls == []
    assert client.factory_calls == 1


def test_listing_retains_other_projects_when_one_activity_read_fails(client):
    client.projects["ONE"].error = PermissionError("sensitive backend detail")
    _, rows = listing(include_activity=True)
    assert rows[0]["lastModifiedOn"] is None
    assert rows[0]["lastModifiedBy"] is None
    assert rows[0]["activityAvailable"] is False
    assert rows[1]["lastModifiedOn"] == 300
    assert rows[1]["lastModifiedBy"] == "colleague"
    assert rows[1]["activityAvailable"] is True
    assert "sensitive" not in json.dumps(rows)


@pytest.mark.parametrize("activity_available", [True, False])
def test_project_metadata_preserves_metadata_with_optional_activity(
    client, activity_available
):
    project = client.projects["ONE"]
    original = dict(project.metadata)
    if not activity_available:
        project.error = PermissionError("sensitive backend detail")
    result = json.loads(asyncio.run(projects.get_project_metadata("ONE", Context())))
    assert result == {
        **original,
        "lastModifiedOn": 200 if activity_available else None,
        "lastModifiedBy": "asset-editor" if activity_available else None,
        "activityAvailable": activity_available,
    }
    assert project.metadata == original
    assert project.timeline_calls == [1]
    assert client.factory_calls == 1


def test_project_timeline_returns_summary_and_compact_events(client):
    timeline = {
        "createdOn": 100,
        "createdBy": {
            "login": "creator",
            "displayName": "Creator",
            "email": "creator@example.com",
            "sourceType": "LOCAL_NO_AUTH",
        },
        "lastModifiedOn": 200,
        "lastModifiedBy": {
            "login": "editor",
            "displayName": "Editor",
            "email": "editor@example.com",
            "sourceType": "LOCAL_NO_AUTH",
        },
        "allContributors": [
            {"login": "creator", "email": "creator@example.com"},
            {"login": "editor", "sourceType": "LOCAL_NO_AUTH"},
        ],
        "items": [
            {
                "time": 200,
                "user": "editor",
                "action": "RECIPE_EDIT",
                "objectType": "RECIPE",
                "objectId": "prepare_data",
                "details": {},
            }
        ],
    }
    client.projects["ONE"].timeline = timeline
    for kwargs, created, modified in (({}, 0, 200), ({"item_count": 1}, 100, 0)):
        timeline.update(createdOn=created, lastModifiedOn=modified)
        result = json.loads(
            asyncio.run(projects.get_project_timeline("ONE", Context(), **kwargs))
        )
        assert result == {
            "createdOn": created or None,
            "lastModifiedOn": modified or None,
            "createdBy": {"login": "creator", "displayName": "Creator"},
            "lastModifiedBy": {"login": "editor", "displayName": "Editor"},
            "allContributors": ["creator", "editor"],
            "items": {
                "columns": ["time", "user", "action", "objectType", "objectId"],
                "rows": [[200, "editor", "RECIPE_EDIT", "RECIPE", "prepare_data"]],
            },
        }
    assert client.projects["ONE"].timeline_calls == [20, 1]
