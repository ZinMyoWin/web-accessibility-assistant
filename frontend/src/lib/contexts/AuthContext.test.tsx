import { act, render } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"
import { signIn, signOut } from "next-auth/react"
import { apiFetch } from "@/lib/api"
import { AuthProvider, useAuth } from "./AuthContext"

vi.mock("next-auth/react", () => ({
  SessionProvider: ({ children }: { children: React.ReactNode }) => children,
  signIn: vi.fn(),
  signOut: vi.fn(async () => undefined),
  useSession: () => ({ data: { accessToken: "token" }, status: "authenticated" }),
}))

let auth: ReturnType<typeof useAuth>
function Reader() {
  auth = useAuth()
  return null
}

afterEach(() => {
  vi.unstubAllGlobals()
  vi.clearAllMocks()
})

describe("AuthContext", () => {
  it("logs out in the browser even when the server cannot be reached", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("fetch failed")))
    render(<AuthProvider><Reader /></AuthProvider>)

    await act(() => auth.signOut())

    expect(signOut).toHaveBeenCalledWith({ redirect: false })
  })

  it("opens the login page with a reason when the API ended the session", async () => {
    window.history.replaceState(null, "", "/issues?scanId=7")
    vi.stubGlobal("fetch", vi.fn(async () => Response.json({ detail: "Invalid or expired session." }, { status: 401 })))
    render(<AuthProvider><Reader /></AuthProvider>)

    // Pages often send several requests together. One log-out is enough.
    await act(() => Promise.all([apiFetch("/scans", "token"), apiFetch("/preferences", "token")]))

    expect(signOut).toHaveBeenCalledTimes(1)
    expect(signOut).toHaveBeenCalledWith({
      callbackUrl: "/login?error=session_ended&callbackUrl=%2Fissues%3FscanId%3D7",
    })
  })

  it("does not say that the login ended when the user logs out during a scan", async () => {
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      // The scan asks again after the API ended the session, before the page closes.
      if (url.endsWith("/auth/logout")) await apiFetch("/scans/1", "token")
      return new Response(null, { status: url.endsWith("/auth/logout") ? 200 : 401 })
    }))
    render(<AuthProvider><Reader /></AuthProvider>)

    await act(() => auth.signOut())

    expect(signOut).toHaveBeenCalledTimes(1)
    expect(signOut).toHaveBeenCalledWith({ redirect: false })
  })

  it("does not log out a new login because of an answer to an old one", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(null, { status: 401 })))
    render(<AuthProvider><Reader /></AuthProvider>)

    await act(() => apiFetch("/scans", "token-of-an-earlier-login"))

    expect(signOut).not.toHaveBeenCalled()
  })

  it.each([403, 404, 500])("stays logged in after the answer %i", async (status) => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(null, { status })))
    render(<AuthProvider><Reader /></AuthProvider>)

    await act(() => apiFetch("/scans", "token"))

    expect(signOut).not.toHaveBeenCalled()
  })

  it.each([
    ["CredentialsSignin", /Invalid email or password/],
    ["rate_limited", /Too many attempts/],
    ["unavailable", /server is not available/],
    ["email_unconfirmed", /Confirm your email first/],
  ])("explains the login problem %s", async (error, message) => {
    vi.mocked(signIn).mockResolvedValue({ ok: false, error, status: 401, url: null } as never)
    render(<AuthProvider><Reader /></AuthProvider>)

    await expect(auth.signIn("user@example.com", "password123")).rejects.toThrow(message)
  })

  it.each([
    ["CredentialsSignin", /password is not correct/],
    ["link_invalid", /link does not work anymore/],
  ])("explains the confirmation problem %s", async (error, message) => {
    vi.mocked(signIn).mockResolvedValue({ ok: false, error, status: 401, url: null } as never)
    render(<AuthProvider><Reader /></AuthProvider>)

    await expect(auth.confirmEmail("link-token", "password123")).rejects.toThrow(message)
  })
})
