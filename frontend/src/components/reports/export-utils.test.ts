import { describe, expect, it } from "vitest"
import { mapSavedScanToReportData } from "@/lib/saved-scans"
import { makeSavedScanDetail } from "@/test/saved-scan-fixtures"
import { buildCSV } from "./export-utils"

describe("CSV report", () => {
  it("shows text from a scanned website as text, never as a formula", () => {
    const report = mapSavedScanToReportData(makeSavedScanDetail())
    report.pagesData = [{
      ...report.pagesData[0],
      url: "https://example.com",
      elements: [
        { issue: '=HYPERLINK("https://evil.example","Open")', element: "@SUM(A1)", severity: "high", wcag: "1.1.1" },
        { issue: "+1", element: "-2\r\nnext", severity: "high", wcag: "1.1.1" },
      ],
    }] as never

    const csv = buildCSV(report)

    expect(csv).toContain(`"'=HYPERLINK(""https://evil.example"",""Open"")"`)
    expect(csv).toContain("'@SUM(A1)")
    expect(csv).toContain(`'+1,high,1.1.1,"'-2\r\nnext"`)
  })

  it("starts with the mark that tells Excel how to read letters such as é", () => {
    const report = mapSavedScanToReportData(makeSavedScanDetail())
    report.meta.url = "https://example.com/café"

    const csv = buildCSV(report)

    expect(csv.startsWith("\uFEFF")).toBe(true)
    expect(csv.lastIndexOf("\uFEFF")).toBe(0)
    expect(csv).toContain("café")
  })

  it("gives the reason for a page that could not be scanned", () => {
    const report = mapSavedScanToReportData(makeSavedScanDetail({
      unscanned_pages: [{ url: "https://example.com/missing", reason: "Page not found (404)" }],
    }))

    expect(buildCSV(report)).toContain("https://example.com/missing,unscanned,0,0,0,0,0,Page not found (404)")
  })

  it("leaves out the suggestions table when there are none", () => {
    const report = mapSavedScanToReportData(makeSavedScanDetail())
    expect(buildCSV({ ...report, aiSuggestions: [] })).not.toContain("AI Repair Suggestions")
  })
})
