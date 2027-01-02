import type {
  IssueSeverity,
  SavedScanIssue,
  SavedScanDetail,
  ReportSeverityKey,
  ReportSeverityBreakdownItem,
  ReportWcagPrincipleItem,
  ReportPageRow,
  ReportCategoryGroup,
  ReportViewData,
} from "./types"
import {
  deriveIssueCategory,
  getIssueWcagReference,
  buildFinderHint,
  WCAG_CRITERION_PATTERN,
} from "./issues"
import { scanStatusLabel } from "@/lib/scan-status"

export function mapSavedScanToReportData(scan: SavedScanDetail): ReportViewData {
  const pageUrl = scan.final_url || scan.requested_url
  const total = scan.summary.total_issues
  const score = scan.status === "complete" && scan.pages_scanned > 0
    ? scan.score ?? calculateAccessibilityScore(scan)
    : null

  const criticalCount = scan.summary.high
  const seriousCount = scan.summary.medium
  const moderateCount = 0
  const minorCount = scan.summary.low

  const severityBreakdown: ReportSeverityBreakdownItem[] = [
    {
      key: "critical",
      label: "Critical",
      count: criticalCount,
      fraction: total > 0 ? criticalCount / total : 0,
    },
    {
      key: "serious",
      label: "Serious",
      count: seriousCount,
      fraction: total > 0 ? seriousCount / total : 0,
    },
    {
      key: "moderate",
      label: "Moderate",
      count: moderateCount,
      fraction: total > 0 ? moderateCount / total : 0,
    },
    {
      key: "minor",
      label: "Minor",
      count: minorCount,
      fraction: total > 0 ? minorCount / total : 0,
    },
  ]

  const issuesByPage = new Map<string, typeof scan.issues>()
  for (const issue of scan.issues) {
    const issuePageUrl = issue.page_url || ""
    const existingIssues = issuesByPage.get(issuePageUrl) ?? []
    existingIssues.push(issue)
    issuesByPage.set(issuePageUrl, existingIssues)
  }

  const scannedPageUrls = uniqueUrls(
    (scan.scanned_page_urls ?? []).concat(
      scan.issues.flatMap((issue) => issue.page_url ? [issue.page_url] : [])
    )
  )
  const skippedPageUrls = uniqueUrls(scan.skipped_page_urls ?? []).filter(
    (url) => !scannedPageUrls.includes(url)
  )

  const pagesData: ReportPageRow[] = [
    ...[...scannedPageUrls, ...(issuesByPage.has("") ? [""] : [])].map((issuePageUrl) => {
      const pageIssues = issuesByPage.get(issuePageUrl) ?? []
      const pageCritical = pageIssues.filter((issue) => issue.severity === "high").length
      const pageSerious = pageIssues.filter((issue) => issue.severity === "medium").length
      const pageMinor = pageIssues.filter((issue) => issue.severity === "low").length

      return {
        url: issuePageUrl,
        status: !issuePageUrl ? ("unknown" as const) : pageIssues.length === 0 ? ("pass" as const) : ("issues" as const),
        issues: pageIssues.length,
        critical: pageCritical,
        serious: pageSerious,
        moderate: 0,
        minor: pageMinor,
        elements: pageIssues.map((issue) => ({
          element: issue.element,
          issue: issue.message,
          severity: toReportSeverity(issue.severity),
          wcag: getIssueWcagReference(issue.wcag_criteria ?? []),
          selector: issue.dom_path || issue.source_hint || issue.element,
          line: issue.line,
          column: issue.column,
          sourceHint: issue.source_hint,
          domPath: issue.dom_path,
          textPreview: issue.text_preview,
          finderHint: issuePageUrl ? buildFinderHint(issue, issuePageUrl) : "The page URL was not recorded for this finding.",
        })),
      }
    }),
    ...skippedPageUrls.map((skippedUrl) => ({
      url: skippedUrl,
      status: "skipped" as const,
      issues: 0,
      critical: 0,
      serious: 0,
      moderate: 0,
      minor: 0,
      elements: [],
    })),
    ...(scan.unscanned_pages ?? []).map(({ url, reason }) => ({
      url,
      reason,
      status: "unscanned" as const,
      issues: 0,
      critical: 0,
      serious: 0,
      moderate: 0,
      minor: 0,
      elements: [],
    })),
  ]

  const wcagPrinciples = buildWcagPrinciples(scan.issues)
  const categoriesData = buildCategories(scan.issues)

  return {
    meta: {
      url: pageUrl,
      scanDate: formatReportDate(scan.started_at),
      scanMode: scan.mode === "multi" ? "Multi-page" : "Single page",
      totalIssues: total,
      wcagLevel: formatWcagLevel(scan.wcag_standard),
      status: reportStatus(scan),
      score,
      pagesScanned: scan.pages_scanned,
      pagesSkipped: scan.pages_skipped,
      scanDuration: formatDuration(scan.duration_seconds),
      breadcrumb: [
        { label: "Dashboard", href: "/" },
        { label: "Scan History", href: "/scan-history" },
        { label: "Report", href: "#" },
      ],
    },
    severityBreakdown,
    wcagPrinciples,
    pagesData,
    categoriesData,
    aiSuggestions: [],
  }
}

