import type { ScanIssue, ScanResponse } from "@/components/home/types"
import { fetchSavedScan, type SavedScanDetail } from "@/lib/saved-scans"

const POLL_INTERVAL_MS = 2000
const MAX_POLL_ATTEMPTS = 180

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
  // Issue total from the last full detail fetch. Lightweight polls only
  // refetch the full payload when this changes, so unchanged polls stay cheap.
  let loadedIssueTotal = 0

  for (let attempt = 0; attempt < MAX_POLL_ATTEMPTS; attempt += 1) {
    if (shouldStop()) {
      throw new ScanCancelledError()
    }

    await wait(POLL_INTERVAL_MS)

    if (shouldStop()) {
      throw new ScanCancelledError()
    }

    const lightweightScan = await fetchSavedScan(scanId, token, {
      includeIssues: false,
    })

    if (lightweightScan.status === "cancelled") {
      // Terminal: grab the full detail once so the cancelled scan (and any
      // partial issues it accumulated) lands in the dashboard state.
      const cancelledScan = await fetchSavedScan(scanId, token)
      throw new ScanCancelledError(cancelledScan)
    }

    // Full detail is only needed when the issue count changed since the last
    // full fetch, or when the scan reached a terminal state. The loop is
    // sequential, so at most one full fetch is ever in flight.
    const needsFullDetail =
      lightweightScan.status === "complete" ||
      lightweightScan.status === "error" ||
      lightweightScan.summary.total_issues !== loadedIssueTotal

    const scan = needsFullDetail
      ? await fetchSavedScan(scanId, token)
      : lightweightScan

    if (needsFullDetail) {
      loadedIssueTotal = scan.summary.total_issues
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

  throw new Error("Scan is still running. Open Scan History to check progress.")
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
