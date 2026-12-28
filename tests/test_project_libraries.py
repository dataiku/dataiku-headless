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

"""Unit tests for project library tools in ``tools/project_libraries.py``."""

import asyncio
import json

import pytest

from dataiku_mcp.tools import project_libraries

from tests.utils.fakes import FakeContext, FakeDSSClient


class _FakeLibraryFile:
    def __init__(self, name: str, content: str):
        self.name = name
        self.children = None
        self._content = content

    def read(self) -> str:
        return self._content


class _FakeLibraryFolder:
    def __init__(self, name: str, children: list):
        self.name = name
        self.children = children

    def list(self):
        return list(self.children)


class _FakeLibrary:
    def __init__(
        self,
        root: _FakeLibraryFolder,
        files: dict[str, _FakeLibraryFile],
        folders: dict[str, _FakeLibraryFolder] | None = None,
    ):
        self.root = root
        self._files = files
        self._folders = folders or {}

    def get_file(self, path: str):
        return self._files.get(path)

    def get_folder(self, path: str):
        return self._folders.get(path)


class _FakeProjectGit:
    def list_libraries(self):
        return {"gitReferences": {}}


class _FakeLibraryProject:
    def __init__(self, library: _FakeLibrary):
        self._library = library

    def get_library(self):
        return self._library

    def get_project_git(self):
        return _FakeProjectGit()


def _install_fake_library(monkeypatch, project_key: str = "PROJ"):
    utils_py = _FakeLibraryFile("utils.py", "def target_symbol():\n    return 1\n")
    test_utils_py = _FakeLibraryFile(
        "test_utils.py", "def test_helper():\n    assert target_symbol() == 1\n"
    )
    private_py = _FakeLibraryFile("_private.py", "target_symbol = 1\n")
    loader_py = _FakeLibraryFile("loader.py", "target_symbol = 2\n")
    helpers_r = _FakeLibraryFile("helpers.R", "target_symbol <- function() { 1 }\n")
    root = _FakeLibraryFolder(
        "",
        [
            _FakeLibraryFolder("python", [utils_py, test_utils_py, private_py]),
            _FakeLibraryFolder("test_data", [loader_py]),
            _FakeLibraryFolder("R", [helpers_r]),
        ],
    )
    library = _FakeLibrary(
        root,
        {
            "/python/utils.py": utils_py,
            "/python/test_utils.py": test_utils_py,
            "/python/_private.py": private_py,
            "/test_data/loader.py": loader_py,
            "/R/helpers.R": helpers_r,
        },
    )
    client = FakeDSSClient({project_key: _FakeLibraryProject(library)})
    monkeypatch.setattr(project_libraries, "get_dss_client", lambda: client)


@pytest.mark.parametrize(
    ("file_glob", "expected_paths"),
    [
        (
            "",
            [
                "/python/utils.py",
                "/python/test_utils.py",
                "/python/_private.py",
                "/test_data/loader.py",
                "/R/helpers.R",
            ],
        ),
        (
            "*.py",
            [
                "/python/utils.py",
                "/python/test_utils.py",
                "/python/_private.py",
                "/test_data/loader.py",
            ],
        ),
        (
            "/python/*.py",
            ["/python/utils.py", "/python/test_utils.py", "/python/_private.py"],
        ),
        (
            "*/python/*.py",
            ["/python/utils.py", "/python/test_utils.py", "/python/_private.py"],
        ),
        (
            "*python*",
            ["/python/utils.py", "/python/test_utils.py", "/python/_private.py"],
        ),
        (
            "python/*.py",
            ["/python/utils.py", "/python/test_utils.py", "/python/_private.py"],
        ),
        ("utils.py", ["/python/utils.py"]),
        ("test_*.py", ["/python/test_utils.py"]),
        (
            "[!_]*.py",
            ["/python/utils.py", "/python/test_utils.py", "/test_data/loader.py"],
        ),
        ("/utils.py", []),
    ],
)
def test_search_project_library_file_glob(monkeypatch, file_glob, expected_paths):
    _install_fake_library(monkeypatch)
    result = json.loads(
        asyncio.run(
            project_libraries.search_project_library(
                "PROJ", "target_symbol", FakeContext(), file_glob=file_glob
            )
        )
    )
    matches = result["matches"]
    matched_paths = [row[0] for row in matches["rows"]]
    assert matched_paths == expected_paths
    assert result["truncated"] is False


@pytest.mark.parametrize(
    ("file_glob", "expected_paths"),
    [
        ("python/pkg/*.py", ["/python/pkg/utils.py"]),
        ("pkg/*.py", []),
        ("/python/pkg/*.py", ["/python/pkg/utils.py"]),
        ("*.py", ["/python/pkg/utils.py"]),
        ("utils.py", ["/python/pkg/utils.py"]),
    ],
)
def test_search_project_library_file_glob_with_scoped_path(
    monkeypatch, file_glob, expected_paths
):
    nested_utils = _FakeLibraryFile("utils.py", "def target_symbol():\n    return 1\n")
    pkg_folder = _FakeLibraryFolder("pkg", [nested_utils])
    python_folder = _FakeLibraryFolder("python", [pkg_folder])
    root = _FakeLibraryFolder("", [python_folder])
    library = _FakeLibrary(
        root,
        {"/python/pkg/utils.py": nested_utils},
        folders={"/python": python_folder, "/python/pkg": pkg_folder},
    )
    client = FakeDSSClient({"PROJ": _FakeLibraryProject(library)})
    monkeypatch.setattr(project_libraries, "get_dss_client", lambda: client)

    result = json.loads(
        asyncio.run(
            project_libraries.search_project_library(
                "PROJ",
                "target_symbol",
                FakeContext(),
                path="/python",
                file_glob=file_glob,
            )
        )
    )
    matches = result["matches"]
    matched_paths = [row[0] for row in matches["rows"]]
    assert matched_paths == expected_paths
    assert result["truncated"] is False
