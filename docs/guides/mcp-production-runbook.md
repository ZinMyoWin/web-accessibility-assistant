# AccessAudit MCP production runbook

On December 5, 2026, the hosted ChatGPT AccessAudit plugin returned one saved scan from a linked production account. This runbook records the setup, the failures encountered during rollout, and how to repeat that read-only check. See the [MCP integration guide](mcp-integration.md) for the architecture, tool inventory, and other clients.

## What production uses

| Item | Production value |
| --- | --- |
| Vercel MCP endpoint and Auth0 API audience | `https://web-accessibility-assistant.vercel.app/api/mcp` |
| Auth0 issuer | `https://dev-n4lrpailtv6bof8m.us.auth0.com/` |
| Auth0 API and required permission | **AccessAudit MCP Hosted**, `scans:read` |
| ChatGPT AccessAudit Auth callback | `https://chatgpt.com/connector_platform_oauth_redirect` |
| AccessAudit Account Linking callback | `https://web-accessibility-assistant.vercel.app/api/mcp/link/auth0/callback` |

Keep the trailing slash on the issuer. The audience ends in `/api/mcp` with no trailing slash. Read `jwks_uri` from the tenant's OpenID Connect discovery document at `https://dev-n4lrpailtv6bof8m.us.auth0.com/.well-known/openid-configuration`. JWKS is the public key set AccessAudit uses to verify Auth0 signatures.

## Why two Auth0 applications need grants

**ChatGPT AccessAudit Auth** gets the token ChatGPT presents to the hosted MCP endpoint. **AccessAudit Account Linking** gets the token the Preferences flow uses to prove control of the same Auth0 identity. Auth0 grants API access separately to each application. Each needs user-delegated `scans:read`.

