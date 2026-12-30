import { fireEvent, render, screen, waitFor } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import SignupPage from "@/app/signup/page"
import RegisterPage from "./page"

// The checkbox measures itself, which the test browser cannot do.
class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}

vi.mock("next/navigation", () => ({ useRouter: () => ({}), usePathname: () => "/register" }))
vi.mock("@/lib/contexts/AuthContext", () => ({ useAuth: () => ({}) }))

const fetchMock = vi.fn()
beforeEach(() => {
  vi.stubGlobal("ResizeObserver", ResizeObserverStub)
  vi.stubGlobal("fetch", fetchMock.mockReset())
})
afterEach(() => vi.unstubAllGlobals())

function fillIn() {
  fireEvent.change(screen.getByLabelText(/name/i), { target: { value: "Anna" } })
  fireEvent.change(screen.getByLabelText(/email/i), { target: { value: "anna@example.com" } })
  fireEvent.change(screen.getByLabelText(/^password/i), { target: { value: "password123" } })
  const terms = screen.queryByRole("checkbox")
  if (terms) fireEvent.click(terms)
  fireEvent.click(screen.getByRole("button", { name: /create account/i }))
}

describe.each([["/register", RegisterPage], ["/signup", SignupPage]])("sign-up on %s", (_path, Page) => {
  it("asks the user to open the email and does not log in", async () => {
    fetchMock.mockResolvedValue(Response.json({ message: "sent" }))
    render(<Page />)
    fillIn()

    const heading = await screen.findByRole("heading", { name: "Check your email" })
    // Screen readers continue at the new text, not at the removed form.
    await waitFor(() => expect(heading).toHaveFocus())
    expect(screen.getByText("anna@example.com")).toBeInTheDocument()
    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(String(fetchMock.mock.calls[0][0])).toMatch(/\/auth\/signup$/)
  })

  it.each([
    ["the server's answer", () => Response.json({ detail: "We cannot send emails right now." }, { status: 503 }), /cannot send emails/],
    ["no connection", () => { throw new TypeError("Failed to fetch") }, /server is not available/],
  ])("keeps the form and explains %s", async (_problem, answer, message) => {
    fetchMock.mockImplementation(async () => answer())
    render(<Page />)
    fillIn()

    expect(await screen.findByRole("alert")).toHaveTextContent(message)
    expect(screen.getByLabelText(/email/i)).toHaveValue("anna@example.com")
  })
})
