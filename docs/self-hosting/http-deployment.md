# Streamable HTTP deployment

> [!WARNING]
> Deploying the Dataiku Headless MCP server over Streamable HTTP is not officially
> supported by Dataiku.

Run Headless as a centrally managed HTTPS service with network access to your
Dataiku instances. Hosting on AWS, GCP, or another platform does not change the
OIDC setup. Configure one identity provider per Headless deployment.

## Authentication model

Headless authenticates the user with the provider's signed **ID token**, then
forwards that exact ID token to Dataiku. Dataiku independently verifies the token,
maps its identity claim to an existing user, and applies that user's permissions.
There is no OBO/RFC 8693 exchange, token-type selector, or Dataiku API key in HTTP
configuration. Headless does not sign new Dataiku credentials.

Clients authenticate through Headless's OAuth login flow. FastMCP handles consent,
PKCE, and sessions. The agent holds a Headless-issued MCP access token; Headless
resolves it to the provider ID token on each request. The provider access token is
not forwarded. Independently obtained provider ID tokens are not accepted at the
MCP endpoint, even if their signature and audience are valid. Custom clients must
also complete Headless's OAuth flow.

Headless checks the provider signature, issuer, OAuth client audience, subject,
issued-at time, and expiry. The verifier currently uses RS256; configure the
provider to sign ID tokens with RS256. A string or array `aud` must include the configured
client ID. Login scopes such as `openid email` request identity claims; ID tokens
need not contain an API `scope` or `scp` claim. API access tokens, including
JWT-shaped tokens meant for Graph or Okta APIs, are not supported credentials.

For each authenticated tool call, middleware binds the verified ID token to the
request after checking instance policy. Tools that contact Dataiku send it through
the Dataiku SDK as a JWT bearer credential. `(iss, sub)`
identifies the user within Headless. Instance selection is per user; all selectable
instances must trust the same provider and OAuth client audience. Switching an
instance does not change the token's audience or permissions. The catalog is not
an authorization list: Dataiku decides what the authenticated user can do.

When available, FastMCP can refresh upstream credentials. ID-token expiry is
checked independently of access-token expiry. If no valid ID token can be renewed,
reauthenticate. There is no fallback to the provider access token. Providers may
require additional consent or scopes to issue refresh tokens; without one, expect
to sign in again when the ID token expires.

| | Stdio | Streamable HTTP |
| --- | --- | --- |
| Deployment | Local process | Shared remote service |
| Dataiku credential | API key or Code Studio ticket | Provider ID token |
| Instance catalog | Local configuration | Administrator managed |
| Active instance | Process-wide | Per authenticated user |
| Workstation files | Accessible locally | Unavailable on the remote host |

Local CSV exports, workstation uploads, project-library writes, and local plugin
sources cannot access the caller's filesystem over HTTP. Consult the matching
skill reference for alternatives. Govern execution remains stdio-only.

## Deploy the server

Prepare DNS/HTTPS, network access from Headless to Dataiku and the identity
provider, an OIDC web client, and administrator access to Dataiku JWT settings.
When using a reverse proxy, preserve the original scheme and host and forward the
**whole public origin**, not just `/mcp`: OAuth metadata, consent, login, callback,
and token endpoints live outside the MCP path. Do not put a separate interactive
login wall in front of those endpoints.

Register `https://mcp.example/auth/callback` as the web client's exact redirect URI.
Copy one of the examples and protect the file because it holds a client secret:

```bash
mkdir -p ~/.dataiku
cp .dataiku/http-config.json.example ~/.dataiku/http-config.json
chmod 600 ~/.dataiku/http-config.json
uv run --quiet --locked --script runtime/run_mcp.py --transport http
```

Use `--settings-path PATH` to override `~/.dataiku/http-config.json`.
User selections default to a sibling file with the settings suffix replaced by
`.state.json`: `~/.dataiku/http-config.state.json` for the default settings path.
Use `--state-path PATH` to place this writable state elsewhere, for example when
mounting the operator settings read-only:

```bash
uv run --quiet --locked --script runtime/run_mcp.py --transport http \
  --settings-path /etc/dataiku/http-config.json \
  --state-path /var/lib/dataiku/http-config.state.json
```

`--state-path` is only valid with `--transport http`. Settings and state must
resolve to different files.

