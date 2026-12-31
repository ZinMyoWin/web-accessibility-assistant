// @vitest-environment node
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { POST } from "./route"

const SECRET = "shared-secret"
const fetchMock = vi.fn()

beforeEach(() => {
  vi.stubGlobal("fetch", fetchMock.mockReset())
  vi.stubEnv("OAUTH_PROXY_SECRET", SECRET)
})
afterEach(() => {
  vi.unstubAllGlobals()
  vi.unstubAllEnvs()
})

function send(action: string, headers: Record<string, string> = {}) {
  const request = new Request(`https://website.example/api/account/${action}`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...headers },
    body: JSON.stringify({ email: "anna@example.com" }),
  })
  return POST(request, { params: Promise.resolve({ action }) })
}

describe("account requests through the website server", () => {
  it.each(["signup", "forgot-password", "reset-password"])("counts %s for each visitor on Vercel", async (action) => {
    vi.stubEnv("VERCEL", "1")
    fetchMock.mockImplementation(async () => Response.json({ message: "sent" }))

    const answer = await send(action, { "x-real-ip": "203.0.113.7" })

    const [url, request] = fetchMock.mock.calls[0]
    expect(url).toMatch(new RegExp(`/auth/${action}$`))
    expect(request.headers).toMatchObject({ "X-Client-IP": "203.0.113.7", "X-OAuth-Proxy-Secret": SECRET })
    expect(JSON.parse(request.body)).toEqual({ email: "anna@example.com" })
    // The browser gets the message and nothing else.
    expect(await answer.json()).toEqual({ message: "sent" })
    expect(JSON.stringify([...answer.headers])).not.toContain(SECRET)
  })

  it("does not trust an address that a visitor could have made up", async () => {
    fetchMock.mockImplementation(async () => Response.json({ message: "sent" }))

    await send("signup", { "x-real-ip": "203.0.113.7", "X-Client-IP": "203.0.113.8" })

    expect(fetchMock.mock.calls[0][1].headers).toEqual({ "Content-Type": "application/json" })
  })

  it("passes on the answer of the API", async () => {
    fetchMock.mockResolvedValue(Response.json({ detail: "We cannot send emails right now." }, { status: 503 }))

    const answer = await send("forgot-password")

    expect(answer.status).toBe(503)
    expect(await answer.json()).toEqual({ detail: "We cannot send emails right now." })
  })

  it("explains an API that cannot be reached", async () => {
    fetchMock.mockRejectedValue(new TypeError("fetch failed"))

    const answer = await send("signup")

    expect(answer.status).toBe(503)
    expect((await answer.json()).detail).toMatch(/server is not available/)
  })

  it.each(["login", "google", "../scans"])("does not open other API addresses such as %s", async (action) => {
    expect((await send(action)).status).toBe(404)
    expect(fetchMock).not.toHaveBeenCalled()
  })
})