function reportStatus(scan: SavedScanDetail): string {
  switch (scan.status) {
    case "error": return "Scan failed"
    case "cancelled": return "Scan cancelled"
    case "queued":
    case "running":
      return scanStatusLabel(scan)
  }
  if (scan.summary.total_issues > 0) return "Action needed"
  if (scan.pages_scanned > 0) return "No automated findings"
  return scan.pages_skipped > 0 ? "All pages skipped" : "Not scanned"
}

function calculateAccessibilityScore(scan: SavedScanDetail): number {
  const issuePenalty =
    scan.summary.high * 12 + scan.summary.medium * 4 + scan.summary.low * 1
  const normalizedPenalty = issuePenalty / scan.pages_scanned

  return Math.max(0, Math.min(100, Math.round(100 - normalizedPenalty)))
}

function formatWcagLevel(value?: string | null): string {
  const match = /^(?:wcag)?(2(?:\.?[12])?)(a{1,3})$/i.exec(value ?? "")
  if (!match) return "Not recorded"
  const version = match[1].replace(".", "")
  return `WCAG 2.${version[1] ?? "0"} ${match[2].toUpperCase()}`
}

function uniqueUrls(urls: string[]): string[] {
  const seen = new Set<string>()
  return urls.filter((url) => {
    if (!url || seen.has(url)) {
      return false
    }
    seen.add(url)
    return true
  })
}

function toReportSeverity(severity: IssueSeverity): ReportSeverityKey {
  if (severity === "high") {
    return "critical"
  }
  if (severity === "medium") {
    return "serious"
  }
  return "minor"
}

function formatReportDate(iso: string): string {
  return new Date(iso).toLocaleString("en-GB", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    timeZoneName: "short",
  })
}

function formatDuration(seconds: number | null): string {
  if (seconds == null) {
    return "-"
  }
  const minutes = Math.floor(seconds / 60)
  const remainingSeconds = seconds % 60
  return `${minutes}m ${String(remainingSeconds).padStart(2, "0")}s`
}

function buildWcagPrinciples(issues: SavedScanIssue[]): ReportWcagPrincipleItem[] {
  const count = {
    perceivable: 0,
    operable: 0,
    understandable: 0,
    robust: 0,
  }

  for (const issue of issues) {
    const criteria = issue.wcag_criteria ?? []
    const digits = criteria.map((criterion) => criterion.match(WCAG_CRITERION_PATTERN)?.[1]).filter(Boolean) as string[]

    if (digits.includes("1")) {
      count.perceivable += 1
    } else if (digits.includes("2")) {
      count.operable += 1
    } else if (digits.includes("3")) {
      count.understandable += 1
    } else if (digits.includes("4")) {
      count.robust += 1
    } else {
      count.robust += 1
    }
  }

  return [
    { name: "Perceivable", issues: count.perceivable, desc: "Content adaptable and distinguishable" },
    { name: "Operable", issues: count.operable, desc: "Keyboard, timing, seizures, navigation" },
    { name: "Understandable", issues: count.understandable, desc: "Readable, predictable, input assistance" },
    { name: "Robust", issues: count.robust, desc: "Compatible with assistive technologies" },
  ]
}

function buildCategories(issues: SavedScanIssue[]): ReportCategoryGroup[] {
  const categoryMap = new Map<string, ReportCategoryGroup>()

  for (const issue of issues) {
    const name = deriveIssueCategory(issue)
    const existing =
      categoryMap.get(name) ??
      {
        name,
        critical: 0,
        serious: 0,
        moderate: 0,
        minor: 0,
        total: 0,
      }

    const severity = toReportSeverity(issue.severity)
    existing[severity] += 1
    existing.total += 1
    categoryMap.set(name, existing)
  }

  return Array.from(categoryMap.values()).sort((a, b) => b.total - a.total)
}
