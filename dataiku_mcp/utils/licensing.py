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

"""Compact licensing information shared by DSS and Govern."""

from datetime import datetime, timezone


def _profile_rows(status: dict, include_capabilities: bool) -> list[dict]:
    base = status.get("base", {})
    profile_limits = status.get("limits", {}).get("profileLimits", {})
    profiles = list(base.get("userProfiles", []))
    profiles.extend(sorted(set(profile_limits) - set(profiles)))

    rows = []
    for profile in profiles:
        profile_limit = profile_limits.get(profile, {})
        licensed = profile_limit.get("licensed", {})
        licensed_limit = licensed.get("licensedLimit")
        row = {
            "profile": profile,
            "licensed_limit": None if licensed_limit == -1 else licensed_limit,
            "unlimited": licensed_limit == -1,
            "direct_count": profile_limit.get("directCount", 0),
            "count_with_demoted_to": profile_limit.get("countWithDemotedTo", 0),
            "trials": profile_limit.get("trials", 0),
            "over_quota": profile_limit.get("overQuota", 0),
        }
        if include_capabilities:
            row["capabilities"] = {
                key: value for key, value in licensed.items() if key.startswith("may")
            }
        rows.append(row)
    return rows


def summarize_licensing_status(status: dict, include_capabilities: bool) -> dict:
    base = status.get("base", {})
    expires_at = datetime.fromtimestamp(base["expiresOn"] / 1000, tz=timezone.utc)

    return {
        "has_license": base.get("hasLicense", False),
        "valid": base.get("valid", False),
        "expired": base.get("expired", False),
        "expires_at": expires_at.isoformat().replace("+00:00", "Z"),
        "days_until_expiration": (expires_at - datetime.now(timezone.utc)).days,
        "profiles": _profile_rows(status, include_capabilities),
    }
