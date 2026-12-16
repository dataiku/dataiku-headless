# Streamable HTTP deployment

> [!WARNING]
> Deploying the Dataiku Headless MCP server over Streamable HTTP is not officially
> supported by Dataiku.

Streamable HTTP runs Dataiku Headless as a centrally managed service, rather than
as a local process on each user's computer. An infrastructure administrator deploys
the MCP server on a host that users can reach, exposes it through HTTPS, and gives
it network access to one or more Dataiku instances.

The administrator also configures OAuth and a catalog of those Dataiku instances.
Authenticated users can select an instance from the catalog, but cannot add or
delete entries. The MCP server does not store Dataiku API keys: it forwards the
identity provider's ID token to Dataiku, which applies the user's normal permissions.

The instance catalog is not an authorization list: any authenticated user can
select an entry, and Dataiku decides what that user may do. `configure_instance` and
`delete_instance` are therefore disabled in HTTP mode.

Clients sign in through their identity provider when connecting from an agent
harness such as Codex or Claude.

| | Stdio | Streamable HTTP |
| --- | --- | --- |
| Deployment | Local process started by a plugin | Shared remote service |
| MCP authentication | Local process boundary | OAuth access token |
| Dataiku authentication | API key or Code Studio ticket | Provider ID token |
| Active instance | Process-wide | Selected per authenticated user |
| Local file operations | Can read/write workstation paths | Cannot access caller workstation paths |

Streamable HTTP runs on the shared server, not the user's workstation. Tools that
need a caller-supplied local path—such as local CSV export, file upload,
project-library writes, or local plugin sources—are unavailable. Follow the
object-specific skill guidance for supported HTTP alternatives.

## How a request reaches Dataiku

1. The client starts an OAuth login with the MCP server, which redirects the user
   to the configured identity provider and handles the callback.
2. The MCP server verifies the provider's ID token and gives the client an MCP
   access token for subsequent requests.
3. For each tool call, the server identifies the user and resolves the Dataiku
   instance they selected.
4. For calls to Dataiku, the server sends the verified provider ID token.
5. Dataiku verifies the token, maps its identity to an existing Dataiku user, and
   applies that user's normal permissions.

Configure every Dataiku instance in the catalog to trust the same identity
provider and OAuth client. Headless renews credentials when the provider supplies
a usable refresh token; otherwise, users must sign in again when their ID token
expires.

## Deploy the server

### Prepare the host and authentication

Before starting, prepare:

- a server with DNS and HTTPS, either directly or through a reverse proxy;
- network access from that server to the identity provider and every configured
  Dataiku URL;
