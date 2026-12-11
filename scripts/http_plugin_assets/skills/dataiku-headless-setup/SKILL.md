---
name: dataiku-headless-setup
description: Set up the organization-managed Dataiku Headless Streamable HTTP connection. Use when the user asks to install, connect, configure, or repair Dataiku Headless. Verify the remote MCP connection, complete OAuth when needed, then select and verify a Dataiku instance.
---

# Set Up Dataiku Headless

Use this workflow for the customer-managed Dataiku Headless Streamable HTTP service bundled with this plugin. The workstation does not run the server.

## Authenticate and verify access

1. Check whether the Dataiku MCP tools are available. If they are, run `list_instances`.
2. If the tools are unavailable, or `list_instances` reports that authentication is required, explain that the remote server needs OAuth login and ask whether the user wants to authenticate now.
3. Only after the user agrees, use the authentication flow for the current client:
   - Codex app or IDE extension: direct the user to **Settings → MCP servers → dku → Authenticate**.
   - Codex CLI: run `codex mcp login dku` when local commands are available; otherwise ask the user to run it.
   - Claude chat or Claude Desktop: direct the user to **Customize → Connectors → dku → Connect**.
   - Claude Code CLI: run `claude mcp login plugin:headless-http:dku` when local commands are available; otherwise ask the user to run it.
   - Claude Code desktop local session or IDE extension: direct the user to `/mcp`, then have them select `plugin:headless-http:dku` and authenticate.
4. Have the user complete the browser-based sign-in. Reload or restart the client if its tools do not reconnect, then retry `list_instances`.
5. HTTP catalogs are administrator-managed. If no instance is active, ask the user which listed instance to use and call `switch_instance`. Never call `configure_instance` or `delete_instance`.
6. Call `get_current_instance` to verify Dataiku access and capture the Dataiku version when available.
7. Call `list_projects` as a lightweight read-only permission check.

Report the active instance name and URL, Dataiku version when available, and whether the read check succeeded. For an OAuth, ID-token validation, or Dataiku identity-mapping failure, report the stage and direct the user to the Dataiku Headless administrator without requesting credentials.

The service uses provider ID tokens for Dataiku authentication. If login succeeds
but Dataiku rejects access, ask the service administrator to verify JWT trust and
user-claim mapping. Do not request tokens or client secrets in chat.
