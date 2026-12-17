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

"""Dataiku licensing status inspection."""

from typing import Annotated

from fastmcp import Context
from pydantic import Field

from ..instance_policy import ADMIN_POLICY
from ..server import mcp
from ..utils.dataiku_clients import get_dss_client
from ..utils.permissions import require_admin
from ..executors import run_blocking
from dataiku_mcp.utils.licensing import summarize_licensing_status
from dataiku_mcp.utils.serialization import compact_json


@mcp.tool(
    meta=ADMIN_POLICY,
    title="Get Licensing Status",
    annotations={
        "readOnlyHint": True,
        "destructiveHint": False,
        "openWorldHint": False,
    },
)
async def get_licensing_status(
    ctx: Context,
    include_profile_capabilities: Annotated[
        bool,
        Field(description="Adds per-profile permission flags; bloats the response."),
    ] = False,
) -> str:
    """Check license validity and profile capacity before assigning a profile. Admin only."""
    await require_admin()
    await ctx.info("Retrieving Dataiku licensing status...")

    def _run():
        return get_dss_client().get_licensing_status()

    status = await run_blocking(_run)
    return compact_json(
        summarize_licensing_status(status, include_profile_capabilities)
    )