Your signed-in AccessAudit browser session identifies the local account that owns the scans. Your Auth0 sign-in identifies the caller from ChatGPT. Linking stores the verified issuer and subject (Auth0's user identifier) against your AccessAudit account. Two Auth0 users can share an email address, so use the same tenant, login connection, and user in both flows.

## How to configure and deploy

1. In Auth0, configure **AccessAudit MCP Hosted** with the exact audience above and the `scans:read` permission.
2. Configure **ChatGPT AccessAudit Auth** and **AccessAudit Account Linking** as separate third-party **Regular Web Applications** with their respective callback URLs above. Use authorization code with PKCE and the **Post** token endpoint authentication method (`client_secret_post`). PKCE ties the code exchange to the original sign-in attempt.
3. Give **each application** a user-delegated grant to this API for `scans:read`. Leave client access and anonymous access ungranted for both applications. Leave automatic grants of future permissions disabled.
4. Enable the `AccessAudit-MCP-Test` login connection for both applications. Third-party applications require an enabled domain-level connection. The rollout used this dedicated connection and left the existing Google connection as configured. Use the same test user through this connection in both sign-ins.
5. Set the following server environment variables. Store confidential values in the hosting services' environment settings.

   | Service | Settings |
   | --- | --- |
   | **Vercel Next.js** | `MCP_PUBLIC_URL` set to the exact audience above, `MCP_OAUTH_ISSUER` set to the exact issuer above, and `MCP_OAUTH_JWKS_URL` set to the discovery document's `jwks_uri`. Keep `AUTH_API_BASE_URL` pointed at the existing Render API. Set `MCP_INTERNAL_SECRET` and the linking application's `MCP_AUTH0_LINK_CLIENT_ID` and `MCP_AUTH0_LINK_CLIENT_SECRET`. |
   | **Render FastAPI** | Set `MCP_OAUTH_ISSUER` to the same exact issuer and `MCP_INTERNAL_SECRET` to the same value as Vercel. The shared secret must be at least 32 UTF-8 bytes. `MCP_RATE_LIMIT_PER_MINUTE` is optional and defaults to 60. |
   | **Render scan worker** | No MCP credentials are needed. |

   Leave `MCP_ALLOWED_ORIGINS` unset when the Vercel site's canonical origin is sufficient. If another origin is required, supply a comma-separated list of exact origins, such as `https://audit.example.com`. Origins have no paths, query strings, or fragments. The canonical origin is already allowed.

6. Confirm the target database includes Alembic revision `9848b576f076`, which creates the MCP link and rate-limit tables. Apply pending migrations through the usual backend deployment procedure. Redeploy whichever service received code or environment changes. For a shared issuer or bridge-secret change, redeploy **both Vercel and Render FastAPI** with matching settings. Auth0 grant changes take effect at Auth0 and need no Vercel or Render redeploy. Start a fresh OAuth attempt after changing a grant.
7. Configure the existing ChatGPT AccessAudit connection with the MCP URL and the OAuth credentials for **ChatGPT AccessAudit Auth**. Use the account-linking application's credentials only in the Vercel server environment.

## How to retest

1. Open the [public MCP discovery document](https://web-accessibility-assistant.vercel.app/.well-known/oauth-protected-resource/api/mcp). Expect HTTP 200 and check that the resource, issuer, and supported scope match the table above. A request to the MCP endpoint without a token and with the MCP Accept header should get HTTP 401 and an OAuth challenge.

   ```sh
   curl -i -X POST 'https://web-accessibility-assistant.vercel.app/api/mcp' \
     -H 'Accept: application/json, text/event-stream' \
     -H 'Content-Type: application/json' \
     -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"production-smoke","version":"1"}}}'
   ```

2. Sign in to AccessAudit as the owner of at least one saved scan. Open **Preferences → ChatGPT connection**. If the button says **Auth0 account linked**, proceed to the read-only check. Otherwise select **Link Auth0 account** and use the same Auth0 user and login connection as ChatGPT. Expect the disabled linked button in Preferences and HTTP 200 for internal `POST /mcp/link` in Render API logs. Refresh Preferences to confirm the linked state persists.
3. In the existing ChatGPT AccessAudit plugin, use **Try in chat** and ask **“Use AccessAudit to list my latest saved accessibility scans with a limit of 1.”** Expect one saved scan. Check Render API logs for HTTP 200 on `GET /mcp/identity` and `GET /mcp/scans`.

## December 5 rollout and validation

| Observation | What resolved it or what it established |
| --- | --- |
| Public discovery and MCP initially returned HTTP 503. | Removing the malformed optional `MCP_ALLOWED_ORIGINS` override and redeploying Vercel restored discovery. The public MCP endpoint then challenged a request without a token with HTTP 401. |
| Render's internal `GET /mcp/identity` returned HTTP 401 after ChatGPT's Auth0 sign-in and token exchange. | After the two services' bridge settings were aligned and both redeployed, Render returned HTTP 403. The bridge could now authenticate the assertion and still needed an explicit account link. |
| Vercel deployed commit `b7163850b7f7104d03129fb0cfaf6c90e4822464` with the Preferences link button. | Codex reported 154 frontend tests and TypeScript passing before the push. A direct visit to the hosted callback without a matching sign-in attempt safely redirected to the Preferences failure state with HTTP 303. This exercised callback rejection. |
| The Preferences button reached a generic Auth0 error. | A retest exposed the provider detail, “Client … is not authorized to access resource server.” The ChatGPT application's grant covered only that application. Adding user-delegated `scans:read` to **AccessAudit Account Linking** let the next attempt reach the Auth0 login page with HTTP 200. |
| The user completed linking. | Render recorded `POST /mcp/link` HTTP 200 at 13:24:58 UTC. |
| The ChatGPT **Try in chat** test returned one saved scan with a limit of 1. | Render confirmed `GET /mcp/identity` and `GET /mcp/scans` HTTP 200 at 13:26:37 UTC. |

The live validation covered one linked production account and one ChatGPT saved-scan list request. Other tools, Claude, and a full production security audit remain outside that validation.
