import { fireEvent, render, screen, within } from "@testing-library/react"
import { describe, expect, it, vi } from "vitest"

import ReportsPage from "@/app/(dashboard)/reports/page"
import { fetchRepairSuggestionGroups, fetchSavedScan } from "@/lib/saved-scans"
import { makeSavedScanDetail } from "@/test/saved-scan-fixtures"

vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams("scanId=scan-1"),
}))

vi.mock("@/lib/contexts/AuthContext", () => ({
  useAuth: () => ({ token: "test-token" }),
}))

// Only the network calls are fake; the real report mapping still runs.
vi.mock("@/lib/saved-scans", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/saved-scans")>()),
  fetchSavedScan: vi.fn(),
  fetchRepairSuggestionGroups: vi.fn(),
}))

describe("ReportsPage printing", () => {
  it("keeps the problems of all pages in the print section while the AI tab is open", async () => {
    vi.mocked(fetchSavedScan).mockResolvedValue(makeSavedScanDetail())
    vi.mocked(fetchRepairSuggestionGroups).mockResolvedValue({ scan_id: "scan-1", groups: [] })

    render(<ReportsPage />)
    // Radix tabs change on mouse down, not on click.
    fireEvent.mouseDown(await screen.findByRole("tab", { name: "AI Repair Suggestions" }), { button: 0 })
    expect(await screen.findByText(/No grouped accessibility issues/)).toBeInTheDocument()

    const printSection = screen.getByRole("region", { name: "Pages in this scan" })
    expect(within(printSection).getByText("Image is missing alternative text.")).toBeInTheDocument()
    expect(within(printSection).getByText("Link text is vague.")).toBeInTheDocument()
  })
})
