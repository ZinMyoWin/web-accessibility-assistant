import { act, fireEvent, render, screen } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { fetchSavedScans, type SavedScanListItem } from "@/lib/saved-scans"
import { makeSavedScanDetail } from "@/test/saved-scan-fixtures"
import ScanHistoryPage from "./page"

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }))

vi.mock("@/lib/contexts/AuthContext", () => ({ useAuth: () => ({ token: "test-token" }) }))

vi.mock("@/lib/saved-scans", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/saved-scans")>()),
  fetchSavedScans: vi.fn(),
}))

function answerWith(items: SavedScanListItem[], total = items.length) {
  vi.mocked(fetchSavedScans).mockResolvedValue({ items, total, limit: 10, offset: 0 })
}

async function openPage() {
  render(<ScanHistoryPage />)
  await act(async () => vi.advanceTimersByTimeAsync(0))
}

function addressesOnScreen() {
  return screen.getAllByText(/example\.com\/\w+/).map((element) => element.textContent)
}

beforeEach(() => {
  vi.useFakeTimers()
  // jsdom, the fake browser of these tests, does not have this function.
  Element.prototype.scrollIntoView = vi.fn()
})

afterEach(() => {
  vi.useRealTimers()
  vi.clearAllMocks()
})

describe("Scan history order", () => {
  it("asks the API for the chosen order and goes back to page 1", async () => {
    answerWith([makeSavedScanDetail()], 25)
    await openPage()
    fireEvent.click(screen.getByRole("button", { name: "Next" }))
    await act(async () => vi.advanceTimersByTimeAsync(0))
    expect(fetchSavedScans).toHaveBeenLastCalledWith("test-token", expect.objectContaining({ offset: 10, sort: "newest" }))

    fireEvent.keyDown(screen.getByRole("combobox", { name: "Sort saved scans" }), { key: "ArrowDown" })
    fireEvent.keyDown(screen.getByRole("option", { name: "Most issues" }), { key: "Enter" })
    await act(async () => vi.advanceTimersByTimeAsync(0))

    expect(fetchSavedScans).toHaveBeenLastCalledWith("test-token", expect.objectContaining({ offset: 0, sort: "most" }))
  })

  it("keeps the order of the API", async () => {
    answerWith([
      makeSavedScanDetail({ id: "1", url: "https://example.com/older", started_at: "2026-01-01T00:00:00Z" }),
      makeSavedScanDetail({ id: "2", url: "https://example.com/newer", started_at: "2026-02-01T00:00:00Z" }),
    ])
    await openPage()

    const addresses = addressesOnScreen().join(" ")
    expect(addresses.indexOf("older")).toBeLessThan(addresses.indexOf("newer"))
  })
})
