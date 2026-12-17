# Devin Local

This guide covers Dataiku Headless in Devin CLI and local sessions in Devin
Desktop. The plugin declares `platforms: ["local"]`; Devin Cloud sessions are
outside this support scope.

## Before you start

Install and sign in to [Devin CLI](https://docs.devin.ai/cli/index.md).
Dataiku Headless also requires [uv 0.12.0 or later](https://docs.astral.sh/uv/getting-started/installation/)
on the machine running Devin and network access from that machine to your Dataiku
instance, including your organization's VPN when needed.

Have your Dataiku URL and personal API key ready. Keep the key out of chat.

## Install from a checkout

Until Devin support is released and listed in the marketplace, install from a
checkout containing `.devin-plugin/plugin.json`:

```bash
devin plugins install --local /absolute/path/to/dataiku-headless
```

The local installation links to this directory, so keep the checkout on disk.
Start a new Devin session after installation. In Devin Desktop, select **Local**
for the session.

After this manifest is released, users can install the repository directly:

```bash
devin plugins install --local dataiku/dataiku-headless
```

This command installs on the current machine. The plugin's `platforms` field
also restricts activation to local sessions. See [Devin's plugin documentation](https://docs.devin.ai/cli/extensibility/plugins/overview.md)
for installation and platform behavior.

## Connect to Dataiku

Ask **Set up Dataiku Headless**, or invoke
`/dataiku-headless:dataiku-headless-setup`.

In the local setup page, add an instance with a name, instance type, Dataiku URL,
and personal API key. Select the type that matches your node: Design, Automation,
or Deployer. Find your key in Dataiku under Profile & Settings → API keys.
Test the connection, save the instance, and select **Done**. The profile stores
credentials locally in plaintext with user-only file permissions. The checkboxes
to use the instance by default and switch to it after saving are selected by
default.

Ask Devin to verify the active instance and show the projects you can access
(on Design or Automation). Building project logic requires a Design node with
Cobuild available.

If setup tools are unavailable, ask Devin to follow the setup skill's runtime
recovery steps. Native Devin installation, browser setup, and a live Dataiku tool
call must be smoke-tested before submitting the marketplace listing; automated
packaging checks alone do not verify these interactions.

For multiple instances, certificate trust, or environment configuration, see
[Connecting to Dataiku](../connecting-to-dataiku.md).

[Back to the README](../../README.md)
