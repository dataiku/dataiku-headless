# Connecting to Dataiku

For harness-specific installation and first-connection steps, choose a guide in
the [installation index](installation.md). This page covers additional instance,
credential, and certificate configuration.

Inside a Code Studio, the hosting DSS instance is discovered automatically using
its injected API ticket. No personal API key or setup popup is needed.

Saved API keys and Code Studio tickets are kept out of the agent conversation.

## Manage saved instances

Ask your agent to **Manage Dataiku instances** to reopen the local browser manager.
You can add, edit, delete, or switch instances and choose a startup default.
Test the connection when supported, save your changes, and select **Done**.
Ask the agent to verify the active instance before continuing your work.

Saved credentials stay hidden in the manager. Environment and Code Studio
instances are read-only.

## HTTPS certificate trust

Dataiku Headless uses the operating system certificate store for
HTTPS connections, including connection tests in the setup page. Corporate CAs
trusted on the machine running Dataiku Headless are trusted automatically; no
CA-bundle environment variable is needed. In a container or remote deployment,
the CA must be trusted inside that environment.

Keep **Skip certificate verification** unchecked. If a saved profile previously
disabled verification, edit it in the instance manager, uncheck that option, and
test and save the connection again.

## Where configuration lives

**Saved profiles.** The setup page stores named instances and a `default_instance`
in a JSON file with user-only (0600) permissions. Credentials are stored in
plaintext. Use `--settings-path PATH` to select the file; otherwise, the server uses:

1. An existing `./.dataiku/stdio-config.json` in the server's working directory.
2. `~/.dataiku/stdio-config.json` otherwise.

Add multiple instances through the setup page or edit the file using
[`.dataiku/stdio-config.json.example`](https://github.com/dataiku/dataiku-headless/blob/main/.dataiku/stdio-config.json.example).
Choose the instance type that matches the work you want to do: `design`,
`automation`, `deployer`, `govern`, or `agent-management`. A local Deployer on a
Design or Automation node requires a separate `deployer` profile for that URL.

**Environment override.** To select an explicit target, including inside a Code
Studio, set these three variables in your environment or copy
[`.env.example`](https://github.com/dataiku/dataiku-headless/blob/main/.env.example) to the repository-root `.env`:

```bash
DKU_DSS_URL=https://your-instance.dataiku.com
DKU_INSTANCE_TYPE=design
DKU_API_KEY=your-api-key
```

`DKU_INSTANCE_NAME` optionally names this target (default `dataiku-from-env`).
`DKU_NO_CHECK_CERTIFICATE=true` optionally disables its TLS verification.
Existing environment variables take precedence over values in `.env`.

**Startup selection.** The active instance is the first available source below:

1. The explicit environment target above.
2. The hosting instance when running inside a Dataiku Code Studio.
3. The saved profiles' `default_instance`.

Ask your agent to show or switch the active instance at any time. Environment instances
take precedence over profiles with the same name. The explicit target must have
a different name from `dataiku-from-code-studio` when both exist. Missing required
credentials or environment types, unsupported types, and duplicate environment names fail startup.

Settings load at startup. Changes through the setup page or instance tools refresh
the saved profiles immediately; manual file edits and environment changes require a restart.

## Cobuild response timeouts

Retained Cobuild messages, plan approval/detachment, and question/confirmation
answers use a **10-second connection timeout** and a **480-second socket-read
timeout**. The read limit measures socket inactivity, not total execution time.
It can expire during legitimate long runs and does not cancel work in Dataiku.

Set `DKU_COBUILD_READ_TIMEOUT_SECONDS` to a finite positive number of seconds in
the MCP server's environment (or the launcher's repository-root `.env`) to change
the read limit, then restart the server. This is separate from the existing
240-second inline MCP wait, after which callers poll a pending turn.

If a response is lost, truncated, or replaced by a gateway error (HTTP 408, 502,
503, or 504), Headless returns `outcome_unknown` and blocks editing, planning,
approvals, detachment, and answers. The agent inspects job statuses and saved
assets and waits for related active jobs/training. Only after independently
verifying every requested deliverable is complete may it send one read-only BUILD
message in the same conversation asking for the previous outcome. Missing,
incomplete, or unverified results prohibit a follow-up; continue bounded read-only
observation or report uncertainty. No UI check is required. A new message can
cancel an active Cobuild run even when project edit grants are unset.
This generates a new reply; it does not retrieve the exact missing message.
Never automatically resend the edit or infer idle state from a timeout or absence
of jobs. If the follow-up reports busy, requests input, fails, or times out again,
stop and report the uncertainty rather than repeating recovery requests.

[Back to the README](../README.md)
