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
- skips CRU start/update records and malformed or excessively nested lines; flags oversized CRU candidates; merges duplicate completion records without double-counting, distinguishing resource kinds for ID-less records, favouring step-scoped provenance and retaining known values from other copies

```bash
python3 <path-to-this-guide>/helpers/scenario_diagnostics.py DIAGNOSTICS.zip --json
```

`--json` prints the full structured report. Add `--compact` for only the archive summary and top-ranking labels with CRU kinds and metric values, plus omission counts; omit it to inspect individual steps, activities and processes. `--top N` limits every ranking in JSON and every ranking table in text. `--max-bytes` caps bytes read from nested archives, text entries, and decompressed gzip logs; `truncated: true` means the cap stopped scanning before the archive ended.

## Reading the report

| Field | Meaning |
| --- | --- |
| `archive` | Scanned file count, unique CRU process records, byte-budget, malformed-line and oversized CRU candidate counts, and skipped/capped diagnostic entries (excluding configuration copies and OS metadata). |
| `metadata` | Only string `scenarioId` and `triggerType`, plus `steps` when it is a list of strings, from `run.json` or `run-summary.json`; no other metadata is emitted. Metadata exceeding the decoder nesting limit is skipped and reported in `ignored`. |
| `entries`, `ignored` | Archive contents and why entries were skipped. |
| `steps` | Per step folder: process counts, `peak_rss_mb`, `cpu_total_ms`, and `span_ms` from earliest start to latest end of its CRU processes. |
| `activities` | Processes grouped by job/activity identity and canonical CRU kind (explicit or inferred), using recipe as a fallback identifier if the pair is incomplete, with summed CPU time, peak RAM, and start-to-end duration. Without a job, activity or recipe identifier, each deduplicated CRU is reported independently. |
| `processes` | One record per unique CRU process, with its preferred source log path (values may also come from duplicate copies). ID-less copies with the same kind, job/activity, PID and start time deduplicate even if one omits the command. |
| `rankings` | Activity labels ordered by peak RAM, CPU time, and duration, plus the same three restricted to Python recipes; compact entries include kind and value. |
| `ranking_omissions` | Per ranking, counts of candidate activities without the measurement, and measured activities beyond the top limit. |

- `peak_rss_mb` comes from `localProcess.vmRSSPeakMB`, falling back to `vmHWMMB` then `vmRSSMB`; `peak_rss_field` names the field used; when duplicate copies provide different RSS fields, the preferred field in this order is retained independently of step provenance.
- `cpu_total_ms` is `cpuTotalMS`, falling back to documented `userTimeMS + systemTimeMS` (or the legacy `cpuUserTimeMS + cpuSystemTimeMS`). Both fallbacks add documented child user and system time when present. A missing process CPU value makes its activity and step CPU total unknown rather than zero; `cpu_measured_ms` is the subtotal of measured records (null if none), and `cpu_unmeasured_records` counts missing measurements. CPU rankings continue to exclude incomplete totals. Kubernetes consumption requires [cluster-level reporting](https://doc.dataiku.com/dss/latest/operations/compute-resource-usage-reporting.html).
- `duration_ms` is CRU `endTime - startTime` and is absent when the record carries no end time. Unknown CPU, RAM, or duration values are omitted from that metric's rankings rather than assigned an arbitrary rank. If any process is missing a start or end time, the aggregate duration or span is unknown.
- `recipe_name`, `recipe_type`, `activity_id`, and `job_id` attribute cost to a Flow object.
- Activity and fallback process identities are scoped by `context.projectKey` when available. Missing project metadata remains a separate unknown scope; it is not guessed from another record. Activity summaries include `project_key`, and ranking labels distinguish colliding job/activity or recipe labels across projects.
- Python rankings use the explicit recipe type (`python`, `pyspark`, or `cpython`) when available; the command name is a fallback only for missing recipe types. Visual recipes that launch Python are not ranked as Python code recipes.

## Workflow

1. Run the helper on the user's archive and read the Python rankings and step table first; use `--compact` only for concise ranking output.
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

### Read limits

The archive byte budget accounts for decompressed ZIP member bytes and, for gzip
members inside the ZIP, the additional inflated bytes. Nested archives count
towards the same budget. A gzip entry that cannot fit its compressed representation
plus at least one output byte is skipped; a stream reaching the limit before a
verified end is marked truncated. Corrupt members are reported in `ignored`.
Numbered uncompressed rotated `.log.N` entries are explicitly marked ignored.
