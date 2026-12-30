import { createHash, randomBytes } from "node:crypto"
import { EncryptJWT, jwtDecrypt } from "jose"
import { getServerSession } from "next-auth"
import { NextRequest, NextResponse } from "next/server"
import { authOptions } from "@/lib/auth-options"
import { getMcpConfig, type McpConfig } from "./config"
import { validateMcpOrigin } from "./http"
import { getMcpLinkStatus, linkMcpIdentity } from "./link"

const path = "/api/mcp/link/auth0"
const callbackPath = `${path}/callback`
const lifetime = 600
const purpose = "accessaudit-auth0-link"

function digest(value: string) {
  return createHash("sha256").update(value).digest()
}

function redirectToPreferences(config: McpConfig, status: string) {
  const url = new URL("/preferences", config.resourceUrl)
  url.searchParams.set("mcpLink", status)
  url.hash = "sec-mcp"
  return redirect(url)
}

function redirect(url: URL) {
  return NextResponse.redirect(url, {
    status: 303,
    headers: { "Cache-Control": "no-store", "Referrer-Policy": "no-referrer" },
  })
}

function settings(config: McpConfig) {
  const clientId = process.env.MCP_AUTH0_LINK_CLIENT_ID
  const clientSecret = process.env.MCP_AUTH0_LINK_CLIENT_SECRET
  const issuer = new URL(config.issuer)
  if (!clientId || !clientSecret || issuer.protocol !== "https:" || issuer.pathname !== "/") {
    throw new Error("Auth0 linking is unavailable")
  }
  const callback = new URL(callbackPath, config.resourceUrl)
  const secure = callback.protocol === "https:"
  return {
    issuer, clientId, clientSecret, callback,
    key: digest(`${purpose}:${config.internalSecret}`),
    cookieName: secure ? "__Host-accessaudit-auth0-link" : purpose,
    cookieOptions: { httpOnly: true, secure, sameSite: "lax" as const, path: "/" },
  }
}

export async function startAuth0Link(request: NextRequest) {
  let config: McpConfig | undefined
  try {
    config = getMcpConfig()
    validateMcpOrigin(request, config, true)
    const session = await getServerSession(authOptions)
    if (!session?.accessToken) return redirectToPreferences(config, "session")
    if ((await getMcpLinkStatus(config, session.accessToken, request.signal)).linked) {
      return redirectToPreferences(config, "linked")
    }
    const link = settings(config)
    const state = randomBytes(32).toString("base64url")
    const verifier = randomBytes(32).toString("base64url")
    const attempt = await new EncryptJWT({
      state, verifier, session: digest(session.accessToken).toString("base64url"),
    })
      .setProtectedHeader({ alg: "dir", enc: "A256GCM" })
      .setAudience(purpose)
      .setExpirationTime(`${lifetime}s`)
      .encrypt(link.key)
    const url = new URL("/authorize", link.issuer)
    url.search = new URLSearchParams({
      response_type: "code", response_mode: "query", client_id: link.clientId,
      redirect_uri: link.callback.href, audience: config.resourceUrl,
      scope: "scans:read", state, code_challenge: digest(verifier).toString("base64url"),
      code_challenge_method: "S256", prompt: "login",
    }).toString()
    const response = redirect(url)
    response.cookies.set(link.cookieName, attempt, { ...link.cookieOptions, maxAge: lifetime })
    return response
  } catch {
    return config ? redirectToPreferences(config, "failed") : unavailable(request)
  }
}

export async function finishAuth0Link(request: NextRequest) {
  let config: McpConfig | undefined
  let link: ReturnType<typeof settings> | undefined
  let status = "failed"
  try {
    config = getMcpConfig()
    validateMcpOrigin(request, config)
    link = settings(config)
    const session = await getServerSession(authOptions)
    const attempt = request.cookies.get(link.cookieName)?.value
    if (!session?.accessToken || !attempt) throw new Error("Missing linking session")
    const { payload } = await jwtDecrypt(attempt, link.key, {
      audience: purpose, requiredClaims: ["exp"],
      keyManagementAlgorithms: ["dir"], contentEncryptionAlgorithms: ["A256GCM"],
    })
    const params = request.nextUrl.searchParams
    const codes = params.getAll("code")
    const states = params.getAll("state")
    if (params.has("error") || codes.length !== 1 || !codes[0] ||
      states.length !== 1 || states[0] !== payload.state ||
      payload.session !== digest(session.accessToken).toString("base64url") ||
      typeof payload.verifier !== "string") throw new Error("Invalid linking callback")

    if ((await getMcpLinkStatus(config, session.accessToken, request.signal)).linked) {
      const response = redirectToPreferences(config, "linked")
      response.cookies.set(link.cookieName, "", { ...link.cookieOptions, maxAge: 0 })
      return response
    }

    const tokenResponse = await fetch(new URL("/oauth/token", link.issuer), {
      method: "POST",
      redirect: "error",
      cache: "no-store",
      signal: AbortSignal.timeout(10_000),
      body: new URLSearchParams({
        grant_type: "authorization_code", code: codes[0], code_verifier: payload.verifier,
        redirect_uri: link.callback.href, client_id: link.clientId, client_secret: link.clientSecret,
      }),
    })
    if (!tokenResponse.ok) throw new Error("Token exchange failed")
    const { access_token } = await tokenResponse.json()
    if (typeof access_token !== "string") throw new Error("Missing access token")
    const authenticatedRequest = new Request(link.callback, {
      headers: { Authorization: `Bearer ${access_token}` },
      signal: request.signal,
    })
    await linkMcpIdentity(authenticatedRequest, config, session.accessToken)
    status = "linked"
  } catch {
    // Callback URLs and provider errors may contain credentials. Return a fixed status.
  }
  const response = config ? redirectToPreferences(config, status) : unavailable(request)
  if (link) response.cookies.set(link.cookieName, "", { ...link.cookieOptions, maxAge: 0 })
  return response
}

function unavailable(request: NextRequest) {
  const url = request.nextUrl.clone()
  url.pathname = "/preferences"
  url.search = "?mcpLink=unavailable"
  url.hash = "sec-mcp"
  // Relative location keeps this fallback on the browser's current origin.
  return new NextResponse(null, {
    status: 303,
    headers: {
      Location: `${url.pathname}${url.search}${url.hash}`,
      "Cache-Control": "no-store",
      "Referrer-Policy": "no-referrer",
    },
  })
}
