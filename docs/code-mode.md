# Optional code mode

Set `DKU_MCP_CODE_MODE=1` on the stdio or HTTP server and restart. Set the client tool timeout to at least 660 seconds. Unset the flag and restart to restore the direct catalog.

| Tool | Purpose |
| --- | --- |
| `search(query, limit=8)` | Get signatures, effects and known result shapes. Batch exact names, use keywords or pass an empty query for the index. A product group or exact operation ID leads to the existing registry tools. |
| `execute(code, access, instance=None)` | Call tools with `await call_tool(name, params)` and return the answer. Each script declares `read` or `write` access. An explicit instance name selects the configured profile and pins it for the script. It stays selected for later calls. |

The [code mode guide](../skills/dataiku-headless/references/code-mode.md) shows how to reduce reads, use the operation registry and recover a write. Scripts receive decoded JSON, including row dictionaries for columnar tables. A script that returns `None` supplies its captured prints as output, or JSON `null` if it printed nothing. Empty sequences return `[]`.

## Limits and approvals

- Each fresh sandbox allows 200 tool calls, 100 MB of memory, 30 seconds of sandbox computation and 660 seconds elapsed. Results over 20,000 characters include `truncated: true`, the size, limit and a preview.
- Each nested call passes through the usual request middleware with the caller's permissions and the pinned instance. Read access admits read-only calls, including stored dataset metrics with `refresh=False`. Write and destructive calls require write access. Scripts cannot call `switch_instance`, `search` or `execute`.
- Hosts approve the entire script through the destructive `execute` tool. Hosts with approval rules for individual direct tools need an equivalent script policy. Errors list completed calls and identify writes with an unknown outcome. A cancelled client request may receive no script result. Inspect its state before retrying.