- an OIDC web application with a client ID and secret, following the
  [identity-provider setup](#identity-provider-setup); and
- [JWT trust configured](#configure-dataiku-to-trust-provider-id-tokens) on each
  Dataiku instance, which requires administrator access.

If using a reverse proxy, forward the original scheme and host. Route the whole
public origin to the MCP server: OAuth metadata, login, callback, consent, and token
endpoints are served outside the configured MCP path.

### Create the configuration

Copy the configuration example, then restrict the settings file because it
contains an OAuth client secret:

```bash
mkdir -p ~/.dataiku
cp .dataiku/http-config.json.example ~/.dataiku/http-config.json
chmod 600 ~/.dataiku/http-config.json
```

Edit `~/.dataiku/http-config.json` with your public URL, identity-provider
credentials, and Dataiku instances:

```json
{
  "server": {
    "host": "127.0.0.1",
    "port": 8000,
    "path": "/mcp",
    "public_url": "https://mcp.example"
  },
  "auth": {
    "issuer": "https://idp.example",
    "client_id": "replace-with-client-id",
    "client_secret": "replace-with-secret",
    "scopes": ["openid", "email"]
  },
  "dss_instances": {
    "prod": {
      "url": "https://dataiku.example",
      "instance_type": "automation"
    }
  }
}
```

The settings file has three sections:

- `server`: set the listening address and port, `path` to `/mcp`, and `public_url`
  to the public HTTPS origin, such as `https://mcp.example`. Clients connect to
  `https://mcp.example/mcp`; the provider redirects back to
  `https://mcp.example/auth/callback`.
- `auth`: enter the provider's `issuer` and the web application's `client_id` and
  `client_secret`. Login `scopes` default to `openid email`; include `openid` and
  any additional scopes needed for user mapping or refresh access. Provider-specific
  login options go in `extra_authorize_params`, as described below.
- `dss_instances`: add each Dataiku URL users may select and its `instance_type`:
  `design`, `automation`, `deployer`, `govern`, or `agent-management`.
  Govern profiles support discovery only over HTTP; executing Govern operations
  requires stdio.

### Start the server

From the repository directory, run:

```bash
uv run --quiet --locked --script runtime/run_mcp.py --transport http
```

Use `--settings-path PATH` to select a configuration file other than
`~/.dataiku/http-config.json`. Restart the server after changing its configuration.

Headless creates `~/.dataiku/http-config.state.json` to store users' instance
selections. With a custom settings file, the state file sits beside it with the
suffix replaced by `.state.json`; use `--state-path PATH` to choose another
location. The state directory must be writable by the server. The configuration
file can remain read-only.

Run one Headless process per settings and state file. Processes that share a
state file overwrite each other's instance selections.

## Distribute the interactive OAuth plugin

The public `headless` marketplace plugin starts its own stdio server and
must not be installed for this mode.

1. Render the customer-specific plugin with the deployed server's public MCP URL:

```bash
uv run python scripts/build_http_plugin.py \
  --url https://mcp.customer.example/mcp \
  --output ./dataiku-headless-http
```

2. Add the rendered directory to the organization's enterprise/private marketplace
   or normal plugin distribution channel. Add `--zip` to the command to create
   `./dataiku-headless-http.zip` when that channel accepts ZIP artifacts.
3. Users install the rendered `headless-http` plugin. Its setup skill completes
   OAuth, chooses an administrator-managed instance, and verifies access.

## Identity-provider setup

Create a confidential OIDC web application and register
`<public-url>/auth/callback` as its redirect URI. Configure the provider to sign ID
tokens with RS256. Headless discovers the provider's endpoints and signing keys
from its issuer URL.

### Google

1. Create a **Web application** OAuth client in Google Auth Platform and configure
   the consent screen and audience for your users.
2. Add the redirect URI and copy the client ID and secret into `auth`.
3. Set `issuer` to `https://accounts.google.com` and request `openid email`.
4. To request refresh access, add
   `"extra_authorize_params": {"access_type": "offline"}` to `auth`.
   If Google requires renewed consent to issue a refresh token, include
   `"prompt": "consent"` in that object. Remove that option and restart once it is no longer
   needed; it prompts users on every login while configured.

See [Google OpenID Connect](https://developers.google.com/identity/openid-connect/openid-connect).

### Microsoft Entra ID

In **Microsoft Entra admin center → App registrations**:

1. Create a single-tenant registration for the MCP server.
2. Under **Authentication**, add `<public-url>/auth/callback` as a **Web** redirect
   URI.
3. Under **Certificates & secrets**, create a client secret and store its value
   securely for the MCP settings file.
4. Set `issuer` to `https://login.microsoftonline.com/<tenant-id>/v2.0` and use the
   registration's Application (client) ID and secret in `auth`.
5. Request `openid email profile`, adding `offline_access` for refresh access.

Choose a claim that matches your Dataiku users: Entra's `sub` is specific to the
application, and `email` may be absent. See Microsoft's [ID-token claims reference](https://learn.microsoft.com/en-us/entra/identity-platform/id-token-claims-reference)
and [offline access guidance](https://learn.microsoft.com/en-us/entra/identity-platform/scopes-oidc#the-offline_access-scope).

### Okta

1. Create an **OIDC Web Application**, enable Authorization Code, and add the
   redirect URI.
2. Set `issuer` to your org authorization server, such as
   `https://YOUR-ORG.okta.com`, and use the application's client ID and secret.
   If using a custom authorization server, use its issuer URL instead.
3. Request `openid email profile` as needed. For refresh access, also request
   `offline_access` and enable **Refresh Token** as an application grant.

See [Okta authorization servers](https://developer.okta.com/docs/concepts/auth-servers/)
and [refresh-token configuration](https://developer.okta.com/docs/guides/refresh-tokens/main/).

### Keycloak

1. Create a confidential OpenID Connect client, enable **Standard Flow**, and add
   the redirect URI.
2. Set `issuer` to `https://auth.example/realms/<realm>` and use the client's ID
   and secret.
3. Include the `email` and `profile` client scopes and claim mappers needed for
   Dataiku user mapping.

Ordinary refresh follows the realm's session policy. Request `offline_access`
only when you need offline sessions that can outlive the user's login session.
See [Keycloak clients and session settings](https://www.keycloak.org/docs/latest/server_admin/).

## Configure Dataiku to trust provider ID tokens

Configure each Dataiku instance with values from the identity provider's ID token:

| Dataiku setting | Purpose |
| --- | --- |
| Issuer | Must exactly match the token's `iss` claim |
| JWKS URI | Supplies the public keys used to verify its signature |
| Audience | The web application's client ID |
| Scope | Leave empty for ID tokens |
| Alternative subject claim | Selects a claim other than `sub` for user mapping |
| Subject match | Chooses whether the claim matches the Dataiku user's login or email |

From a jupyter notebook in Dataiku, an administrator can update `jwtAuthSettings`
through general settings. Record the previous value before saving. This example
uses Google and matches the token's `email` claim to existing Dataiku users:

```python
import dataiku

admin = dataiku.api_client()
settings = admin.get_general_settings()
raw = settings.get_raw()
previous = dict(raw.get("jwtAuthSettings") or {})

raw["jwtAuthSettings"] = {
    **previous,
    "enabled": True,
    "issuer": "https://accounts.google.com",
    "keysFormat": "JWKS_URI",
    "jwksUri": "https://www.googleapis.com/oauth2/v3/certs",
    "audience": "replace-with-client-id.apps.googleusercontent.com",
    "scope": "",
    "alternativeSubjectClaimKey": "email",
    "subjectMatch": "EMAIL",
}

settings.save()
```

For another provider, use its issuer, signing-key URL, and client ID. The signing-key
URL is the `jwks_uri` in its OIDC discovery document.

`alternativeSubjectClaimKey` chooses the token claim; `subjectMatch` chooses the
Dataiku user field: `LOGIN` or `EMAIL`. Without an alternative claim, Dataiku uses
`sub`. Choose a claim present in your users' ID tokens that matches their existing
Dataiku accounts. For email mapping, ensure the provider verifies users' email
addresses. Headless and Dataiku both reject tokens whose audience does not match
the configured client ID.

## Verify the deployment

Sign in from a client, run `list_instances`, select an instance with
`switch_instance`, and check `get_current_instance`. Run a read operation supported
by that instance type and confirm Dataiku sees the intended user and permissions.
Repeat for each configured instance, and check that users can renew their session
or sign in again when it expires.
