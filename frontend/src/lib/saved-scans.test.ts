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

// The scanner saves the WCAG version first ("WCAG 2.0 A") and the rule after it
// ("WCAG 1.1.1"), so these tests use exactly that form.
describe("WCAG rule numbers", () => {
  function scanWithCriteria(...criteriaPerIssue: string[][]) {
    const base = makeSavedScanDetail().issues[0]
    return makeSavedScanDetail({
      issues: criteriaPerIssue.map((wcag_criteria) => ({ ...base, wcag_criteria })),
    })
  }

  function readWcag(...criteriaPerIssue: string[][]) {
    const scan = scanWithCriteria(...criteriaPerIssue)
    const report = mapSavedScanToReportData(scan)
    return {
      issueList: mapSavedScanToIssueList(scan).map((issue) => issue.wcag),
      report: report.pagesData.flatMap((page) => page.elements.map((element) => element.wcag)),
      // Order: Perceivable, Operable, Understandable, Robust.
      principles: report.wcagPrinciples.map((principle) => principle.issues),
    }
  }

  it("shows the rule, not the version, and counts it under the right principle", () => {
    const rules = ["WCAG 1.1.1", "WCAG 4.1.2", "WCAG 3.1.1"]

    expect(readWcag(...rules.map((rule) => ["WCAG 2.0 A", rule]))).toEqual({
      issueList: rules,
      report: rules,
      principles: [1, 0, 1, 1],
    })
  })

  it("reads the level from the version entry", () => {
    const [issue] = mapSavedScanToIssueList(scanWithCriteria(["WCAG 2.1 AA", "WCAG 1.4.10"]))

    expect(issue).toMatchObject({ wcag: "WCAG 1.4.10", level: "AA" })
  })

  it("uses the first rule when an issue has several", () => {
    expect(readWcag(["WCAG 2.0 A", "WCAG 2.4.4", "WCAG 4.1.2"])).toEqual({
      issueList: ["WCAG 2.4.4"],
      report: ["WCAG 2.4.4"],
      principles: [0, 1, 0, 0],
    })
  })

  it.each([
    [["Best Practice"]],
    // A version alone is not a rule, so it must not count as principle 2.
    [["WCAG 2.0 A"]],
  ])("shows no rule for %j and counts it under Robust", (criteria) => {
    expect(readWcag(criteria)).toEqual({
      issueList: ["Not specified"],
      report: ["Not specified"],
      principles: [0, 0, 0, 1],
    })
  })

  it("still reads the older single-entry form", () => {
    expect(readWcag(["WCAG 1.1.1 A"])).toEqual({
      issueList: ["WCAG 1.1.1 A"],
      report: ["WCAG 1.1.1 A"],
      principles: [1, 0, 0, 0],
    })
  })
})
