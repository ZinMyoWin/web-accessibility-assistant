import { fireEvent, render, screen, waitFor } from "@testing-library/react"
import { beforeEach, describe, expect, it, vi } from "vitest"
import LoginPage from "./page"

// The checkbox measures itself, which the test browser cannot do.
vi.stubGlobal("ResizeObserver", class {
  observe() {}
  unobserve() {}
  disconnect() {}
})

const replace = vi.fn()
const signIn = vi.fn()
const signInWithGoogle = vi.fn()
let query = ""

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace }),
  useSearchParams: () => new URLSearchParams(query),
}))
vi.mock("@/lib/contexts/AuthContext", () => ({
  useAuth: () => ({ signIn, signInWithGoogle }),
}))

beforeEach(() => {
  vi.clearAllMocks()
  query = ""
})

function logIn() {
  render(<LoginPage />)
  fireEvent.change(screen.getByLabelText(/email/i), { target: { value: "user@example.com" } })
  fireEvent.change(screen.getByLabelText(/^password/i), { target: { value: "password123" } })
  fireEvent.click(screen.getByRole("button", { name: /^log in$/i }))
}

describe("Login page", () => {
  it.each([
    ["callbackUrl=/reports", "/reports"],
    ["callbackUrl=https://evil.example.com", "/dashboard"],
  ])("opens only pages of this website after login (%s)", async (search, target) => {
    query = search
    logIn()
    await waitFor(() => expect(replace).toHaveBeenCalledWith(target))
  })

  it("returns to the requested page after Google sign-in", async () => {
    query = "callbackUrl=/reports"
    render(<LoginPage />)
    fireEvent.click(screen.getByRole("button", { name: "Continue with Google" }))
    await waitFor(() => expect(signInWithGoogle).toHaveBeenCalledWith("/reports"))
  })

  it("explains why Google sign-in came back", () => {
    query = "error=AccessDenied"
    render(<LoginPage />)
    expect(screen.getByRole("alert")).toHaveTextContent("Google sign-in was not completed")
  })
})
