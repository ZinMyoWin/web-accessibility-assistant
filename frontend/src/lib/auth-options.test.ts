// @vitest-environment node
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { authOptions } from "./auth-options"

type Authorize = (credentials: Record<string, string>, request: { headers: Record<string, string> }) => Promise<unknown>
const { authorize } = (authOptions.providers[0] as unknown as { options: { authorize: Authorize } }).options
const login = { email: "user@example.com", password: "password123" }
const confirm = { verificationToken: "link-token", password: "password123" }
const fetchMock = vi.fn()

beforeEach(() => vi.stubGlobal("fetch", fetchMock))
afterEach(() => {
  fetchMock.mockReset()
  vi.unstubAllGlobals()
  vi.unstubAllEnvs()
})

describe("email login", () => {
  it.each([
    [429, login, "rate_limited"],
    [503, login, "unavailable"],
    [403, login, "email_unconfirmed"],
    [400, confirm, "link_invalid"],
    [503, confirm, "unavailable"],
  ])("says what went wrong for status %s", async (status, credentials, code) => {
    fetchMock.mockResolvedValue(new Response("{}", { status }))
    await expect(authorize(credentials, { headers: {} })).rejects.toThrow(code)
  })

  it("reports a server that cannot be reached", async () => {
    fetchMock.mockRejectedValue(new TypeError("fetch failed"))
    await expect(authorize(login, { headers: {} })).rejects.toThrow("unavailable")
  })

  it("treats a wrong password as a wrong password", async () => {
    fetchMock.mockResolvedValue(new Response("{}", { status: 401 }))
    await expect(authorize(login, { headers: {} })).resolves.toBeNull()
  })

  it("sends the link and the password together to confirm an address", async () => {
    const user = { id: "1", name: "A", email: "a@example.com", created_at: "x" }
    fetchMock.mockResolvedValue(Response.json({ token: "session", user }))

    await expect(authorize(confirm, { headers: {} })).resolves.toMatchObject({ accessToken: "session" })
    expect(fetchMock.mock.calls[0][0]).toMatch(/\/auth\/verify-email$/)
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ token: "link-token", password: "password123" })
  })

  it("passes on the visitor's address only from the trusted host", async () => {
    fetchMock.mockImplementation(async () => new Response("{}", { status: 401 }))
    vi.stubEnv("OAUTH_PROXY_SECRET", "shared")
    const request = { headers: { "x-real-ip": "203.0.113.7" } }

    await authorize(login, request)
    expect(fetchMock.mock.calls[0][1].headers).not.toHaveProperty("X-Client-IP")

    vi.stubEnv("VERCEL", "1")
    await authorize(login, request)
    expect(fetchMock.mock.calls[1][1].headers).toMatchObject({
      "X-Client-IP": "203.0.113.7", "X-OAuth-Proxy-Secret": "shared",
    })
  })
})

describe("Google login", () => {
  const signIn = (profile: object) => authOptions.callbacks!.signIn!({
    account: { provider: "google", providerAccountId: "1", type: "oauth" }, user: { id: "1" }, profile,
  } as never)

  it("refuses an email address that Google has not verified", async () => {
    vi.stubEnv("OAUTH_PROXY_SECRET", "shared")
    fetchMock.mockImplementation(async () => Response.json({ token: "t", user: { id: "1", name: "A", email: "a@example.com", created_at: "x" } }))
    const profile = { email: "a@example.com", name: "A", sub: "1" }

    expect(await signIn({ ...profile, email_verified: false })).toBe(false)
    expect(await signIn(profile)).toBe(false)
    expect(fetchMock).not.toHaveBeenCalled()
    expect(await signIn({ ...profile, email_verified: true })).toBe(true)
  })
})
