import { fireEvent, render, screen } from "@testing-library/react"
import { describe, expect, it } from "vitest"

import { PagesPrintView, PagesTab } from "@/components/reports/PagesTab"
import { mapSavedScanToReportData } from "@/lib/saved-scans"
import { makeSavedScanDetail } from "@/test/saved-scan-fixtures"

describe("PagesTab", () => {
  it("renders scanned, issue, and skipped page groups from saved scan data", () => {
    const report = mapSavedScanToReportData(makeSavedScanDetail())

    render(<PagesTab pagesData={report.pagesData} />)

    expect(screen.getByText("Pages in this scan")).toBeInTheDocument()
    expect(screen.getByText(/2 scanned/)).toBeInTheDocument()
    expect(screen.getByText(/1 skipped/)).toBeInTheDocument()
    expect(screen.getAllByText("https://example.com").length).toBeGreaterThan(0)
    expect(screen.getAllByText("Scanned · Issues").length).toBeGreaterThan(0)
    expect(screen.getByText("Image is missing alternative text.")).toBeInTheDocument()

    fireEvent.click(screen.getByRole("button", { name: /https:\/\/example.com\/about/ }))

    expect(screen.getByRole("button", { name: /https:\/\/example.com\/about/ })).toHaveAttribute("aria-pressed", "true")
    expect(screen.getByRole("button", { name: /https:\/\/example.com\/contact/ })).toHaveAttribute("aria-pressed", "false")
    expect(screen.getAllByText("Skipped").length).toBeGreaterThan(0)
    expect(screen.getByText("Skipped by crawl memory")).toBeInTheDocument()
    expect(
      screen.getByText(/already scanned on the same domain/)
    ).toBeInTheDocument()
  })

  it("shows why a page could not be scanned", () => {
    const report = mapSavedScanToReportData(
      makeSavedScanDetail({
        unscanned_pages: [{ url: "https://example.com/missing", reason: "Page not found (404)" }],
      })
    )

    render(<PagesTab pagesData={report.pagesData} />)

    expect(screen.getByText("2 scanned · 1 skipped · 1 could not be scanned")).toBeInTheDocument()
    fireEvent.click(screen.getByRole("button", { name: /https:\/\/example.com\/missing/ }))
    expect(screen.getByRole("heading", { name: "https://example.com/missing" })).toBeInTheDocument()
    expect(screen.getByText(/This page could not be scanned, so its problems are unknown/)).toBeInTheDocument()
    expect(screen.getAllByText("Page not found (404)").length).toBeGreaterThan(0)
    expect(screen.queryByText(/no issues were detected/)).not.toBeInTheDocument()
  })

  it("shows an empty state when no page data is available", () => {
    render(<PagesTab pagesData={[]} />)

    expect(
      screen.getByText("No page-level scan data is available for this report.")
    ).toBeInTheDocument()
  })
})

describe("PagesPrintView", () => {
  it("shows the problems of all pages without a click, on paper only", () => {
    const [issue] = makeSavedScanDetail().issues
    const report = mapSavedScanToReportData(
      makeSavedScanDetail({
        scanned_page_urls: ["https://example.com/a", "https://example.com/b", "https://example.com/c"],
        skipped_page_urls: ["https://example.com/old"],
        issues: ["a", "b", "c"].map((name) => ({
          ...issue,
          message: `Problem on page ${name}`,
          page_url: `https://example.com/${name}`,
        })),
      })
    )

    render(<PagesPrintView pagesData={report.pagesData} />)

    expect(screen.getByRole("region", { name: "Pages in this scan" })).toHaveClass("hidden", "print:block")
    expect(screen.getByRole("heading", { level: 2, name: "Pages in this scan" })).toBeInTheDocument()
    expect(screen.getByText(/3 scanned · 1 skipped/)).toBeInTheDocument()
    for (const name of ["a", "b", "c"]) {
      expect(screen.getByText(`Problem on page ${name}`)).toBeInTheDocument()
    }
    expect(screen.getByRole("heading", { name: "https://example.com/old" })).toBeInTheDocument()
    expect(screen.getByText(/already scanned on the same domain/)).toBeInTheDocument()
  })

  it("shows the empty state when no page data is available", () => {
    render(<PagesPrintView pagesData={[]} />)

    expect(
      screen.getByText("No page-level scan data is available for this report.")
    ).toBeInTheDocument()
  })
})
