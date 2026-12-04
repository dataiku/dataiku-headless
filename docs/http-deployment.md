# Streamable HTTP deployment

Streamable HTTP runs Dataiku Headless as a centrally managed service, rather than
as a local process on each user's computer. An infrastructure administrator deploys
the MCP server on a host that users can reach, exposes it through HTTPS, and gives
it network access to one or more Dataiku instances.

The administrator configures authentication and a catalog of those Dataiku
instances. A trusted gateway can supply native Dataiku PATs/API keys per request;
OAuth deployments can exchange user tokens instead. The MCP server does not
persist provider credentials in either mode. Authenticated callers can select
catalog instances, but cannot add or delete entries.

Clients can authenticate through three paths:

- **Trusted gateway with native PATs:** the gateway uses a separate service key
  to authenticate to Headless and sends the selected user's Dataiku PAT in a
  dedicated header. This requires no identity provider or token exchange.
- **Interactive login:** the server redirects the user to the identity provider and
  handles the callback. This is the usual mode for interactive agent harnesses such
  as Codex and Claude.
- **Direct bearer token:** the calling application obtains an MCP access token and
  sends it with each request. This is useful for custom applications that manage
  OAuth themselves.

The OAuth paths use downstream token exchange. The gateway API-key path calls DSS
with the supplied native API key. Stdio continues to work as before.

| | Stdio | Streamable HTTP |
| --- | --- | --- |
| Deployment | Local process started by a plugin | Shared remote service |
| MCP authentication | Local process boundary | Gateway service key or OAuth access token |
| Dataiku authentication | API key | Per-request PAT or exchanged user access token |
| Active instance | Process-wide | Selected per authenticated user |
| Local file operations | Can read/write workstation paths | Cannot access caller workstation paths |

Streamable HTTP runs on the shared server, not the user's workstation. Tools that
need a caller-supplied local path—such as local CSV export, file upload,
project-library writes, or local plugin sources—are unavailable. Follow the
object-specific skill guidance for supported HTTP alternatives.

## Trusted gateway with forwarded API keys

This mode is for a trusted gateway such as Styr. It separates authentication of
the gateway from authentication to Dataiku. A Dataiku PAT is never accepted as the
gateway's MCP bearer credential. The shared service key grants trust to the
configured gateway to assert connection ownership; it is not distributed to users.

```json
{
  "server": {"host": "127.0.0.1", "port": 8000, "path": "/mcp"},
  "auth": {
    "provider": "gateway",
    "gateway_token": "<unique high-entropy service key, at least 32 characters>",
    "credential_header": "X-MCP-API-Key",
    "identity_header": "X-MCP-Connection"
  },
  "dss_instances": {
    "sandbox": {"url": "https://design.company.example", "instance_type": "design"},
    "production": {"url": "https://automation.company.example", "instance_type": "automation"}
  }
}
```

Generate a dedicated random service key, keep this settings file private, and
configure the same key in the gateway's secret store. Expose Headless only through
HTTPS. No `delegated_scope`, `delegated_audience`, identity provider, JWT trust
configuration or Dataiku API key belongs in this server configuration.

`credential_header` and `identity_header` are generic, configurable HTTP header
names. They must be distinct and cannot overwrite service authentication,
transport or instance-routing headers. Styr uses ordinary API-key delivery plus
optional service bearer authentication; there is no Dataiku-specific auth type.
Dataiku-specific behavior is limited to interpreting the supplied API key in its
SDK and routing to the selected instance.

With the example settings, the gateway sends on each tool request:

- `Authorization: Bearer <gateway service key>`
- `X-MCP-Connection: <64-character lowercase hex connection identity>`
- `X-Dataiku-Instance: <exact operator-managed catalog instance name>`
- `X-MCP-API-Key: <selected user's Dataiku PAT/API key>`