Configure OIDC authentication:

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
    "scopes": [
      "openid",
      "email"
    ],
    "client_id": "your-login-client-id",
    "client_secret": "replace-with-secret"
  },
  "dss_instances": {
    "prod": {
      "url": "https://dataiku.example",
      "instance_type": "design"
    }
  }
}
```

`client_id` is also the required ID-token audience. Headless loads discovery from
`<issuer>/.well-known/openid-configuration`, requires the discovered issuer to
exactly match the configured issuer, and obtains the signing-key URL from its
`jwks_uri`. FastMCP strictly validates the required OIDC discovery metadata.
Missing metadata, issuer mismatch, or discovery failure prevents
startup. There is no separately configured audience or signing-key URL.

`scopes` defaults to `openid email` and must include `openid`. Add `profile` or
provider-supported refresh scopes if needed. No token API-scope requirement is
configured. `client_id`, `client_secret`, and `server.public_url` are required.
Every HTTP client obtains a Headless session through OAuth; there is no direct
provider-token mode.

`extra_authorize_params` is an optional string-to-string object, empty by default.
It adds provider-specific parameters only to the upstream authorization URL, not
to token/refresh requests or MCP client callbacks. For example:

```json
"extra_authorize_params": {
  "access_type": "offline"
}
```

Use `scopes` for scope requests. The following protocol-controlled keys are
rejected: `client_id`, `client_secret`, `redirect_uri`, `response_type`,
`response_mode`, `scope`, `state`, `nonce`, `code_challenge`,
`code_challenge_method`, `code_verifier`, `resource`, `request`, and `request_uri`.
Use string values even for provider parameters that represent booleans.

Settings and selection state load at startup; restart after manually editing
either file. The settings file contains transport, OIDC, and instance-catalog
configuration. Headless never writes it. Instance switches use the startup catalog
and atomically save only selection state, with owner-only file permissions:

```json
{
  "user_selections": {
    "https://idp.example": {
      "provider-subject": "prod"
    }
  }
}
```

A missing state file starts with no selected instances; Headless creates it on the
first successful switch. Invalid existing state prevents startup. A selection for
a removed instance is retained but leaves that user without an active instance;
use `list_instances` and `switch_instance` to choose another. State contains user
identifiers and instance names, without OAuth credentials or tokens. The server
process needs write permission on its state directory for atomic replacement.

This file-backed state supports **one server process**. Changes made directly to
the state file while the process runs are not loaded and can be overwritten by a
switch. `configure_instance` and `delete_instance` are disabled over HTTP. Strict
configuration validation rejects unknown fields. Keep keys, secrets, and tokens
out of agent conversations.

When upgrading from the combined file, stop Headless, move the existing
`user_selections` object into a separate state file in the shape above, and remove
it from the operator settings before restarting. If selections do not need to be
preserved, remove the field and let users select instances again. There is no
automatic migration or fallback to the combined format.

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
installing this interactive-OAuth HTTP plugin.

## Identity-provider setup

All examples use a confidential OIDC web application, authorization-code login,
and the callback above. The snippets below illustrate selected **ID-token claims**,
not complete tokens; actual tokens must include valid signatures and timestamps.
Headless discovers the signing-key URL automatically. Use the provider's discovery
document to obtain the same URL when configuring JWT trust in Dataiku.

### Google

Create a Web application OAuth client in Google Auth Platform, configure its
consent/audience settings, and register the callback. Configure OIDC with:

- `issuer`: `https://accounts.google.com`
- `client_id`: your `*.apps.googleusercontent.com` ID
- `scopes`: `["openid", "email"]`

```json
{"iss":"https://accounts.google.com","aud":"123.apps.googleusercontent.com","sub":"10769150350006150715113082367","email":"alice@example.com","email_verified":true}
```

