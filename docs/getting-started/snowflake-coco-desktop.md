# Snowflake CoCo desktop app

This guide covers installing and connecting Dataiku Headless in the Snowflake
CoCo desktop app.

## Before you start

Have your Dataiku instance URL and personal API key ready. Do not paste the key
into the conversation. Dataiku Headless also needs network access to the instance
and [uv 0.12.0 or later](https://docs.astral.sh/uv/getting-started/installation/).
The setup flow checks for uv and, with your approval, can install it.

CoCo records each prompt in your Snowflake account, including the agent's responses
and the inputs and outputs of its tool calls (see
[CoCo observability](https://docs.snowflake.com/en/user-guide/cortex-code/observability)).
Users who can read those records can see anything the agent read during a session.
Do not let CoCo open or print the saved profile file. If a key appears in a session,
revoke it in Dataiku and save a new one.

## Install

Open **Customize → Plugins → + → Add from GitHub**, enter
`dataiku/dataiku-headless`, and press **Enter**. Follow CoCo's installation
prompts.

![In Snowflake CoCo, open Customize and choose Add from GitHub](../assets/installation/snowflake-coco-desktop-1.png)

![Enter the Dataiku Headless GitHub repository](../assets/installation/snowflake-coco-desktop-2.png)

![Allow the setup actions in Snowflake CoCo](../assets/installation/snowflake-coco-desktop-3.png)

## Connect to Dataiku

When installation completes, start a new chat and ask **Set up Dataiku Headless**.

![Start setup in a new Snowflake CoCo chat](../assets/installation/snowflake-coco-setup-prompt.png)

Approve the MCP server URL prompt if CoCo asks. In the setup page, add an instance with
a name, instance type, Dataiku URL, and personal API key. Select the type that matches
your node (Design, Automation, or Deployer). Find your key in Dataiku under Profile &
Settings → API keys. Keep the key in the setup page; do not paste it into chat. Test the
connection, save the instance, and select **Done**. The profile stores credentials
locally in plaintext with user-only file permissions. The checkboxes to use the instance
by default and switch to it after saving are selected by default.

![Add a Dataiku instance, test the connection, and save it](../assets/installation/dataiku-instance-form.png)

Ask CoCo to verify the connection or show the projects you can access. Building
or changing project logic requires a Design node with Cobuild available.

For multiple instances, certificate trust, or environment configuration, see
[Connecting to Dataiku](../connecting-to-dataiku.md).

[Back to the README](../../README.md)
