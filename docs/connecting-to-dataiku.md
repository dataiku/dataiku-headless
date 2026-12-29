# Connecting to Dataiku

For harness-specific installation and first-connection steps, choose a guide in
the [installation index](installation.md). This page covers additional instance,
credential, and certificate configuration.

Inside a Code Studio, the hosting Dataiku instance is discovered automatically
using its injected API ticket. No personal API key or manual connection setup is
needed.

The instance management page and MCP tools keep API keys and Code Studio tickets
out of the agent conversation. Reading credential files (saved profiles or
`.env`) or key/ticket environment values through an agent can expose them in its
conversation and logs. Use the instance management page for saved credentials.

## Manage saved instances

Ask your agent to **Manage Dataiku instances** to open the instance management
page in your browser. You can add, edit, delete, or switch instances and choose
a startup default. Test the connection when supported, save your changes, and
select **Done**. Ask the agent to verify the active instance before continuing
your work.

Saved credentials stay hidden on the instance management page. Environment and
Code Studio instances are read-only.

## HTTPS certificate trust

Dataiku Headless uses the operating system certificate store for HTTPS
connections, including connection tests on the instance management page.
Corporate CAs trusted on the machine running Dataiku Headless are trusted
automatically; no CA-bundle environment variable is needed. In a container or
remote deployment, the CA must be trusted inside that environment.

Keep **Skip certificate verification** unchecked. If a saved profile previously
disabled verification, edit it on the instance management page, uncheck that
option, and test and save the connection again.

## Where configuration lives

**Saved profiles.** The instance management page stores named instances and a
`default_instance` in a JSON file with user-only (0600) permissions. Credentials
are stored in plaintext. Use `--settings-path PATH` to select the file;
otherwise, the server uses:

1. An existing `./.dataiku/stdio-config.json` in the server's working directory.
2. `~/.dataiku/stdio-config.json` otherwise.

Add multiple instances through the instance management page or edit the file using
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

Settings load at startup. Changes through the instance management page or
instance tools refresh the saved profiles immediately; manual file edits and
environment changes require a restart.

[Back to the README](../README.md)
