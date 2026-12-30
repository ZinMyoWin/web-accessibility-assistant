import type { SavedScanIssue } from "@/lib/saved-scans"

/** The same key in two scans means: the same problem, element and page. */
function getIssueKey(issue: SavedScanIssue): string {
  const locator =
    issue.dom_path?.trim() ||
    issue.source_hint?.trim() ||
    issue.element.trim()
  const text = issue.text_preview?.trim() || ""
  return [issue.page_url ?? "", issue.rule_id, locator, text].join("::")
}

export function compareScanIssues(before: SavedScanIssue[], after: SavedScanIssue[]) {
  const oldIssues = new Map(before.map((issue) => [getIssueKey(issue), issue]))
  const newIssues = new Map(after.map((issue) => [getIssueKey(issue), issue]))

  return {
    resolved: [...oldIssues].filter(([key]) => !newIssues.has(key)).map(([, issue]) => issue),
    persistent: [...oldIssues].filter(([key]) => newIssues.has(key)).map(([, issue]) => issue),
    added: [...newIssues].filter(([key]) => !oldIssues.has(key)).map(([, issue]) => issue),
  }
}
