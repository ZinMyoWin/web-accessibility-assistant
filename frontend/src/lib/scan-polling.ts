import type { ScanIssue, ScanResponse } from "@/components/home/types"
import { ApiError } from "@/lib/api-error"
import { getPollInterval } from "@/lib/poll-interval"
import {
  fetchSavedScan,
  type FetchSavedScanOptions,
  type SavedScanDetail,
} from "@/lib/saved-scans"

// The pauses grow, so a short problem is over quickly and a server that is
// starting again gets about half a minute.
const RETRY_PAUSES_MS = [1000, 2000, 4000, 8000, 15000]

/** Thrown internally when the user cancels a running scan. */
export class ScanCancelledError extends Error {
  readonly scan: SavedScanDetail | null

  constructor(scan: SavedScanDetail | null = null) {
    super("Scan cancelled.")
    this.name = "ScanCancelledError"
    this.scan = scan
  }
}

export function isPendingScan(scan: ScanResponse): boolean {
  return scan.status === "queued" || scan.status === "running"
}

export async function pollScanUntilComplete(
  scanId: string,
  onScanUpdate: ((scan: SavedScanDetail) => void) | undefined,
  token: string,
  shouldStop: () => boolean
): Promise<ScanResponse> {
  // Retries can replace findings without changing the issue total.
  let loadedIssueTotal = 0
  let latestIssueId: string | null | undefined
  const fetchScan = (options?: FetchSavedScanOptions) =>
    fetchScanWithRetries(scanId, token, options, shouldStop)

  for (let polls = 0; !shouldStop(); polls += 1) {
    await wait(getPollInterval(polls))

    if (shouldStop()) {
      throw new ScanCancelledError()
    }

    const lightweightScan = await fetchScan({
      includeIssues: false,
    })
    if (shouldStop()) {
      throw new ScanCancelledError()
    }

    if (lightweightScan.status === "cancelled") {
      // Terminal: grab the full detail once so the cancelled scan (and any
      // partial issues it accumulated) lands in the dashboard state.
      const cancelledScan = await fetchScan()
      throw new ScanCancelledError(cancelledScan)
    }

    // Keep unchanged polls lightweight and fetch full results at the end.
    const needsFullDetail =
      lightweightScan.status === "complete" ||
      lightweightScan.status === "error" ||
      lightweightScan.summary.total_issues !== loadedIssueTotal ||
      Boolean(lightweightScan.latest_issue_id && lightweightScan.latest_issue_id !== latestIssueId)

    const scan = needsFullDetail
      ? await fetchScan()
      : lightweightScan
    if (shouldStop()) {
      throw new ScanCancelledError()
    }

    if (needsFullDetail) {
      loadedIssueTotal = scan.summary.total_issues
      latestIssueId = scan.latest_issue_id
    }

    if (scan.status === "cancelled") {
      throw new ScanCancelledError(scan)
    }

    if (scan.status === "complete") {
      onScanUpdate?.(scan)
      return mapSavedScanToScanResponse(scan)
    }

    if (scan.status === "error") {
      onScanUpdate?.(scan)
      throw new Error(scan.error_message || "Scan failed.")
    }

    onScanUpdate?.(scan)
  }

  throw new ScanCancelledError()
}

/** The scan runs on the server, so one failed question does not mean that it stopped. */
async function fetchScanWithRetries(
  scanId: string,
  token: string,
  options: FetchSavedScanOptions | undefined,
  shouldStop: () => boolean
): Promise<SavedScanDetail> {
  for (const pause of RETRY_PAUSES_MS) {
    try {
      return await fetchSavedScan(scanId, token, options)
    } catch (error) {
      if (isFinalAnswer(error)) throw error
    }
    await wait(pause)
    if (shouldStop()) {
      throw new ScanCancelledError()
    }
  }
  return fetchSavedScan(scanId, token, options)
}

/** "Not logged in" or "not found" stays the same, however often we ask. */
function isFinalAnswer(error: unknown): boolean {
  return error instanceof ApiError && error.status < 500
}

export function mapSavedScanToScanResponse(scan: SavedScanDetail): ScanResponse {
  return {
    scan_id: scan.id,
    status: scan.status,
    url: scan.final_url || scan.requested_url,
    scanned_at: scan.completed_at || scan.started_at,
    mode: scan.mode,
    pages_scanned: scan.pages_scanned,
    pages_skipped: scan.pages_skipped,
    scanned_page_urls: scan.scanned_page_urls,
    skipped_page_urls: scan.skipped_page_urls,
    unscanned_pages: scan.unscanned_pages,
    queued_page_urls: scan.queued_page_urls,
    excluded_page_urls: scan.excluded_page_urls,
    current_page_url: scan.current_page_url,
    worker_attempts: scan.worker_attempts,
    max_worker_attempts: scan.max_worker_attempts,
    last_error: scan.last_error,
    summary: scan.summary,
    issues: scan.issues.map(
      (issue): ScanIssue => ({
        ...issue,
        screenshot_data_url: issue.screenshot_data_url,
      })
    ),
  }
}

export function wait(ms: number): Promise<void> {
  return new Promise((resolve) => {
    setTimeout(resolve, ms)
  })
}
