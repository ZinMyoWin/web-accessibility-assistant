import { render, screen } from "@testing-library/react"
import { beforeEach, describe, expect, it, vi } from "vitest"

import { ScanHistoryCompareView } from "./ScanHistoryCompareView"
import { fetchSavedScan, type SavedScanDetail } from "@/lib/saved-scans"
import { makeSavedScanDetail } from "@/test/saved-scan-fixtures"

vi.mock("@/lib/contexts/AuthContext", () => ({
  useAuth: () => ({ token: "test-token" }),
}))

vi.mock("@/lib/saved-scans", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/saved-scans")>()),
  fetchSavedScan: vi.fn(),
}))

const compareIds = ["old", "new"]
const HOME = "https://example.com"
const CONTACT = "https://example.com/contact"
const ABOUT = "https://example.com/about"
const [homeIssue, contactIssue] = makeSavedScanDetail().issues

async function renderComparison(older: Partial<SavedScanDetail>, newer: Partial<SavedScanDetail>) {
  const scans = {
    old: makeSavedScanDetail({ id: "old", score: 80, ...older }),
    new: makeSavedScanDetail({ id: "new", score: 95, started_at: "2026-05-10T08:00:00.000Z", ...newer }),
  }
  vi.mocked(fetchSavedScan).mockImplementation(async (id) => scans[id as "old" | "new"])
  render(<ScanHistoryCompareView compareIds={compareIds} onBack={vi.fn()} />)
  await screen.findByRole("heading", { name: "Scan Comparison" })
}

beforeEach(() => vi.resetAllMocks())

describe("ScanHistoryCompareView", () => {
  it("only compares the pages that both scans checked", async () => {
    await renderComparison(
      { scanned_page_urls: [HOME, CONTACT, ABOUT] },
      { scanned_page_urls: [HOME], issues: [homeIssue] },
    )

    expect(screen.getByRole("heading", { name: "Resolved (0)" })).toBeInTheDocument()
    expect(screen.getByRole("heading", { name: "Persistent (1)" })).toBeInTheDocument()
    expect(screen.getByRole("heading", { name: "Not checked this time (2)" })).toBeInTheDocument()
    expect(screen.getByText("1 problem in the older scan")).toBeInTheDocument()
    expect(screen.getByText("0 problems in the older scan")).toBeInTheDocument()
    expect(screen.getByText("Not comparable")).toBeInTheDocument()
    // New 1, old 1, change 0. The saved summaries would give 2, 2 and 0.
    const totalCard = screen.getByRole("heading", { name: "Total Issues" }).parentElement
    expect(totalCard).toHaveTextContent(/^Total Issues110$/)
    expect(screen.getByText(/only count the 1 page that both scans checked/)).toBeInTheDocument()
    expect(screen.queryByText("+15")).not.toBeInTheDocument()
  })

  it("lists the pages that only the newer scan checked", async () => {
    await renderComparison(
      { scanned_page_urls: [HOME], issues: [homeIssue] },
      { scanned_page_urls: [HOME, CONTACT] },
    )

    expect(screen.getByRole("heading", { name: "Checked only in the newer scan (1)" })).toBeInTheDocument()
    expect(screen.getByText("1 problem found")).toBeInTheDocument()
    expect(screen.getByRole("heading", { name: "New Issues (0)" })).toBeInTheDocument()
  })

  it("looks as before when both scans checked the same pages", async () => {
    await renderComparison({}, { issues: [contactIssue] })

    expect(screen.getByText("+15")).toBeInTheDocument()
    expect(screen.getByRole("heading", { name: "Resolved (1)" })).toBeInTheDocument()
    expect(screen.queryByText(/did not check the same pages/)).not.toBeInTheDocument()
    expect(screen.queryByText("Not comparable")).not.toBeInTheDocument()
    expect(screen.queryByRole("heading", { name: /Not checked this time|Checked only/ })).not.toBeInTheDocument()
  })

  it("says so when the scans have no page in common", async () => {
    await renderComparison(
      { scanned_page_urls: [HOME], issues: [homeIssue] },
      { scanned_page_urls: [CONTACT], issues: [contactIssue] },
    )

    expect(screen.getByText("These scans have no page in common, so their problems cannot be compared.")).toBeInTheDocument()
    expect(screen.getByText("Not comparable")).toBeInTheDocument()
    expect(screen.queryByRole("heading", { name: /Total Issues|High Severity|Resolved|New Issues|Persistent/ })).not.toBeInTheDocument()
    expect(screen.getByRole("heading", { name: "Not checked this time (1)" })).toBeInTheDocument()
  })

  it("says so when neither scan checked any page", async () => {
    const nothing = { scanned_page_urls: [], issues: [] }
    await renderComparison(nothing, nothing)

    expect(screen.getByText("These scans have no page in common, so their problems cannot be compared.")).toBeInTheDocument()
  })
})
