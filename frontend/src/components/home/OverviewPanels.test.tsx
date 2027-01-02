import { render, screen } from "@testing-library/react"
import { describe, expect, it } from "vitest"

import { OverviewPanels } from "@/components/home/OverviewPanels"
import type { SavedScanDetail } from "@/lib/saved-scans"
import { mapSavedScanToScanResponse } from "@/lib/scan-polling"
import { makeSavedScanDetail } from "@/test/saved-scan-fixtures"

function renderPanels(scan: SavedScanDetail) {
  const result = mapSavedScanToScanResponse(scan)
  render(<OverviewPanels counts={result.summary} maxSeverityCount={1} categories={[]} result={result} />)
}

describe("OverviewPanels", () => {
  it("lists the pages that could not be scanned with the reason", () => {
    renderPanels(makeSavedScanDetail({
      unscanned_pages: [{ url: "https://example.com/missing", reason: "Page not found (404)" }],
    }))

    expect(screen.getByText("Pages that could not be scanned")).toBeInTheDocument()
    expect(screen.getByText("https://example.com/missing: Page not found (404)")).toBeInTheDocument()
  })

  it("does not show that list when every page was scanned", () => {
    renderPanels(makeSavedScanDetail())

    expect(screen.queryByText("Pages that could not be scanned")).not.toBeInTheDocument()
  })
})
