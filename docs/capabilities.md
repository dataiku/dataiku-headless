# Optional code mode

Set `DKU_MCP_CODE_MODE=1` in the server environment and restart the MCP server.
Both stdio and HTTP then advertise two extra tools. All existing tools keep
their names, schemas and direct calling conventions.

| Tool | Purpose |
| --- | --- |
| `get_schema(tools)` | Get a map from the requested tool names to their input schemas. |
| `execute(code)` | Run sandboxed Python with `await call_tool(name, params)` and return a result. |

For example, this script summarizes two inventories in an identified project.
Replace `EXAMPLE` with the selected project's key.

```python
project = {"project_key": "EXAMPLE"}
datasets = await call_tool("list_datasets", project)
recipes = await call_tool("list_recipes", project)
return {"datasets": len(datasets["rows"]), "recipes": len(recipes["rows"])}
```

Scripts receive decoded JSON or plain text from tools. Use `return` for output.
Each script starts a fresh Monty sandbox with a 100 MB memory limit, 30 seconds
of sandbox execution time and up to 50 tool calls. Time spent waiting for tools
counts toward the separate 660-second script deadline. Configure the client's MCP
tool timeout to at least 660 seconds for long scripts.

A script can call every Dataiku tool, including writes and Cobuild. It cannot
start another script. Each nested call pins the then-selected instance and runs
the same permission checks, token exchange and argument validation as a direct
call. Keep the instance selection stable while a script is running.

Hosts see `execute` as potentially destructive. Approval applies to the whole
script, including deletes and overwrites. Completed writes persist after errors,
timeouts and cancellation. Check what changed before retrying. Recover jobs
and Cobuild turns by ID. Leave code mode off when each write needs its own host
approval.