The separate Google access token is typically opaque and is not the credential
Dataiku receives. Enforce verified-email and Workspace-domain policies where
required; requesting an email or suggesting a domain is not itself an allow-list.
See [Google OpenID Connect](https://developers.google.com/identity/openid-connect/openid-connect).

### Microsoft Entra ID

Create one single-tenant web app registration, register the callback, and create a
client secret. There is no downstream Dataiku API registration, exposed API scope,
or OBO permission to configure. Use the same OIDC model:

```json
{
  "issuer": "https://login.microsoftonline.com/TENANT-ID/v2.0",
  "scopes": [
    "openid",
    "email",
    "profile"
  ],
  "client_id": "LOGIN-APP-ID",
  "client_secret": "replace-with-secret"
}
```

Substitute your actual tenant ID in the issuer URL. The ID-token
`aud` is the **login app's client ID**, not a Dataiku API or Microsoft Graph ID.

```json
{"iss":"https://login.microsoftonline.com/TENANT/v2.0","aud":"LOGIN-APP-ID","sub":"app-specific-subject","oid":"user-object-id","tid":"TENANT","preferred_username":"alice@example.com"}
```

`email` is not guaranteed to be available or appropriate as a durable identifier;
`preferred_username` is mutable and is not necessarily an email address. `oid` is
an immutable user identifier within a tenant, but only use it for Dataiku mapping
if the corresponding Dataiku user field actually contains that value. Select and
provision the mapping explicitly. See [Entra ID-token claims](https://learn.microsoft.com/en-us/entra/identity-platform/id-token-claims-reference).

### Okta

Create an OIDC Web Application and use the built-in **org authorization server**
for this identity-only setup. Configure OIDC with issuer
`https://YOUR-ORG.okta.com`, the web application's client ID, and its secret. Signing keys are discovered
automatically. Request `openid email profile` as needed.

```json
{"iss":"https://YOUR-ORG.okta.com","aud":"LOGIN-CLIENT-ID","sub":"00u-example-user","email":"alice@example.com"}
```

No custom authorization server/API Access Management is needed just to obtain an
OIDC ID token. If your organization already uses a custom authorization server,
use its exact issuer instead. Org-server **access tokens** are
for Okta, must be treated as opaque, and are not forwarded even if they look like
JWTs. See [Okta authorization servers](https://developer.okta.com/docs/concepts/auth-servers/).

### Keycloak

Create a confidential OpenID Connect client, enable Standard Flow, and register
the callback. Use OIDC with issuer
`https://auth.example/realms/REALM`, the login client ID, and its secret. Signing keys are discovered automatically. Include the appropriate `email`/`profile` client scopes and
mappers when those claims are used for Dataiku mapping.

```json
{"iss":"https://auth.example/realms/REALM","aud":"headless-login","sub":"keycloak-user-id","preferred_username":"alice","email":"alice@example.com"}
```

The ID token normally targets the login client. Access-token audience mappers,
lightweight access tokens, and token-exchange settings are not needed for this
ID-token flow. See [Keycloak OIDC clients and client scopes](https://www.keycloak.org/docs/latest/server_admin/).

## Refresh access and consent

Headless already supports renewing provider credentials when a refresh token is
available. Obtaining that refresh token is a separate step during initial login:
requesting `openid email` alone does not universally request refresh access.
There is no automatic offline-access request or forced re-consent.

| Provider | Administrator configuration |
| --- | --- |
| Google | Add `"extra_authorize_params": {"access_type": "offline"}`. |
| Entra v2 | Include `offline_access` in `scopes`, alongside `openid` and needed identity scopes. |
| Okta | Include `offline_access` in `scopes` and enable Refresh Token as an allowed application grant. |
| Keycloak | Normal refresh follows session policy. Requesting `offline_access` asks for an offline token with different session/logout semantics; it is not required merely for ordinary session refresh. |

For Google, a previously approved grant or lost refresh token may require deliberate
re-consent. Administrators can temporarily configure:

```json
"extra_authorize_params": {
  "access_type": "offline",
  "prompt": "consent"
}
```

A configured `prompt` applies to every authorization request until removed and the
service restarted. It is not a one-time automatic recovery mechanism. Google may
not return a refresh token on every login; persist issued refresh credentials.
Provider consent is distinct from FastMCP's consent identifying the MCP client.

See [Google refresh tokens and re-consent](https://developers.google.com/identity/openid-connect/openid-connect#refresh-tokens),
[Entra offline access](https://learn.microsoft.com/en-us/entra/identity-platform/scopes-oidc#the-offline_access-scope),
[Okta refresh-token configuration](https://developer.okta.com/docs/guides/refresh-tokens/main/),
and [Keycloak offline access](https://www.keycloak.org/docs/latest/server_admin/index.html#_offline-access).

The provider controls issuance, expiry, rotation, and revocation. Configuration is
a request, not a guarantee of refresh access. Headless uses FastMCP's existing
renewal and rotation handling; this does not add a token-exchange service or extend
any token lifetime. Missing, revoked, or unusable refresh credentials require
reauthentication. Renewing an access token alone cannot replace an expired ID
token: Headless must obtain and validate a renewed ID token before calling Dataiku.

## Configure Dataiku JWT trust and user mapping

Configure **each** Dataiku instance to trust the forwarded provider ID token:

| Setting | Value |
| --- | --- |
| Issuer | Exact token `iss` |
| JWKS URI | Provider public signing keys |
| Audience | Login application's client ID (the ID-token audience) |
| API scope | No API-scope requirement for ID tokens |
| Subject claim | `sub`, or the chosen `alternativeSubjectClaimKey` |
| Subject match | Dataiku user login (`LOGIN`) or email (`EMAIL`) |

Headless always enforces the configured audience. Confirm whether your Dataiku
release also enforces its audience setting; do not rely on that check being
present in every release.

For releases exposing these settings through general settings, an administrator
can update `jwtAuthSettings` from a Dataiku Python environment. Review the existing
settings first and preserve unrelated configuration. Example for Google, where
email is deliberately chosen to match provisioned Dataiku users:

```python
import dataiku

settings = dataiku.api_client().get_general_settings()
raw = settings.get_raw()
previous = dict(raw.get("jwtAuthSettings") or {})  # retain for rollback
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

`alternativeSubjectClaimKey` selects a claim; `subjectMatch` selects the Dataiku
user field it must equal. Without an alternative, use the standard `sub`. Do not
assume all providers' subjects equal a login or email, or that every user has every
optional claim. Ensure the claim comes from the signed token and is governed by
your identity-provider policies. For email mapping, establish verification and
account-lifecycle rules; a signed email is not necessarily a verified or immutable
email. `alternativeSubjectClaimKey` availability depends on the Dataiku release;
check your deployed version's settings. This server does not provision users or
modify JWT trust automatically.

## Verify the deployment

Complete a real login and run `list_instances`, `switch_instance`, then
`get_current_instance` and a read allowed on that instance type. Confirm Dataiku
sees the intended user and rejects unauthorized operations. Verify renewal or
reauthentication after ID-token expiry. Test each configured Dataiku instance's
trust. Automated tests use signed fixtures, not live provider credentials; they
do not establish that a particular tenant or Dataiku deployment is configured.
