import { fireEvent, render, screen, waitFor } from "@testing-library/react"
import { beforeEach, describe, expect, it, vi } from "vitest"
import VerifyEmailPage from "./page"

const replace = vi.fn()
const confirmEmail = vi.fn()
let query = ""

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace }),
  useSearchParams: () => new URLSearchParams(query),
}))
vi.mock("@/lib/contexts/AuthContext", () => ({ useAuth: () => ({ confirmEmail }) }))

beforeEach(() => {
  vi.resetAllMocks()
  query = "token=link-token"
})

function submit() {
  fireEvent.change(screen.getByLabelText(/^password/i), { target: { value: "password123" } })
  fireEvent.click(screen.getByRole("button", { name: "Confirm and log in" }))
}

describe("Confirm email page", () => {
  it("does nothing until the user enters the password", () => {
    render(<VerifyEmailPage />)
    expect(confirmEmail).not.toHaveBeenCalled()

    fireEvent.click(screen.getByRole("button", { name: "Confirm and log in" }))
    expect(screen.getByRole("alert")).toHaveTextContent("Enter your password.")
    expect(confirmEmail).not.toHaveBeenCalled()
  })

  it("confirms the address and opens the dashboard", async () => {
    render(<VerifyEmailPage />)
    submit()
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/dashboard"))
    expect(confirmEmail).toHaveBeenCalledWith("link-token", "password123")
  })

  it("explains a problem and lets the user try again", async () => {
    confirmEmail.mockRejectedValue(new Error("This link does not work anymore."))
    render(<VerifyEmailPage />)
    submit()
    expect(await screen.findByRole("alert")).toHaveTextContent("does not work anymore")
    expect(screen.getByRole("button", { name: "Confirm and log in" })).toBeEnabled()
    expect(replace).not.toHaveBeenCalled()
  })

  it("explains an address without a token", () => {
    query = ""
    render(<VerifyEmailPage />)
    expect(screen.getByRole("alert")).toHaveTextContent("not complete")
    expect(screen.queryByRole("button", { name: "Confirm and log in" })).not.toBeInTheDocument()
  })
})
