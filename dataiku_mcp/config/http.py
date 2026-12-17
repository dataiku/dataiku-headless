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

"""Operator-managed HTTP settings and writable instance-selection state."""

import threading
from pathlib import Path

from pydantic import ValidationError

from .files import read_json_object, write_json_atomic
from .models import (
    DSSInstance,
    HTTPAuthConfig,
    HTTPConfig,
    HTTPServerConfig,
    HTTPSelectionState,
)


DEFAULT_SETTINGS_PATH = Path.home() / ".dataiku" / "http-config.json"

_settings_path: Path | None = None
_state_path: Path | None = None
_state_lock = threading.Lock()
_config: HTTPConfig | None = None
_user_selections: dict[str, dict[str, str]] | None = None


def set_settings_path(path: Path | None) -> Path:
    """Select the HTTP settings file for this server process."""
    global _config, _settings_path, _state_path, _user_selections
    _settings_path = path.expanduser() if path is not None else DEFAULT_SETTINGS_PATH
    _state_path = None
    _config = None
    _user_selections = None
    return _settings_path


def get_settings_path() -> Path:
    """Return the single operator-managed HTTP settings file."""
    return _settings_path if _settings_path is not None else DEFAULT_SETTINGS_PATH


def _load_config() -> HTTPConfig:
    path = get_settings_path()
    try:
        document = read_json_object(path, description="HTTP instance configuration")
    except FileNotFoundError as err:
        raise ValueError(
            f"HTTP instance configuration was not found at '{path}'."
        ) from err
    try:
        return HTTPConfig.model_validate(document)
    except ValidationError as err:
        raise ValueError(f"Invalid HTTP settings at '{path}': {err}") from None


def set_state_path(path: Path | None) -> Path:
    """Select the writable instance-selection state file."""
    global _state_path, _config, _user_selections
    _state_path = path.expanduser() if path is not None else None
    _config = None
    _user_selections = None
    return get_state_path()


def get_state_path() -> Path:
    """Default to a .state.json sibling of the selected settings file."""
    return (
        _state_path
        if _state_path is not None
        else get_settings_path().with_suffix(".state.json")
    )


def _load_state() -> HTTPSelectionState:
    path = get_state_path()
    try:
        document = read_json_object(path, description="HTTP selection state")
    except FileNotFoundError:
        return HTTPSelectionState()
    try:
        return HTTPSelectionState.model_validate(document)
    except ValidationError as err:
        raise ValueError(f"Invalid HTTP selection state at '{path}': {err}") from None


def _get_config() -> HTTPConfig:
    if _config is None:
        raise RuntimeError("HTTP configuration has not been initialized.")
    return _config


def initialize_config() -> None:
    """Load operator settings and selection state once for this process."""
    global _config, _user_selections
    if get_settings_path().resolve() == get_state_path().resolve():
        raise ValueError("HTTP settings and selection state must use different files.")
    config = _load_config()
    state = _load_state()
    _config = config
    _user_selections = state.user_selections


def get_auth_settings() -> HTTPAuthConfig:
    """Return validated HTTP authentication settings."""
    return _get_config().auth


def get_server_settings() -> HTTPServerConfig:
    """Return validated Streamable HTTP transport settings."""
    return _get_config().server


def get_instances_and_selections() -> tuple[
    dict[str, DSSInstance], dict[str, dict[str, str]]
]:
    """Return the cached HTTP catalog and user selections."""
    config = _get_config()
    if _user_selections is None:
        raise RuntimeError("HTTP configuration has not been initialized.")
    instances = {
        name: instance.to_instance(name)
        for name, instance in config.dss_instances.items()
    }
    selections = {
        issuer: dict(subjects) for issuer, subjects in _user_selections.items()
    }
    return instances, selections


def set_user_selection(issuer: str, subject: str, instance_name: str) -> None:
    """Persist an authenticated user's selected catalog instance."""
    global _user_selections
    for field_name, value in (("issuer", issuer), ("subject", subject)):
        if not isinstance(value, str) or not value:
            raise ValueError(f"HTTP user selection requires a non-empty {field_name}.")

    with _state_lock:
        if instance_name not in _get_config().dss_instances:
            raise ValueError(f"Unknown HTTP instance '{instance_name}'.")
        if _user_selections is None:
            raise RuntimeError("HTTP configuration has not been initialized.")
        selections = {
            selected_issuer: dict(subjects)
            for selected_issuer, subjects in _user_selections.items()
        }
        selections.setdefault(issuer, {})[subject] = instance_name
        state = HTTPSelectionState(user_selections=selections)
        write_json_atomic(get_state_path(), state.model_dump(mode="json"))
        _user_selections = state.user_selections
