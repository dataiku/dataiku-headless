# Code mode

Use this guide when the Dataiku server exposes `search` and `execute`. Follow the usual object and Cobuild guides. Call every tool they name through `await call_tool(name, params)` inside `execute`. Each script starts fresh. Scripts cannot call `switch_instance`; pass a configured profile name as `instance` to `execute`. It selects that profile as `switch_instance` would, and pins it for the whole script.

## Discover and inspect

Always search before the first call to a tool whose signature you have not seen. Search with exact names from a guide or keywords such as `dataset columns`. Request related names together, for example `list_datasets list_recipes`. An empty query lists names by module. On a near miss, search for the suggested name to see its signature.

Read the parameter names, types and defaults. A JSON-valued string argument needs serialized JSON. The arrow shows known decoded fields, `?` means optional, and `...` omits detail. Set `access="read"` on each read script. Both write and destructive effects require `access="write"`. Read stored dataset metrics with `refresh=False`. The default refresh computes and stores metrics.

Exact `{columns, rows}` tables become lists of row dictionaries, also when nested. Other envelopes keep their keys. For example, `get_dataset_info` has top-level `columns`, while `get_dataset_sample` returns column names and positional rows along with sampling metadata. When unsure, inspect one result before looping. Index required fields directly. A fallback such as `.get("columns", [])` can turn a wrong field into a plausible count of zero.

## Read and reduce

After discovering both signatures, gather independent reads and count only the rows matching the requested predicates. Substitute the project from the task.

```python
import asyncio
project = {"project_key": "EXAMPLE"}
datasets, recipes = await asyncio.gather(
    call_tool("list_datasets", project),
    call_tool("list_recipes", project),
)
return {"shared_datasets": sum(1 for row in datasets if row["shared"]),
        "python_recipes": sum(1 for row in recipes if row["type"] == "python")}
```

Use ordinary functions, loops and comprehensions. Keep scripts class-free. The pinned Monty runtime supports `asyncio.gather`, `json`, `re` and `collections.Counter`. Third-party imports and the host Python environment are unavailable. Use the Dataiku tools for I/O.

## Deployer and Govern operations

Operation IDs such as `deployer.list_stages` or `govern.get_artifact` are `operation_id` arguments, not tool names. Search `deployer` or `govern` for the listing route, or an exact ID for its describe and run route. Inside a script on a matching profile, `search_operations` lists IDs, `describe_operation` returns the schema and example, and `run_read_operation` or `run_write_operation` runs the ID with an `arguments` object. Filter listings in the script. The full Govern listing exceeds the output limit.

```python
execute(access="read", instance="GOVERN_PROFILE", code="""
found = await call_tool("search_operations", {"domain": "govern", "query": "signoff"})
return [(op["operation_id"], op["effect"]) for op in found["operations"]]
""")
```

The [operations guide](operations.md) covers checks, redacted values and recovery.

## Write once and verify

Do one authorized write per script and return the IDs you need to verify it. Verify in a separate read script. Substitute actual selected names and returned IDs for the placeholders below. For a requested build, first check for an existing job as described in the [jobs guide](jobs.md).

```python
execute(access="write", code="""
job = await call_tool("build_datasets", {"project_key": "EXAMPLE", "dataset_names": ["OUTPUT"]})
return {"job_id": job["job_id"], "status": job["status"]}
""")
execute(access="read", code="""
return await call_tool("get_job_status", {"project_key": "EXAMPLE", "job_id": "JOB_ID"})
""")
```

If the job ID is missing, inspect recent jobs before considering another build.

For project construction, follow the [Cobuild guide](cobuild.md) and reuse a retained conversation. Starting a conversation, sending a message and answering a question or confirmation each take their own write script. The message result is the turn, with its IDs, status and any question or confirmation. Poll a pending turn with its exact IDs in a read script, and inspect questions or confirmations before answering. Verify the saved asset using the object guide.

```python
execute(access="write", code="""
conversation = await call_tool("start_cobuild_conversation", {"project_key": "EXAMPLE"})
return conversation["conversation_id"]
""")
execute(access="write", code="""
return await call_tool("send_cobuild_message", {
    "project_key": "EXAMPLE", "conversation_id": "CONVERSATION_ID",
    "message": "USER_REQUEST", "allow_edit_project": True,
})
""")
execute(access="read", code="""
return await call_tool("get_cobuild_turn_status", {
    "project_key": "EXAMPLE", "conversation_id": "CONVERSATION_ID", "turn_id": "TURN_ID",
})
""")
```

Stop batching when a result needs inspection, a write needs approval, a result is truncated, or the next choice depends on a job, question or confirmation. Keep parallel read groups small enough to finish within the script budget. Each script allows 200 calls, 30 seconds of sandbox computation, 100 MB of memory, and 660 seconds elapsed. After an error check completed calls and writes with an unknown outcome. Prior writes persist and an interrupted request can still take effect. Recover the exact job, turn or asset before retrying a write.
