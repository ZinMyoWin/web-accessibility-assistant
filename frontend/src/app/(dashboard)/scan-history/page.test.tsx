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

/** The filter buttons have the same words, so look only in the list. */
function statusOnScreen(label: string) {
  return screen.queryAllByText(label).some((element) => !element.closest("button[aria-pressed]"))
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

describe("Scan history search", () => {
  it("shows the hint with a real … character", async () => {
    answerWith([makeSavedScanDetail()])
    await openPage()

    expect(screen.getByRole("searchbox", { name: "Search scans by URL or domain" }))
      .toHaveAttribute("placeholder", "Search by URL or domain…")
  })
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

describe("Scan history while a scan is running", () => {
  const running = makeSavedScanDetail({ status: "running", completed_at: null })

  it("shows the end of a scan without a reload, and then stops asking", async () => {
    answerWith([running])
    await openPage()
    expect(statusOnScreen("Running")).toBe(true)

    answerWith([{ ...running, status: "complete" }])
    await act(async () => vi.advanceTimersByTimeAsync(5000))
    expect(statusOnScreen("Running")).toBe(false)
    expect(statusOnScreen("Complete")).toBe(true)

    const requests = vi.mocked(fetchSavedScans).mock.calls.length
    await act(async () => vi.advanceTimersByTimeAsync(30_000))
    expect(fetchSavedScans).toHaveBeenCalledTimes(requests)
  })

  it("keeps the list on the screen while it asks, also when one question fails", async () => {
    answerWith([running])
    await openPage()

    vi.mocked(fetchSavedScans).mockRejectedValueOnce(new Error("Failed to fetch"))
    await act(async () => vi.advanceTimersByTimeAsync(5000))
    expect(screen.queryByRole("alert")).not.toBeInTheDocument()
    expect(screen.queryByText("Loading saved scans...")).not.toBeInTheDocument()

    answerWith([{ ...running, status: "complete" }])
    await act(async () => vi.advanceTimersByTimeAsync(5000))
    expect(statusOnScreen("Complete")).toBe(true)
  })
})
