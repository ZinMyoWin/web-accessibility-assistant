export type SavedScanStatus =
  | "queued"
  | "running"
  | "complete"
  | "error"
  | "cancelled"

export type SavedScanMode = "single" | "multi"

export type IssueSeverity = "high" | "medium" | "low"

export type SavedScanSummary = {
  total_issues: number
  high: number
  medium: number
  low: number
}

export type UnscannedPage = {
  url: string
  reason: string
}

export type SavedScanListItem = {
  id: string
  url: string
  wcag_standard?: string | null
  requested_url: string
  final_url: string | null
  status: SavedScanStatus
  mode: SavedScanMode
  page_limit: number | null
  pages_scanned: number
  pages_skipped: number
  scanned_page_urls: string[]
  skipped_page_urls: string[]
  /** Missing when the website is newer than the API. */
  unscanned_pages?: UnscannedPage[]
  queued_page_urls: string[]
  excluded_page_urls: string[]
  current_page_url: string | null
  worker_attempts: number
  max_worker_attempts: number
  last_error: string | null
  started_at: string
  completed_at: string | null
  cancel_requested_at?: string | null
  duration_seconds: number | null
  summary: SavedScanSummary
  score: number | null
  error_message: string | null
}

export type SavedScanListResponse = {
  total: number
  limit: number
  offset: number
  items: SavedScanListItem[]
}

export type SavedScanIssue = {
  rule_id: string
  severity: IssueSeverity
  element: string
  message: string
  recommendation: string
  line: number | null
  column: number | null
  source_hint: string | null
  dom_path: string | null
  text_preview: string | null
  screenshot_data_url: string | null
  wcag_criteria: string[] | null
  source: string | null
  page_url: string | null
}

export type SavedScanDetail = SavedScanListItem & {
  latest_issue_id?: string | null
  issues: SavedScanIssue[]
}

export type SavedScanSort = "newest" | "oldest" | "most" | "fewest"

export type SavedScanQuery = {
  limit?: number
  offset?: number
  status?: SavedScanStatus
  mode?: SavedScanMode
  q?: string
  sort?: SavedScanSort
}

export type IssueListItem = {
  id: string
  severity: IssueSeverity
  category: string
  title: string
  selector: string
  affectedPageCount: number
  pages: string[]
  wcag: string
  level: string
  impact: string
  fix: string
  element: string
  source: string | null
  line: number | null
  column: number | null
  sourceHint: string | null
  domPath: string | null
  textPreview: string | null
  screenshotDataUrl: string | null
  pageUrl: string
  finderHint: string
}

export type ReportSeverityKey = "critical" | "serious" | "moderate" | "minor"

export type ReportMeta = {
  url: string
  scanDate: string
  scanMode: string
  totalIssues: number
  wcagLevel: string
  status: string
  score: number | null
  pagesScanned: number
  pagesSkipped: number
  scanDuration: string
  breadcrumb: { label: string; href: string }[]
}

export type ReportSeverityBreakdownItem = {
  key: ReportSeverityKey
  label: string
  count: number
  fraction: number
}

export type ReportWcagPrincipleItem = {
  name: string
  issues: number
  desc: string
}

export type ReportPageIssue = {
  element: string
  issue: string
  severity: ReportSeverityKey
  wcag: string
  selector: string
  line: number | null
  column: number | null
  sourceHint: string | null
  domPath: string | null
  textPreview: string | null
  finderHint: string
}

export type ReportPageRow = {
  url: string
  status: "pass" | "issues" | "skipped" | "unscanned" | "unknown"
  /** Only for "unscanned": why there is no result. */
  reason?: string
  issues: number
  critical: number
  serious: number
  moderate: number
  minor: number
  elements: ReportPageIssue[]
}

export type ReportCategoryGroup = {
  name: string
  critical: number
  serious: number
  moderate: number
  minor: number
  total: number
}

export type ReportAiSuggestion = {
  title: string
  severity: ReportSeverityKey
  wcag: string
  pages: number
  confidence: "High" | "Medium" | "Low"
  explanation: string
  file: string
  line: number
  removed: string
  added: string
}

export type RepairSuggestion = {
  id: string
  group_key: string
  provider: string
  model: string
  explanation: string
  impact: string
  recommended_fix: string
  before_code: string | null
  after_code: string | null
  confidence: "high" | "medium" | "low" | string
  limitations: string | null
  created_at: string
  updated_at: string
}

export type RepairSuggestionExample = {
  element: string
  page_url: string | null
  source_hint: string | null
  dom_path: string | null
  text_preview: string | null
}

export type RepairSuggestionGroup = {
  group_key: string
  rule_id: string
  title: string
  severity: IssueSeverity
  recommendation: string
  wcag_criteria: string[]
  affected_count: number
  affected_pages: string[]
  examples: RepairSuggestionExample[]
  suggestion: RepairSuggestion | null
}

export type RepairSuggestionGroupsResponse = {
  scan_id: string
  groups: RepairSuggestionGroup[]
}

export type RepairSuggestionBundleFormat = "markdown"

export type RepairSuggestionBundle = {
  scan_id: string
  generated_at: string
  filename: string
  content_type: string
  group_count: number
  generated_count: number
  missing_count: number
  content: string
}

export type ReportViewData = {
  meta: ReportMeta
  severityBreakdown: ReportSeverityBreakdownItem[]
  wcagPrinciples: ReportWcagPrincipleItem[]
  pagesData: ReportPageRow[]
  categoriesData: ReportCategoryGroup[]
  aiSuggestions: ReportAiSuggestion[]
}

export type FetchSavedScanOptions = {
  /**
   * Set false for lightweight status polling: the backend returns the same
   * scan shape with an empty `issues` list and accurate summary/queue metadata.
   */
  includeIssues?: boolean
}
