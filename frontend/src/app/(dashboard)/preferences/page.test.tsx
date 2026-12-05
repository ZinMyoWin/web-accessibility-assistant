import { fireEvent, render, screen, waitFor } from "@testing-library/react"
import { afterEach, expect, it, vi } from "vitest"
import PreferencesPage from "./page"

vi.mock("@/lib/contexts/PreferencesContext", async () => {
  const { makePreferences } = await import("@/test/make-preferences")
  const preferences = makePreferences()
  return { usePreferences: () => ({ preferences, isLoading: false }) }
})

afterEach(() => vi.unstubAllGlobals())

it("submits the Auth0 link only after confirming the account is unlinked", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => Response.json({ linked: false })))
  render(<PreferencesPage />)
  const button = screen.getByRole("button", { name: "Link Auth0 account" })
  expect(button).toBeDisabled()
  await waitFor(() => expect(button).toBeEnabled())
  const submit = vi.fn((event: Event) => event.preventDefault())
  button.closest("form")!.addEventListener("submit", submit)
  fireEvent.click(button)
  expect(submit).toHaveBeenCalledOnce()
  expect(button.closest("form")).toHaveAttribute("method", "post")
  expect(button.closest("form")).toHaveAttribute("action", "/api/mcp/link/auth0")
})

it("disables the linked button when opening Preferences without a callback URL", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => Response.json({ linked: true })))
  render(<PreferencesPage />)
  const button = await screen.findByRole("button", { name: "Auth0 account linked" })
  const submit = vi.fn((event: Event) => event.preventDefault())
  button.closest("form")!.addEventListener("submit", submit)
  expect(button).toBeDisabled()
  fireEvent.click(button)
  expect(submit).not.toHaveBeenCalled()
})

it("keeps linking disabled when the saved status could not be checked", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(null, { status: 503 })))
  render(<PreferencesPage />)
  expect(await screen.findByText(/Couldn’t check your Auth0 connection/)).toBeVisible()
  expect(screen.getByRole("button", { name: "Link Auth0 account" })).toBeDisabled()
})
