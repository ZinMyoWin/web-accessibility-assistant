import { act, render } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"
import { signIn, signOut } from "next-auth/react"
import { AuthProvider, useAuth } from "./AuthContext"

vi.mock("next-auth/react", () => ({
  SessionProvider: ({ children }: { children: React.ReactNode }) => children,
  signIn: vi.fn(),
  signOut: vi.fn(),
  useSession: () => ({ data: { accessToken: "token" }, status: "authenticated" }),
}))

let auth: ReturnType<typeof useAuth>
function Reader() {
  auth = useAuth()
  return null
}

afterEach(() => vi.unstubAllGlobals())

describe("AuthContext", () => {
  it("logs out in the browser even when the server cannot be reached", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("fetch failed")))
    render(<AuthProvider><Reader /></AuthProvider>)

    await act(() => auth.signOut())

    expect(signOut).toHaveBeenCalledWith({ redirect: false })
  })

  it.each([
    ["CredentialsSignin", /Invalid email or password/],
    ["rate_limited", /Too many attempts/],
    ["unavailable", /server is not available/],
  ])("explains the login problem %s", async (error, message) => {
    vi.mocked(signIn).mockResolvedValue({ ok: false, error, status: 401, url: null } as never)
    render(<AuthProvider><Reader /></AuthProvider>)

    await expect(auth.signIn("user@example.com", "password123")).rejects.toThrow(message)
  })
})
