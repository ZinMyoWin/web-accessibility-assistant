import { fireEvent, render, screen } from "@testing-library/react"
import { expect, it, vi } from "vitest"
import PreferencesPage from "./page"

vi.mock("@/lib/contexts/PreferencesContext", async () => {
  const { makePreferences } = await import("@/test/make-preferences")
  const preferences = makePreferences()
  return { usePreferences: () => ({ preferences, isLoading: false }) }
})

it("submits the Auth0 link from the Preferences button", () => {
  render(<PreferencesPage />)
  const button = screen.getByRole("button", { name: "Link Auth0 account" })
  const submit = vi.fn((event: Event) => event.preventDefault())
  button.closest("form")!.addEventListener("submit", submit)
  fireEvent.click(button)
  expect(submit).toHaveBeenCalledOnce()
  expect(button.closest("form")).toHaveAttribute("method", "post")
  expect(button.closest("form")).toHaveAttribute("action", "/api/mcp/link/auth0")
})
