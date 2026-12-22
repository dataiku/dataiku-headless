---
name: scenario-diagnostics
description: Dissect a Dataiku scenario diagnostics archive to find slow, CPU-heavy, or memory-heavy steps and Python recipes. Use when a user supplies a scenario diagnostics zip or asks why a scenario run was slow or costly.
---

# Scenario Diagnostics

A scenario diagnostics archive is the zip a user downloads from a scenario run. In DSS, open the scenario's **Last runs** page, select the run, and click **Download diagnosis**. The archive contains `run.json`, a subfolder per step, logs that DSS may compress as `*.log.gz`, and `localconfig.zip` configuration copies.

Headless tools and the Python SDK do not expose the download; it is a UI action. Ask the user for the downloaded file's local path and work from that file.

## Dissection helper

Run `./helpers/scenario_diagnostics.py` against the archive instead of unzipping, deleting, or decompressing files by hand. It uses only the standard library and reads the archive in memory:

- skips `localconfig.zip` copies of instance and project configuration
- decompresses `*.gz` logs and opens nested `.zip` archives (for example a job diagnosis inside a step folder)
- parses CRU completion records from both shapes found in logs: `Reporting completion of CRU:{...}` lines and `{"msgType": "compute-resource-usage-complete", ...}` messages
- skips CRU start/update records, malformed lines, and duplicate records repeated across log files

```bash
python3 <path-to-this-guide>/helpers/scenario_diagnostics.py DIAGNOSTICS.zip --json
```

`--json` prints the full structured report. Without it, a text report shows the same rankings and `--top N` limits each table. `--max-bytes` caps total decompressed bytes read; `truncated: true` means the cap stopped scanning before the archive ended.

## Reading the report

| Field | Meaning |
| --- | --- |
| `archive` | Scanned file count, unique CRU process records, byte-budget and malformed-line flags. |
| `metadata` | Parsed `run.json` or `run-summary.json`: scenario id, trigger type, step order. |
| `entries`, `ignored` | Archive contents and why entries were skipped. |
| `steps` | Per step folder: process counts, `peak_rss_mb`, `cpu_total_ms`, and `span_ms` from earliest start to latest end of its CRU processes. |
| `activities` | Processes grouped by job, activity, recipe, and CRU kind, with summed CPU time, peak RAM, and start-to-end duration. |
| `processes` | One record per unique CRU process, with its source log path. |
| `rankings` | Activity labels ordered by peak RAM, CPU time, and duration, plus the same three restricted to Python recipes. |

- `peak_rss_mb` comes from `localProcess.vmRSSPeakMB`, falling back to `vmHWMMB` then `vmRSSMB`; `peak_rss_field` names the field used.
- `cpu_total_ms` is `cpuTotalMS`, falling back to user plus system CPU time when only those are present. Compare it with `duration_ms`: CPU time close to wall duration indicates a CPU-bound process.
- `duration_ms` is CRU `endTime - startTime` and is absent when the record carries no end time.
- `recipe_name`, `recipe_type`, `activity_id`, and `job_id` attribute cost to a Flow object.
- `command` separates Python interpreters from Java and other processes.

## Workflow

1. Run the helper on the user's archive and read the Python rankings and step table first.
2. Report the worst Python activities with recipe name, job id, peak RAM, CPU time, and duration. Say which metric drives the ranking rather than treating one as overall.
3. Inspect each hotspot recipe with `get_recipe_settings` (confirm its name with `list_recipes` when needed). When the cost is not visible in code, read the matching log file from the archive the user supplied.
4. Tie each finding to an observable cost pattern: full-dataset reads where chunked reads fit, repeated reads inside loops, copying or concatenating DataFrames per iteration, row-wise `iterrows()`, Python UDFs applied to large data, or unbounded intermediate caches. State the metric each pattern explains.
5. Route recipe changes through `../cobuild.md` after confirming the target recipe and proposed change with the user.
6. To verify an optimisation, rerun the scenario and compare a fresh diagnostics archive on the same peak RAM, CPU time, and duration metrics for the changed recipe.

## Safety and privacy

- Diagnostics archives contain run logs and, in the skipped `localconfig.zip`, instance configuration such as connections and users. Keep the archive local and do not upload it to third-party services. Summarise metrics and short log excerpts instead of pasting logs wholesale.
- The helper never writes files. Do not extract the archive into the repository, project library, or a synced folder.
- Archive layout varies by run. Report only the entries the helper lists; do not assume fixed step folder names.

## Supporting Context

- Scenario execution and history: `../scenarios.md`
- Job status, waits, and logs: `../jobs.md`
- Recipe inspection and changes: `../recipes.md`, `../cobuild.md`