Headless verifies the service key using a constant-time digest comparison,
validates the connection identity and instance, applies tool policy, and binds
the PAT only for that request. DSS enforces the PAT's permissions. Concurrent
connections retain independent credentials and targets. The connection identity
scopes retained MCP state; it is a gateway assertion, not a Dataiku role. Styr
computes it from the authenticated account and connection ID rather than accepting
an arbitrary identity from agent tool arguments.

Missing headers, unknown targets and invalid service credentials fail closed.
OAuth deployments reject native PAT headers rather than mixing authentication
paths. Gateway API-key mode does not call a token-exchange endpoint. The service key is never
forwarded to DSS; the PAT is never used as Headless's service bearer token.
`switch_instance` remains unavailable on request-pinned connections.

## How an OAuth request reaches Dataiku

An access token's **audience** identifies the service allowed to accept it. Its
**scope** describes the access granted to the caller. The token sent to the MCP
server therefore cannot be sent directly to Dataiku: it has the wrong audience.

For each Dataiku-backed tool call:

1. The client obtains an MCP-audience access token, interactively or directly, and
   sends it to the MCP server.
2. The MCP server verifies its signature, issuer, audience, required scope, and
   expiry.
3. The server identifies the user and resolves the Dataiku instance they selected.
4. It asks the identity provider to exchange the MCP token for a **delegated token**
   whose audience and scope match that Dataiku instance.
5. Dataiku verifies the delegated token, maps its subject to a Dataiku user, and
   applies that user's normal Dataiku permissions.

## Choose OAuth client authentication

For an interactive Codex or Claude deployment, use **interactive login**. Set
`server.public_url`, configure `auth.interactive_login`, and distribute the
rendered HTTP plugin described below.

For a custom caller that manages its own OAuth, use a **direct bearer token**.
Remove `interactive_login` and make `server.public_url` optional. Configure the
service URL plus token acquisition and `Authorization: Bearer` delivery in that
custom caller's or organization's managed MCP-client configuration. The rendered
HTTP plugin is not bearer-client configuration: it contains only the service URL
and skills, with no bearer header or token provider.

## Deploy the server

For gateway mode, use the configuration above with a private settings file,
HTTPS, a gateway service key, and network access to DSS.

For OAuth deployments, before starting prepare:

- a server with DNS and HTTPS, either directly or through a reverse proxy;
- network access from that server to every configured Dataiku URL;
- the identity-provider configuration for one of the supported exchange modes; and
- administrator access to configure JWT authentication on each Dataiku instance.

If using a reverse proxy, forward the original scheme and host. Route the whole
public origin to the MCP server: OAuth metadata, login, callback, consent, and token
endpoints are served outside the configured MCP path.

