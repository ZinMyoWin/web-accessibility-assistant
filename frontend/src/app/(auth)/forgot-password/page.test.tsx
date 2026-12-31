import { fireEvent, render, screen } from "@testing-library/react"
import { afterEach, expect, it, vi } from "vitest"
import ForgotPasswordPage from "./page"

afterEach(() => vi.unstubAllGlobals())

it("shows that no email can be sent, instead of saying that it was sent", async () => {
  const detail = "We cannot send emails right now, so you cannot get a reset link."
  const fetchMock = vi.fn(async () => Response.json({ detail }, { status: 503 }))
  vi.stubGlobal("fetch", fetchMock)
  render(<ForgotPasswordPage />)

  fireEvent.change(screen.getByLabelText(/email/i), { target: { value: "anna@example.com" } })
  fireEvent.click(screen.getByRole("button", { name: /send/i }))

  expect(await screen.findByRole("alert")).toHaveTextContent(detail)
  expect(screen.queryByText(/has been sent/)).not.toBeInTheDocument()
  // Through our own website, which tells the API who the visitor is.
  expect(fetchMock).toHaveBeenCalledWith("/api/account/forgot-password", expect.anything())
})
