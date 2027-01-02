import { act, fireEvent, render, screen, waitFor } from "@testing-library/react"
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

  /** Opens the page with a server whose answer to "Save" waits until we release it. */
  async function openPageWithSlowSave() {
    let saved = makePreferences({ crawl_depth: 3, request_delay_ms: 250 })
    let release = (_status: number) => {}
    const bodies: Record<string, unknown>[] = []
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      if (String(url).includes("/api/mcp/link")) return Response.json({ linked: false })
      if (init?.method !== "PUT") return Response.json(saved)
      const body = JSON.parse(String(init.body))
      bodies.push(body)
      const status = await new Promise<number>((resolve) => { release = resolve })
      if (status === 422) {
        return Response.json({ detail: [{ loc: ["body", "email_address"], msg: "Value error, The email address is too long." }] }, { status })
      }
      if (status !== 200) return new Response(null, { status })
      saved = { ...saved, ...body }
      return Response.json(saved)
    }))
    render(<PreferencesProvider><PreferencesPage /></PreferencesProvider>)
    await waitFor(() => expect(screen.getByLabelText("Crawl depth")).toHaveValue(3))

    return {
      bodies,
      change: (label: string, value: string) =>
        fireEvent.change(screen.getByLabelText(label), { target: { value } }),
      save: () => fireEvent.click(screen.getByRole("button", { name: "Save preferences" })),
      answer: async (status: number) => act(async () => release(status)),
    }
  }

  it("keeps a setting that was changed while saving, and saves it next time", async () => {
    const page = await openPageWithSlowSave()
    page.change("Crawl depth", "5")
    page.save()
    page.change("Request delay (ms)", "900")
    await page.answer(200)

    expect(screen.getByLabelText("Crawl depth")).toHaveValue(5)
    expect(screen.getByLabelText("Request delay (ms)")).toHaveValue(900)
    expect(screen.getByText("You have unsaved changes")).toBeInTheDocument()

    page.save()
    await page.answer(200)
    expect(page.bodies.at(-1)).toMatchObject({ crawl_depth: 5, request_delay_ms: 900 })
    expect(screen.getByText("All changes saved")).toBeInTheDocument()
  })

  it("does not save twice or discard while it is saving", async () => {
    const page = await openPageWithSlowSave()
    page.change("Crawl depth", "5")
    page.save()

    expect(screen.getByRole("button", { name: "Saving…" })).toBeDisabled()
    expect(screen.getByRole("button", { name: "Discard" })).toBeDisabled()
    await page.answer(200)
    expect(page.bodies).toHaveLength(1)
  })

  it("keeps everything when saving fails", async () => {
    const page = await openPageWithSlowSave()
    page.change("Crawl depth", "5")
    page.save()
    page.change("Request delay (ms)", "900")
    await page.answer(503)

    expect(screen.getByLabelText("Crawl depth")).toHaveValue(5)
    expect(screen.getByLabelText("Request delay (ms)")).toHaveValue(900)
    expect(screen.getByRole("button", { name: "Save preferences" })).toBeEnabled()
    expect(screen.getByText("Failed to save preferences")).toBeInTheDocument()
  })

  it("says what is wrong when the server does not accept a value", async () => {
    const page = await openPageWithSlowSave()
    page.change("Crawl depth", "5")
    page.save()
    await page.answer(422)

    expect(screen.getByText("The email address is too long.")).toBeInTheDocument()
    expect(screen.getByText("You have unsaved changes")).toBeInTheDocument()
  })
})
