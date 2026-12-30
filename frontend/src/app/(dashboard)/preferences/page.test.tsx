import { fireEvent, render, screen, waitFor } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"
import { PreferencesProvider } from "@/lib/contexts/PreferencesContext"
import { makePreferences } from "@/test/make-preferences"
import PreferencesPage from "./page"

vi.mock("@/lib/contexts/AuthContext", () => ({
  useAuth: () => ({ status: "authenticated", token: "test-token" }),
}))

afterEach(() => vi.unstubAllGlobals())

describe("Preferences page", () => {
  it("does not offer default values for saving when loading failed", async () => {
    let failing = true
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      if (String(url).includes("/api/mcp/link")) return Response.json({ linked: false })
      return failing ? new Response(null, { status: 503 }) : Response.json(makePreferences({ crawl_depth: 7 }))
    }))
    render(<PreferencesProvider><PreferencesPage /></PreferencesProvider>)

    expect(await screen.findByRole("alert")).toHaveTextContent("Your preferences could not be loaded")
    expect(screen.queryByLabelText("Crawl depth")).not.toBeInTheDocument()

    failing = false
    fireEvent.click(screen.getByRole("button", { name: "Try again" }))

    await waitFor(() => expect(screen.getByLabelText("Crawl depth")).toHaveValue(7))
  })
})
