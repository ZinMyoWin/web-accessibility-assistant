import { describe, expect, it } from "vitest"

import { mapSavedScanToIssueList, mapSavedScanToReportData } from "@/lib/saved-scans"
import { makeSavedScanDetail } from "@/test/saved-scan-fixtures"

describe("mapSavedScanToReportData", () => {
  it.each([
    ["queued", 0, "Queued"], ["queued", 1, "Waiting to retry"],
    ["running", 1, "Running"], ["running", 2, "Retrying"], ["error", 3, "Scan failed"],
    ["cancelled", 1, "Scan cancelled"], ["complete", 1, "Not scanned"],
  ] as const)("shows %s on attempt %i without page evidence", (status, workerAttempts, label) => {
    const scan = makeSavedScanDetail({ status, worker_attempts: workerAttempts, issues: [], pages_scanned: 0, pages_skipped: 0,
      scanned_page_urls: [], skipped_page_urls: [], summary: { total_issues: 0, high: 0, medium: 0, low: 0 } })
    expect(mapSavedScanToReportData(scan)).toMatchObject({
      meta: { score: null, status: label, wcagLevel: "Not recorded" }, pagesData: [],
    })
  })

  it("distinguishes skipped-only scans from scans with no automated findings", () => {
    const scan = makeSavedScanDetail({ issues: [], summary: { total_issues: 0, high: 0, medium: 0, low: 0 } })
    expect(mapSavedScanToReportData(scan).meta.status).toBe("No automated findings")
    const skipped = mapSavedScanToReportData({ ...scan, pages_scanned: 0, scanned_page_urls: [] })
    expect(skipped.meta).toMatchObject({ status: "All pages skipped", score: null })
    expect(skipped.pagesData.map((page) => page.status)).toEqual(["skipped"])
  })

  it("keeps findings with no recorded URL without inventing a scanned page", () => {
    const scan = makeSavedScanDetail({ scanned_page_urls: [], skipped_page_urls: [] })
    scan.issues = [{ ...scan.issues[0], page_url: null }]
    const report = mapSavedScanToReportData(scan)
    expect(report.pagesData).toHaveLength(1)
    expect(report.pagesData[0]).toMatchObject({ url: "", status: "unknown", elements: [{ issue: scan.issues[0].message }] })
  })

  it("uses the saved standard and keeps results from a cancelled scan", () => {
    const report = mapSavedScanToReportData(makeSavedScanDetail({ status: "cancelled", wcag_standard: "wcag22aaa" }))
    expect(report.meta).toMatchObject({ score: null, wcagLevel: "WCAG 2.2 AAA", status: "Scan cancelled" })
    expect(report.pagesData.map((page) => page.status)).toEqual(["issues", "issues", "skipped"])
  })

  it("groups issues by affected page and preserves skipped crawl-memory pages", () => {
    const report = mapSavedScanToReportData(makeSavedScanDetail())

    expect(report.meta.pagesScanned).toBe(2)
    expect(report.meta.pagesSkipped).toBe(1)
    expect(report.pagesData).toHaveLength(3)

    const homePage = report.pagesData.find((page) => page.url === "https://example.com")
    const contactPage = report.pagesData.find((page) => page.url === "https://example.com/contact")
    const skippedPage = report.pagesData.find((page) => page.url === "https://example.com/about")

    expect(homePage?.status).toBe("issues")
    expect(homePage?.critical).toBe(1)
    expect(contactPage?.status).toBe("issues")
    expect(contactPage?.serious).toBe(1)
    expect(skippedPage?.status).toBe("skipped")
    expect(skippedPage?.elements).toEqual([])
  })
})

describe("mapSavedScanToIssueList", () => {
  it("preserves persisted screenshot data URLs", () => {
    const dataUrl = "data:image/jpeg;base64,abc123"
    const issues = mapSavedScanToIssueList(
      makeSavedScanDetail({
        issues: [
          {
            rule_id: "image-alt",
            severity: "high",
            element: "<img>",
            message: "Image is missing alternative text.",
            recommendation: "Add alt text.",
            line: 1,
            column: 1,
            source_hint: "<img>",
            dom_path: "html > body > img",
            text_preview: "hero.png",
            screenshot_data_url: dataUrl,
            wcag_criteria: ["WCAG 1.1.1 A"],
            source: "custom",
            page_url: "https://example.com",
          },
        ],
      })
    )

    expect(issues[0].screenshotDataUrl).toBe(dataUrl)
  })
})
