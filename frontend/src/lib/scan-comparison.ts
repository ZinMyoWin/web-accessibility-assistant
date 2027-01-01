import type { SavedScanDetail, SavedScanIssue } from "@/lib/saved-scans"
import { getPageKey } from "@/lib/website-url"

type ComparableScan = Pick<SavedScanDetail, "scanned_page_urls" | "issues">
export type UncheckedPage = { url: string; issueCount: number }

/** The same key in two scans means: the same problem, element and page. */
function getIssueKey(issue: SavedScanIssue): string {
  const locator =
    issue.dom_path?.trim() ||
    issue.source_hint?.trim() ||
    issue.element.trim()
  const text = issue.text_preview?.trim() || ""
  const page = issue.page_url ? getPageKey(issue.page_url) : ""
  return [page, issue.rule_id, locator, text].join("::")
}

/** Page key -> the address to show, which is the first spelling in the scan. */
function getPages(scan: ComparableScan): Map<string, string> {
  const issuePages = scan.issues.flatMap((issue) => (issue.page_url ? [issue.page_url] : []))
  const pages = new Map<string, string>()
  for (const url of [...scan.scanned_page_urls, ...issuePages]) {
    const key = getPageKey(url)
    if (!pages.has(key)) pages.set(key, url)
  }
  return pages
}

function listUncheckedPages(scan: ComparableScan, otherPages: Map<string, string>): UncheckedPage[] {
  return [...getPages(scan)]
    .filter(([key]) => !otherPages.has(key))
    .map(([key, url]) => ({
      url,
      issueCount: scan.issues.filter((issue) => issue.page_url && getPageKey(issue.page_url) === key).length,
    }))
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
  const sharedPages = new Set([...beforePages.keys()].filter((key) => afterPages.has(key)))

  // Very old scans saved no page address, so those issues are always compared.
  const isComparable = (issue: SavedScanIssue) =>
    !issue.page_url || sharedPages.has(getPageKey(issue.page_url))
  const beforeIssues = before.issues.filter(isComparable)
  const afterIssues = after.issues.filter(isComparable)

  const oldIssues = new Map(beforeIssues.map((issue) => [getIssueKey(issue), issue]))
  const newIssues = new Map(afterIssues.map((issue) => [getIssueKey(issue), issue]))

  return {
    sharedPageCount: sharedPages.size,
    onlyInOlder: listUncheckedPages(before, afterPages),
    onlyInNewer: listUncheckedPages(after, beforePages),
    // Count each problem once, like the columns: old scans saved some pages twice.
    before: countIssues([...oldIssues.values()]),
    after: countIssues([...newIssues.values()]),
    resolved: [...oldIssues].filter(([key]) => !newIssues.has(key)).map(([, issue]) => issue),
    persistent: [...oldIssues].filter(([key]) => newIssues.has(key)).map(([, issue]) => issue),
    added: [...newIssues].filter(([key]) => !oldIssues.has(key)).map(([, issue]) => issue),
  }
}