For the OAuth paths, complete the matching identity-provider setup before writing the settings file:
[Microsoft Entra ID](#microsoft-entra-id) or
[generic OIDC and RFC 8693](#generic-oidc-and-rfc-8693). Also complete
[Dataiku JWT trust](#configure-dataiku-to-trust-delegated-jwts) for every configured
Dataiku instance.

Choose the matching example, then restrict the settings file because it contains
OAuth client secrets:

```bash
mkdir -p ~/.dataiku
cp .dataiku/http-config.json.entra-example ~/.dataiku/http-config.json
chmod 600 ~/.dataiku/http-config.json
uv run --quiet --locked --script runtime/run_mcp.py --transport http
```

For RFC 8693, copy `.dataiku/http-config.json.generic_oidc-example` instead. The
default destination is `~/.dataiku/http-config.json`; use `--settings-path PATH` to
choose another file.

The settings file has four sections:

- `server` controls the listening address, MCP path, and externally visible URL.
- `auth` configures incoming-token verification, optional interactive login, and
  token exchange.
- `dss_instances` lists the Dataiku endpoints users may select and the audience or
  scope requested for each one. Each entry requires an explicit `instance_type`:
  `design`, `automation`, `deployer`, `govern`, or `agent-management`.
- `user_selections` records each authenticated user's current instance. Start with
  an empty object; the server manages it.

Instance types are operator-supplied and enforce the same
[tool policy](capabilities.md#instance-types) as stdio. Unsupported tool calls are
rejected before DSS token exchange. Agent Management, Govern and Deployer support instance controls
only; `get_current_instance` reports `unsupported` without contacting DSS. The
configured type does not trigger API discovery or select a different SDK client.

Authentication, transport, and instance settings are loaded at startup, so restart
the server after changing them. User selections are updated in memory and persisted
as users call `switch_instance`. This file-backed selection state supports one
server process.

The instance catalog is not an authorization list: any authenticated user can
select an entry, and Dataiku decides what that user may do. `configure_instance` and
`delete_instance` are therefore disabled in HTTP mode.

## Request-scoped instance selection for gateways

An authenticated HTTP caller can send `X-Dataiku-Instance` with an exact name from
`list_instances`. The server validates it against the platform-managed catalog
and pins that instance for this request before applying instance-type policy or
exchanging the MCP token. Unknown or empty names fail closed. No saved user
selection changes. Concurrent calls by the same identity can target different
instances without a `switch_instance` race.

`get_current_instance` includes `request_scoped_instance: true` when the header
is active, so gateways can reject older servers that silently ignore the header.
Send the header on every operation in a named gateway connection. A request
carrying it cannot invoke `switch_instance`. Requests without the header retain
the existing per-user selection behavior. Selection does not grant permissions:
the verified MCP identity, token exchange and Dataiku's permissions still apply.
Use an MCP-audience bearer token on the OAuth path. On the gateway API-key path,
use the separate service bearer key plus the native API-key header.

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

The ZIP keeps its `dataiku-headless-http/` root. The plugin identifier is
`headless-http`, distinct from the public stdio plugin's `headless` identifier.
The HTTP server key is `dku` in every manifest to fit Bedrock's tool-name limit.

The rendered catalog maps `dataiku-headless-http` to `headless-http`. Publish it
in the same private marketplace, then have Claude Code users refresh that
marketplace and run `/plugin install headless-http@<marketplace-name>` once.
Administrators must update managed settings. Other clients should replace the
old plugin installation. Authenticate the `dku` server when prompted.

The renderer does not modify this stdio-first source checkout or copy Dataiku
credentials, OAuth secrets, or the HTTP deployment configuration. Keep only one
Dataiku MCP server enabled in each client: disable the public stdio plugin before
installing this interactive-OAuth HTTP plugin. Direct-bearer clients are configured
through their custom or managed harness instead.

## Microsoft Entra ID

The Entra mode supports public-cloud, single-tenant v2 user tokens and the OAuth
on-behalf-of (OBO) flow. It does not support application-only tokens.

The examples use these values:

- `<tenant-id>`: the Directory (tenant) ID.
- `<mcp-app-client-id>`: the Application (client) ID of the MCP registration.
- `<dataiku-app-client-id>`: the Application (client) ID of a Dataiku API registration.
- `<public-url>`: the HTTPS base URL of the deployed MCP server.

Two app registrations are required. The **MCP registration** represents the API
that clients call and acts as the confidential client during OBO. The **Dataiku API
registration** represents the downstream resource for which Entra issues the
delegated token. The current MCP server authenticates with a client secret;
certificate credentials are not yet supported.

Both registrations must request v2 access tokens. The MCP registration controls
the token accepted by the MCP server; the Dataiku API registration controls the
delegated token accepted by Dataiku.

### 1. Register the Dataiku API

In **Microsoft Entra admin center → App registrations**:

1. Create a single-tenant registration for the Dataiku instance. This resource
   registration needs no redirect URI or credential.
2. Under **Expose an API**, accept the default Application ID URI
   `api://<dataiku-app-client-id>` and add an enabled delegated scope named
   `dataiku.access`.
3. In this Dataiku API registration's Microsoft Graph app manifest, set
   `api.requestedAccessTokenVersion` to `2`. Access-token format is controlled by
   the target resource registration, not by the token endpoint: leaving this
   value unset or setting it to `1` makes Entra issue a v1 token even when the MCP
   server uses the v2 OBO endpoint.
4. Record the client ID and the full scope
   `api://<dataiku-app-client-id>/dataiku.access`.

Use a separate registration for each Dataiku instance that needs a distinct token
audience.

### 2. Register the MCP server

1. Create a single-tenant registration for the MCP server.
2. Under **Expose an API**, accept `api://<mcp-app-client-id>` and add an enabled
   delegated scope named `mcp.access`. Clients request this scope when calling the
   MCP server.
3. Set `api.requestedAccessTokenVersion` to `2` in this MCP registration's
   Microsoft Graph app manifest so clients receive a v2 token for the MCP server.
4. Under **Authentication**, add `<public-url>/auth/callback` as a **Web** redirect
   URI.
5. Under **Certificates & secrets**, create a client secret and store its value
   securely for the MCP settings file.
6. Under **API permissions → Add a permission → My APIs**, select each Dataiku API and
   add its delegated `dataiku.access` permission. This permits the MCP application to
   request a Dataiku token on behalf of the signed-in user.
7. Grant administrator consent for the tenant.

See Microsoft's guidance for [exposing API scopes](https://learn.microsoft.com/en-us/entra/identity-platform/quickstart-configure-app-expose-web-apis),
[granting a client access to an API](https://learn.microsoft.com/en-us/entra/identity-platform/quickstart-configure-app-access-web-apis),
[access-token versions](https://learn.microsoft.com/en-us/entra/identity-platform/access-tokens),
and the [OBO flow](https://learn.microsoft.com/en-us/entra/identity-platform/v2-oauth2-on-behalf-of-flow).

### 3. Configure the MCP server

```json
{
  "server": {
    "host": "127.0.0.1",
    "port": 8000,
    "path": "/mcp",
    "public_url": "https://mcp.example"
  },
  "auth": {
    "provider": "entra",
    "tenant_id": "replace-with-tenant-id",
    "client_id": "replace-with-mcp-app-client-id",
    "client_secret": "replace-with-secret",
    "required_scope": "mcp.access",
    "interactive_login": true
  },
  "dss_instances": {
    "prod": {
      "url": "https://dataiku.example",
      "instance_type": "automation",
      "delegated_scope": "api://replace-with-dataiku-app-client-id/dataiku.access"
    }
  },
  "user_selections": {}
}
```

`tenant_id` identifies the Entra tenant. `client_id` and `client_secret` come from
the MCP registration. For each Dataiku instance, `delegated_scope` is the full scope
exposed by its Dataiku API registration. Do not add `delegated_audience`: Entra derives
the downstream resource from this scope.

The server derives the tenant-specific v2 issuer, JWKS URI, token endpoint, and
incoming audience. A valid incoming token has the MCP client ID as `aud` and
`mcp.access` in `scp`; the exchanged token has the Dataiku client ID as `aud` and
`dataiku.access` in `scp`.

For direct bearer mode, remove `interactive_login` and optionally `public_url`.
The client ID and secret remain required because the server still performs OBO.

## Generic OIDC and RFC 8693

Generic mode separates two concerns. First, the MCP server verifies an incoming
OIDC access token. It may obtain that token through interactive login, or the caller
may supply it directly. Second, a confidential exchange client trades that token
for one that Dataiku accepts.

The authorization server must:

- issue signed OIDC access JWTs and publish JWKS;
- support an OIDC web client when interactive login is enabled;
- accept an access token through [RFC 8693 token exchange](https://www.rfc-editor.org/rfc/rfc8693.html);
- authenticate the exchange client with HTTP Basic client ID and secret; and
- return an access token whose issuer, audience, scope, and subject Dataiku trusts.

The interactive and exchange clients may be separate registrations. Their exact
setup, trust, and consent requirements depend on the authorization server.

```json
{
  "server": {
    "host": "127.0.0.1",
    "port": 8000,
    "path": "/mcp",
    "public_url": "https://mcp.example"
  },
  "auth": {
    "provider": "generic_oidc",
    "issuer": "https://idp.example/oauth2/mcp",
    "jwks_uri": "https://idp.example/oauth2/mcp/keys",
    "required_audience": "dataiku-mcp",
    "required_scope": "mcp.access",
    "interactive_login": {
      "client_id": "dataiku-mcp",
      "client_secret": "replace-with-secret"
    },
    "delegation": {
      "token_endpoint": "https://idp.example/oauth2/token",
      "client_id": "dataiku-mcp-exchange",
      "client_secret": "replace-with-exchange-secret"
    }
  },
  "dss_instances": {
    "prod": {
      "url": "https://dataiku.example",
      "instance_type": "automation",
      "delegated_audience": "dataiku-prod",
      "delegated_scope": "dataiku.api"
    }
  },
  "user_selections": {}
}
```

`issuer`, `jwks_uri`, `required_audience`, and `required_scope` describe the token
accepted by the MCP server. `delegation` identifies the token endpoint and the
confidential client allowed to exchange it. Each Dataiku instance supplies the
`delegated_audience` and `delegated_scope` requested for its resulting token. One
settings file uses one exchange endpoint and client for all instances.

For direct bearer mode, remove `interactive_login` and optionally `public_url`.
`delegation` remains required for Dataiku-backed tools.

## Configure Dataiku to trust delegated JWTs

This step is required for both exchange modes. Dataiku validates the delegated token
returned by the identity provider—not the original token sent to the MCP server.
Configure each Dataiku instance with values taken from that delegated token:

| Dataiku setting | Purpose |
| --- | --- |
| Issuer | Must exactly match the token's `iss` claim |
| JWKS URI | Supplies the public keys used to verify its signature |
| Audience | Must match the token's `aud` claim |
| Scope | Permission Dataiku requires from the token |
| Scope claim key and format | Identifies whether the scope claim is a string or array |
| Subject match | Chooses the Dataiku user field compared with the token's `sub` |

Current Dataiku releases configure these values through general settings. A forthcoming
Dataiku release will expose the equivalent settings in the administration UI. Until
then, run the following from a Dataiku Python environment as a Dataiku administrator.
It replaces the existing global JWT settings, so record the previous value first.

```python
import dataiku

TENANT_ID = "replace-with-tenant-id"
DATAIKU_APP_CLIENT_ID = "replace-with-dataiku-app-client-id"
ENTRA_ISSUER = f"https://login.microsoftonline.com/{TENANT_ID}/v2.0"

admin = dataiku.api_client()
settings = admin.get_general_settings()
raw = settings.get_raw()

print("Previous JWT settings:", raw.get("jwtAuthSettings"))

raw["jwtAuthSettings"] = {
    "enabled": True,
    "issuer": ENTRA_ISSUER,
    "keysFormat": "JWKS_URI",
    "jwksUri": (
        f"https://login.microsoftonline.com/{TENANT_ID}"
        "/discovery/v2.0/keys"
    ),
    "audience": DATAIKU_APP_CLIENT_ID,
    "scope": "dataiku.access",
    "scopeClaimFormat": "STRING",
    "scopeClaimKey": "scp",
    "subjectMatch": "LOGIN",
}

settings.save()
```

For generic OIDC, use the exact issuer, JWKS URI, audience, scope claim name, and
string-or-array format found in the exchanged token.

> **Current subject-mapping limitation**
>
> Dataiku always reads the standard JWT `sub` claim. `subjectMatch` only chooses whether
> that value is compared with the Dataiku user's login (`LOGIN`) or email (`EMAIL`); it
> cannot select another JWT claim. This remains true for the forthcoming UI.
>
> Entra uses a pairwise, application-specific `sub`, so it normally differs from a
> person's login and email. The MCP and Dataiku tokens may also contain different `sub`
> values for the same user because they target different applications. For now, the
> delegated token's `sub` must equal the selected Dataiku login or email. Validate this
> constraint before production rollout. See Microsoft's
> [access-token claims reference](https://learn.microsoft.com/en-us/entra/identity-platform/access-token-claims-reference).
