import type {
  SavedScanListItem,
  SavedScanIssue,
  SavedScanDetail,
  IssueListItem,
} from "./types"

export function getSavedScanTotalIssues(scan: SavedScanListItem): number {
  return scan.summary.total_issues
}

export function getSavedScanDomain(scan: SavedScanListItem): string {
  try {
    return new URL(scan.url).hostname
  } catch {
    return scan.url.split("/")[0] || scan.url
  }
}

export function mapSavedScanToIssueList(scan: SavedScanDetail): IssueListItem[] {
  const pageUrl = scan.final_url || scan.requested_url

  const pagesByRule = new Map<string, Set<string>>()
  for (const issue of scan.issues) {
    if (!issue.page_url) continue
    const pages = pagesByRule.get(issue.rule_id) ?? new Set<string>()
    pages.add(issue.page_url)
    pagesByRule.set(issue.rule_id, pages)
  }

  return scan.issues.map((issue, index) => {
    const issuePageUrl = issue.page_url || pageUrl
    const selector = issue.dom_path || issue.source_hint || issue.element
    const wcagList = issue.wcag_criteria ?? []

    return {
      id: `${scan.id}-${index + 1}`,
      severity: issue.severity,
      category: deriveIssueCategory(issue),
      title: issue.message,
      selector,
      pages: [issuePageUrl],
      affectedPageCount: pagesByRule.get(issue.rule_id)?.size ?? 0,
      wcag: getIssueWcagReference(wcagList),
      level: getIssueWcagLevel(wcagList),
      impact: issue.message,
      fix: issue.recommendation,
      element: issue.element,
      source: issue.source,
      line: issue.line,
      column: issue.column,
      sourceHint: issue.source_hint,
      domPath: issue.dom_path,
      textPreview: issue.text_preview,
      screenshotDataUrl: issue.screenshot_data_url,
      pageUrl: issuePageUrl,
      finderHint: buildFinderHint(issue, issuePageUrl),
    }
  })
}

export function deriveIssueCategory(issue: SavedScanIssue): string {
  if (issue.rule_id.includes("image") || issue.rule_id.includes("alt")) {
    return "Images"
  }
  if (
    issue.rule_id.includes("label") ||
    issue.rule_id.includes("button") ||
    issue.rule_id.includes("input") ||
    issue.element.includes("input") ||
    issue.element.includes("button") ||
    issue.element.includes("select")
  ) {
    return "Forms"
  }
  if (issue.rule_id.includes("link") || issue.element.includes("<a")) {
    return "Links"
  }
  if (issue.rule_id.includes("contrast")) {
    return "Contrast"
  }
  if (issue.rule_id.includes("landmark") || issue.rule_id.includes("region")) {
    return "Landmarks"
  }
  return "Structure"
}

// A WCAG rule has three numbers (1.1.1). A version such as "WCAG 2.0 A" has
// only two, and the scanner saves it before the rule, so it must not match.
export const WCAG_CRITERION_PATTERN = /\b([1-4])\.\d+\.\d+\b/

export function getIssueWcagReference(criteria: string[]): string {
  const rule = criteria.find((criterion) => WCAG_CRITERION_PATTERN.test(criterion))

  return rule ?? "Not specified"
}

export function getIssueWcagLevel(criteria: string[]): string {
  if (criteria.some((criterion) => criterion.includes("AAA"))) {
    return "AAA"
  }
  if (criteria.some((criterion) => criterion.includes("AA"))) {
    return "AA"
  }
  if (criteria.some((criterion) => criterion.includes(" A"))) {
    return "A"
  }
  return "Not specified"
}

export function buildFinderHint(issue: SavedScanIssue, pageUrl: string): string {
  const location =
    issue.line != null
      ? `line ${issue.line}${issue.column != null ? `, column ${issue.column}` : ""}`
      : null

  if (issue.rule_id === "link-name") {
    const searchText = issue.text_preview || issue.source_hint || issue.element
    return `Open ${pageUrl}, then search for the link text or href: ${searchText}. ${location ? `Source location: ${location}.` : ""}`
  }

  if (issue.rule_id === "image-alt") {
    const searchText = issue.text_preview || issue.source_hint || issue.element
    return `Open ${pageUrl}, then search for the image filename, src, or nearby image element: ${searchText}. ${location ? `Source location: ${location}.` : ""}`
  }

  if (issue.dom_path) {
    return `Open ${pageUrl}, inspect the page, and use this DOM path: ${issue.dom_path}. ${location ? `Source location: ${location}.` : ""}`
  }

  if (location) {
    return `Open ${pageUrl}, then check the fetched HTML around ${location}.`
  }

  return `Open ${pageUrl}, then search for ${issue.text_preview || issue.source_hint || issue.element}.`
}
