import type { SavedScanDetail, SavedScanIssue } from "@/lib/saved-scans"

type ComparableScan = Pick<SavedScanDetail, "scanned_page_urls" | "issues">
export type UncheckedPage = { url: string; issueCount: number }

/** The same key in two scans means: the same problem, element and page. */
function getIssueKey(issue: SavedScanIssue): string {
  const locator =
    issue.dom_path?.trim() ||
    issue.source_hint?.trim() ||
    issue.element.trim()
  const text = issue.text_preview?.trim() || ""
  return [issue.page_url ?? "", issue.rule_id, locator, text].join("::")
}

function getPages(scan: ComparableScan): Set<string> {
  const issuePages = scan.issues.flatMap((issue) => (issue.page_url ? [issue.page_url] : []))
  return new Set([...scan.scanned_page_urls, ...issuePages])
}

function listUncheckedPages(scan: ComparableScan, otherPages: Set<string>): UncheckedPage[] {
  return [...getPages(scan)]
    .filter((url) => !otherPages.has(url))
    .map((url) => ({ url, issueCount: scan.issues.filter((issue) => issue.page_url === url).length }))
}

function countIssues(issues: SavedScanIssue[]) {
  return { total: issues.length, high: issues.filter((issue) => issue.severity === "high").length }
}

/**
 * Compares only the pages that both scans checked. A repeated crawl can skip
 * pages, and a problem on a skipped page is not fixed just because it is absent.
 */
export function compareScans(before: ComparableScan, after: ComparableScan) {
  const beforePages = getPages(before)
  const afterPages = getPages(after)
  const sharedPages = new Set([...beforePages].filter((url) => afterPages.has(url)))

  // Very old scans saved no page address, so those issues are always compared.
  const isComparable = (issue: SavedScanIssue) => !issue.page_url || sharedPages.has(issue.page_url)
  const beforeIssues = before.issues.filter(isComparable)
  const afterIssues = after.issues.filter(isComparable)

  const oldIssues = new Map(beforeIssues.map((issue) => [getIssueKey(issue), issue]))
  const newIssues = new Map(afterIssues.map((issue) => [getIssueKey(issue), issue]))

  return {
    sharedPageCount: sharedPages.size,
    onlyInOlder: listUncheckedPages(before, afterPages),
    onlyInNewer: listUncheckedPages(after, beforePages),
    before: countIssues(beforeIssues),
    after: countIssues(afterIssues),
    resolved: [...oldIssues].filter(([key]) => !newIssues.has(key)).map(([, issue]) => issue),
    persistent: [...oldIssues].filter(([key]) => newIssues.has(key)).map(([, issue]) => issue),
    added: [...newIssues].filter(([key]) => !oldIssues.has(key)).map(([, issue]) => issue),
  }
}
