// @vitest-environment node
import { createHash } from "node:crypto"
import { NextRequest } from "next/server"
import { afterEach, beforeEach, expect, it, vi } from "vitest"
import { POST } from "@/app/api/mcp/link/auth0/route"
import { GET } from "@/app/api/mcp/link/auth0/callback/route"

const mocks = vi.hoisted(() => ({ session: vi.fn(), status: vi.fn(), link: vi.fn(), exchange: vi.fn() }))
vi.mock("next-auth", () => ({ getServerSession: mocks.session }))
vi.mock("@/lib/auth-options", () => ({ authOptions: {} }))
vi.mock("./link", () => ({ getMcpLinkStatus: mocks.status, linkMcpIdentity: mocks.link }))

const origin = "https://audit.example.com"
const path = "/api/mcp/link/auth0"
const issuer = "https://identity.example.com/"

beforeEach(() => {
  vi.stubEnv("MCP_PUBLIC_URL", origin + "/api/mcp")
  vi.stubEnv("MCP_OAUTH_ISSUER", issuer)
  vi.stubEnv("MCP_OAUTH_JWKS_URL", issuer + "jwks")
  vi.stubEnv("MCP_INTERNAL_SECRET", "local-test-key-with-at-least-32-bytes")
  vi.stubEnv("AUTH_API_BASE_URL", "http://backend:8000")
  vi.stubEnv("MCP_AUTH0_LINK_CLIENT_ID", "test-client")
  vi.stubEnv("MCP_AUTH0_LINK_CLIENT_SECRET", "test-secret")
  vi.stubGlobal("fetch", mocks.exchange)
  mocks.session.mockResolvedValue({ accessToken: "app-session" })
  mocks.status.mockResolvedValue({ linked: false })
  mocks.exchange.mockImplementation(async () => Response.json({ access_token: "oauth-token" }))
})

afterEach(() => {
  vi.unstubAllGlobals()
  vi.unstubAllEnvs()
  vi.resetAllMocks()
})

function start(requestOrigin = origin) {
  return POST(new NextRequest(origin + path, { method: "POST", headers: { Origin: requestOrigin } }))
}

function callback(state: string, cookie: string, suffix = "") {
  return GET(new NextRequest(
    origin + path + "/callback?" + new URLSearchParams({ code: "test-code", state }) + suffix,
    { headers: { Cookie: cookie } },
  ))
}

it("starts from Preferences and exchanges a code using PKCE before linking", async () => {
  const response = await start()
  const authorize = new URL(response.headers.get("location")!)
  const cookie = response.headers.get("set-cookie")!
  expect(authorize.origin + authorize.pathname).toBe(issuer + "authorize")
  expect(authorize.searchParams.get("audience")).toBe(origin + "/api/mcp")
  expect(authorize.searchParams.get("scope")).toBe("scans:read")
  expect(authorize.searchParams.get("redirect_uri")).toBe(origin + path + "/callback")
  expect(authorize.searchParams.get("code_challenge_method")).toBe("S256")
  expect(authorize.searchParams.has("client_secret")).toBe(false)
  expect(cookie).toMatch(/HttpOnly/i)
  expect(cookie).toMatch(/Secure/i)
  expect(cookie).toMatch(/SameSite=Lax/i)
  const result = await callback(authorize.searchParams.get("state")!, cookie.split(";")[0])
  expect(result.headers.get("location")).toBe(origin + "/preferences?mcpLink=linked#sec-mcp")
  expect(result.headers.get("set-cookie")).toContain("Max-Age=0")
  const [tokenUrl, options] = mocks.exchange.mock.calls[0]
  expect(tokenUrl.href).toBe(issuer + "oauth/token")
  expect(options.redirect).toBe("error")
  expect(options.body.get("client_secret")).toBe("test-secret")
  const challenge = createHash("sha256").update(options.body.get("code_verifier")).digest("base64url")
  expect(challenge).toBe(authorize.searchParams.get("code_challenge"))
  const [linkRequest, , appToken] = mocks.link.mock.calls[0]
  expect(linkRequest.headers.get("authorization")).toBe("Bearer oauth-token")
  expect(appToken).toBe("app-session")
})

it("rejects starts from another site and requests without an app session", async () => {
  expect((await start("https://other.example.com")).headers.get("location")).toContain("mcpLink=failed")
  expect(mocks.session).not.toHaveBeenCalled()
  mocks.session.mockResolvedValue(null)
  expect((await start()).headers.get("location")).toContain("mcpLink=session")
})

it("keeps an already-linked account in Preferences without starting OAuth", async () => {
  mocks.status.mockResolvedValue({ linked: true })
  const response = await start()
  expect(response.headers.get("location")).toBe(origin + "/preferences?mcpLink=linked#sec-mcp")
  expect(response.headers.get("set-cookie")).toBeNull()
})

it("skips a pending callback's token exchange after a link has been saved elsewhere", async () => {
  const response = await start()
  const state = new URL(response.headers.get("location")!).searchParams.get("state")!
  mocks.status.mockResolvedValue({ linked: true })
  const result = await callback(state, response.headers.get("set-cookie")!.split(";")[0])
  expect(result.headers.get("location")).toBe(origin + "/preferences?mcpLink=linked#sec-mcp")
  expect(result.headers.get("set-cookie")).toContain("Max-Age=0")
  expect(mocks.exchange).not.toHaveBeenCalled()
  expect(mocks.link).not.toHaveBeenCalled()
})

it.each(["wrong state", "duplicate state", "switched session", "missing cookie", "denied"])(
  "rejects a callback with %s before calling Auth0",
  async (failure) => {
    const response = await start()
    const authorize = new URL(response.headers.get("location")!)
    const state = authorize.searchParams.get("state")!
    const cookie = response.headers.get("set-cookie")!.split(";")[0]
    if (failure === "switched session") mocks.session.mockResolvedValue({ accessToken: "second-session" })
    const suffix = failure === "duplicate state" ? "&state=other" : failure === "denied" ? "&error=access_denied" : ""
    const result = await callback(failure === "wrong state" ? "other" : state, failure === "missing cookie" ? "" : cookie, suffix)
    expect(result.headers.get("location")).toBe(origin + "/preferences?mcpLink=failed#sec-mcp")
    expect(mocks.exchange).not.toHaveBeenCalled()
    expect(mocks.link).not.toHaveBeenCalled()
  },
)

it("does not confirm a link when the existing backend rejects it", async () => {
  mocks.link.mockRejectedValue(new Error("Identity already linked"))
  const response = await start()
  const state = new URL(response.headers.get("location")!).searchParams.get("state")!
  const result = await callback(state, response.headers.get("set-cookie")!.split(";")[0])
  expect(result.headers.get("location")).toBe(origin + "/preferences?mcpLink=failed#sec-mcp")
})
