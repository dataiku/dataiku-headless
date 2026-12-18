# Devin desktop app

This guide covers installing and connecting Dataiku Headless in the Devin
desktop app.

## Before you start

Use a local Devin session. In the desktop app, select **Local**. This plugin
does not run in Devin Cloud sessions.

Have your Dataiku instance URL and personal API key ready. Do not paste the key
into the conversation. Dataiku Headless also needs network access to the instance
and [uv 0.12.0 or later](https://docs.astral.sh/uv/getting-started/installation/).
The setup flow checks for uv and, with your approval, can install it.

## Install

Open [Customize → Plugins](https://app.devin.ai/customize) in your browser and
choose **Myself**. Select **Add plugin → From repository** and enter
`https://github.com/dataiku/dataiku-headless`. Install the plugin.

Plugins installed at personal scope are also available in Devin Desktop when
you sign in with the same account. See [Devin’s plugin documentation](https://docs.devin.ai/product-guides/plugins.md).

## Connect to Dataiku

In Devin Desktop, start a new **Local** session and ask **Set up Dataiku
Headless**. Approve the MCP server URL prompt if Devin asks.

In the setup page, add an instance with a name, instance type, Dataiku URL, and personal
API key. Select the type that matches your node (Design, Automation, or Deployer). Find
your key in Dataiku under Profile & Settings → API keys. Keep the key in the setup page;
do not paste it into chat. Test the connection, save the instance, and select **Done**.
The profile stores credentials locally in plaintext with user-only file permissions. The
checkboxes to use the instance by default and switch to it after saving are selected by
default.

![Add a Dataiku instance, test the connection, and save it](../assets/installation/dataiku-instance-form.png)

Ask Devin to verify the connection or show the projects you can access.
Building or changing project logic requires a Design node with Cobuild available.

For multiple instances, certificate trust, or environment configuration, see
[Connecting to Dataiku](../connecting-to-dataiku.md).

[Back to the README](../../README.md)
