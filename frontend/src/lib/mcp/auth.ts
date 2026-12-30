import { createHash } from "node:crypto"
import { createRemoteJWKSet, errors, jwtVerify, SignJWT, type JWTVerifyGetKey } from "jose"
import { McpHttpError, type McpConfig } from "./config"

export type McpIdentity = {
  subject: string
  issuer: string
  expiresAt: number
  scopes: string[]
}

/** Two computers never have exactly the same time. Accept a small difference. */
const CLOCK_TOLERANCE_SECONDS = 30

let keyCache: { url: string; getKey: JWTVerifyGetKey } | undefined

/**
 * Get the login provider's public keys, which prove that a token is real.
 *
 * A failed download says nothing about the token. Answering "invalid token"
 * would make the AI app throw away a good login, so it becomes a temporary
 * error after one more try.
 */
function createKeyLoader(url: string): JWTVerifyGetKey {
  const keys = createRemoteJWKSet(new URL(url), {
    timeoutDuration: 3000,
    cooldownDuration: 30000,
    cacheMaxAge: 600000,
  })
  return async (header, token) => {
    for (let attempt = 1; ; attempt += 1) {
      try {
        return await keys(header, token)
      } catch (error) {
        if (error instanceof errors.JWKSNoMatchingKey || error instanceof errors.JWKSMultipleMatchingKeys) throw error
        if (attempt === 2) {
          throw new McpHttpError(503, "The login provider could not be reached. Try again in a moment.",
            "temporarily_unavailable", "5")
        }
      }
    }
  }
}

/** A stable name for one account in the logs that does not show who it is. */
export function subjectLogKey(identity: McpIdentity): string {
  return createHash("sha256").update(`${identity.issuer}|${identity.subject}`).digest("hex").slice(0, 16)
}

export async function authenticate(request: Request, config: McpConfig): Promise<McpIdentity> {
  const authorization = request.headers.get("authorization") ?? ""
  const match = /^Bearer ([A-Za-z0-9_.-]+)$/i.exec(authorization)
  if (!match || match[1].length > 16384) {
    throw new McpHttpError(401, "A valid OAuth access token is required.", "invalid_token")
  }
  if (keyCache?.url !== config.jwksUrl) {
    keyCache = { url: config.jwksUrl, getKey: createKeyLoader(config.jwksUrl) }
  }
  let payload
  try {
    ;({ payload } = await jwtVerify(match[1], keyCache.getKey, {
      issuer: config.issuer,
      audience: config.resourceUrl,
      algorithms: ["RS256", "ES256"],
      requiredClaims: ["sub", "exp", "iat"],
      clockTolerance: CLOCK_TOLERANCE_SECONDS,
    }))
  } catch (error) {
    if (error instanceof McpHttpError) throw error
    throw new McpHttpError(401, "A valid OAuth access token is required.", "invalid_token")
  }
  if (
    typeof payload.sub !== "string" || !payload.sub || payload.sub.length > 512 ||
    typeof payload.exp !== "number" || typeof payload.iat !== "number" ||
    payload.iat > Date.now() / 1000 + CLOCK_TOLERANCE_SECONDS || payload.token_use === "id"
  ) throw new McpHttpError(401, "A valid OAuth access token is required.", "invalid_token")
  const scopes = typeof payload.scope === "string" ? payload.scope.split(/\s+/) : []
  if (!scopes.includes("scans:read")) {
    throw new McpHttpError(403, "The scans:read scope is required.", "insufficient_scope")
  }
  return { subject: payload.sub, issuer: config.issuer, expiresAt: payload.exp, scopes }
}

export async function createDelegation(identity: McpIdentity, config: McpConfig): Promise<string> {
  const now = Math.floor(Date.now() / 1000)
  return new SignJWT({
    typ: "mcp-delegation",
    oauth_issuer: identity.issuer,
    scope: "scans:read",
  })
    .setProtectedHeader({ alg: "HS256", typ: "JWT" })
    .setIssuer("waa-mcp")
    .setAudience("waa-mcp-backend")
    .setSubject(identity.subject)
    .setIssuedAt(now)
    .setExpirationTime(Math.max(now + 1, Math.min(now + 60, Math.floor(identity.expiresAt))))
    .sign(new TextEncoder().encode(config.internalSecret))
}
