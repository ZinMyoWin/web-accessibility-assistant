"use client"

import { useRef, useState } from "react"
import { useScanProgress } from "@/hooks/useScanProgress"
import {
  ScanCancelledError,
  isPendingScan,
  pollScanUntilComplete,
  mapSavedScanToScanResponse,
} from "@/lib/scan-polling"
import { API, EMPTY_SUMMARY } from "@/components/home/constants"
import type { ScanResponse } from "@/components/home/types"
import { authHeaders } from "@/lib/api"
import { useAuth } from "@/lib/contexts/AuthContext"
import type { AppPreferences } from "@/lib/contexts/PreferencesContext"
import {
  SCAN_CANCELLED_PROGRESS_TEXT,
  buildScanCancelledNotification,
  evaluateScanNotifications,
  type ScanNotification,
  type ScanNotificationPreferences,
} from "@/lib/scan-notifications"
import {
  cancelSavedScan,
  prioritizeScanQueuePage,
  removeScanQueuePage,
  type SavedScanDetail,
} from "@/lib/saved-scans"

export { ScanCancelledError } from "@/lib/scan-polling"

type ScanErrorBody = {
  detail?: string
}

export type DashboardScanPreferences = Pick<
  AppPreferences,
  | "default_page_limit"
  | "crawl_depth"
  | "request_delay_ms"
  | "page_timeout_ms"
  | "ignored_url_patterns"
  | "stay_within_domain"
  | "respect_robots_txt"
  | "skip_previously_scanned_pages"
> &
  ScanNotificationPreferences

const SYNC_CRAWL_PAGE_LIMIT = 5

export function useDashboardScan() {
  const { token } = useAuth()
  const [url, setUrl] = useState("")
  const [result, setResult] = useState<ScanResponse | null>(null)
  const [error, setError] = useState("")
  const [isScanning, setIsScanning] = useState(false)
  const [isCancelling, setIsCancelling] = useState(false)
  const {
    progress,
    setProgress,
    progressText,
    setProgressText,
    progressState,
    setProgressState,
    beginProgress,
    stopProgress,
  } = useScanProgress()
  const [activeScan, setActiveScan] = useState<SavedScanDetail | null>(null)
  const [queueActionUrl, setQueueActionUrl] = useState<string | null>(null)
  const [notifications, setNotifications] = useState<ScanNotification[]>([])

  const latestScanRef = useRef<SavedScanDetail | null>(null)
  const cancelRequestedRef = useRef(false)

  function getLatestScan(): SavedScanDetail | null {
    return latestScanRef.current
  }

  function publishTerminalNotifications(
    scan: SavedScanDetail | null,
    fallback: {
      status: ScanResponse["status"]
      summary: ScanResponse["summary"]
      pagesScanned: number
      errorMessage?: string | null
    },
    preferences: ScanNotificationPreferences
  ) {
    setNotifications(
      evaluateScanNotifications({
        status: scan?.status ?? fallback.status,
        summary: scan?.summary ?? fallback.summary,
        score: scan?.score ?? null,
        errorMessage: fallback.errorMessage ?? scan?.error_message ?? null,
        pagesScanned: scan?.pages_scanned ?? fallback.pagesScanned,
        preferences,
      })
    )
  }

  async function handleScan(mode: "single" | "multi", preferences: DashboardScanPreferences) {
    if (isScanning || !url.trim()) {
      return
    }
    if (!token) {
      setError("Please log in before starting a scan.")
      return
    }

    setIsScanning(true)
    setError("")
    setResult(null)
    setActiveScan(null)
    setNotifications([])
    setIsCancelling(false)
    cancelRequestedRef.current = false
    latestScanRef.current = null
    beginProgress(mode)

    try {
      const response = await fetch(`${API}/scan/page`, {
        method: "POST",
        headers: authHeaders(token, { "Content-Type": "application/json" }),
        body: JSON.stringify({
          url,
          mode,
          page_limit: Math.min(preferences.default_page_limit, SYNC_CRAWL_PAGE_LIMIT),
          crawl_depth: preferences.crawl_depth,
          request_delay_ms: preferences.request_delay_ms,
          page_timeout_ms: preferences.page_timeout_ms,
          ignored_url_patterns: preferences.ignored_url_patterns,
          stay_within_domain: preferences.stay_within_domain,
          respect_robots_txt: preferences.respect_robots_txt,
          skip_previously_scanned_pages: preferences.skip_previously_scanned_pages,
        }),
      })

      if (!response.ok) {
        const body = (await response.json()) as ScanErrorBody
        throw new Error(body.detail || "Scan request failed.")
      }

      const data = (await response.json()) as ScanResponse
      const pendingScanId = isPendingScan(data) ? data.scan_id : null

      if (isPendingScan(data)) {
        if (!pendingScanId) {
          throw new Error("Scan was queued but no scan ID was returned.")
        }
        setProgressText(
          data.status === "queued"
            ? "Scan queued - waiting for scan worker..."
            : "Scan worker is running full page analysis..."
        )
      }

      const completedData = pendingScanId
        ? await pollScanUntilComplete(
            pendingScanId,
            (scan) => {
              if (!token || cancelRequestedRef.current) {
                return
              }
              latestScanRef.current = scan
              setActiveScan(scan)
              // Lightweight polls carry `issues: []`; only replace the displayed
              // results when the response actually includes issue rows.
              if (scan.issues.length > 0) {
                // Stream partial per-page results so issues appear while
                // later pages are still being scanned.
                setResult(mapSavedScanToScanResponse(scan))
              }
              const liveIssueSuffix =
                scan.summary.total_issues > 0
                  ? ` (${scan.summary.total_issues} issue${scan.summary.total_issues !== 1 ? "s" : ""} found so far)`
                  : ""
              setProgressText(
                scan.status === "queued"
                  ? "Scan queued - waiting for scan worker..."
                  : scan.current_page_url
                    ? `Scanning ${shortenUrl(scan.current_page_url)}...${liveIssueSuffix}`
                    : `Scan worker is running full page analysis...${liveIssueSuffix}`
              )
            },
            token,
            () => cancelRequestedRef.current
          )
        : data

      setResult(completedData)
      if (!pendingScanId) {
        setActiveScan(null)
      }
      setProgress(100)
      setProgressText(
        `${completedData.mode === "multi" ? "Multi-page crawl" : "Scan"} complete - ${completedData.summary.total_issues} issue${completedData.summary.total_issues !== 1 ? "s" : ""} found across ${completedData.pages_scanned} page${completedData.pages_scanned !== 1 ? "s" : ""}${completedData.pages_skipped > 0 ? `, skipped ${completedData.pages_skipped} already scanned` : ""}`
      )
      setProgressState("done")
      publishTerminalNotifications(
        getLatestScan(),
        {
          status: completedData.status ?? "complete",
          summary: completedData.summary,
          pagesScanned: completedData.pages_scanned,
        },
        preferences
      )
    } catch (scanError) {
      if (scanError instanceof ScanCancelledError) {
        if (scanError.scan) {
          latestScanRef.current = scanError.scan
          setActiveScan(scanError.scan)
        } else {
          const currentScan = getLatestScan()
          if (currentScan && currentScan.status !== "cancelled") {
            const cancelledCurrentScan: SavedScanDetail = {
              ...currentScan,
              status: "cancelled",
            }
            latestScanRef.current = cancelledCurrentScan
            setActiveScan(cancelledCurrentScan)
          }
        }
        setProgressText(SCAN_CANCELLED_PROGRESS_TEXT)
        setProgressState("cancelled")
        setError("")
        setNotifications([buildScanCancelledNotification()])
        return
      }

      const message =
        scanError instanceof Error
          ? scanError.message
          : "Unexpected error while scanning."
      setError(message)
      setProgress(0)
      setProgressText("Scan failed - check the URL and try again")
      setProgressState("error")
      const terminalScan = getLatestScan()
      publishTerminalNotifications(
        terminalScan,
        {
          status: "error",
          summary: terminalScan?.summary ?? EMPTY_SUMMARY,
          pagesScanned: terminalScan?.pages_scanned ?? 0,
          errorMessage: message,
        },
        preferences
      )
    } finally {
      stopProgress()
      setIsScanning(false)
      setIsCancelling(false)
    }
  }

  async function cancelScan() {
    if (!activeScan || isCancelling) {
      return
    }
    if (activeScan.status !== "queued" && activeScan.status !== "running") {
      return
    }
    if (!token) {
      setError("Please log in before cancelling a scan.")
      return
    }

    setIsCancelling(true)
    setError("")

    try {
      const updatedScan = await cancelSavedScan(activeScan.id, token)
      // A running scan is cancelled between pages, so the backend may still
      // report `running` with a pending cancel request. Treat it as cancelled
      // locally so the UI locks immediately and stops polling.
      const cancelledScan: SavedScanDetail =
        updatedScan.status === "cancelled"
          ? updatedScan
          : { ...updatedScan, status: "cancelled" }
      cancelRequestedRef.current = true
      stopProgress()
      latestScanRef.current = cancelledScan
      setActiveScan(cancelledScan)
      setProgressState("cancelled")
      setProgressText(SCAN_CANCELLED_PROGRESS_TEXT)
      setNotifications([buildScanCancelledNotification()])
    } catch (cancelError) {
      // The scan may have finished between the click and the request; let the
      // poll loop settle on its terminal state instead of forcing a cancel.
      cancelRequestedRef.current = false
      setError(
        cancelError instanceof Error ? cancelError.message : "Failed to cancel the scan."
      )
    } finally {
      setIsCancelling(false)
    }
  }

  function dismissNotification(kind: ScanNotification["kind"]) {
    setNotifications((current) =>
      current.filter((notification) => notification.kind !== kind)
    )
  }

  async function removeQueuedPage(pageUrl: string) {
    if (!activeScan || queueActionUrl) {
      return
    }
    if (!token) {
      setError("Please log in before changing the scan queue.")
      return
    }

    setQueueActionUrl(pageUrl)
    setError("")
    try {
      const updatedScan = await removeScanQueuePage(activeScan.id, pageUrl, token)
      setActiveScan(updatedScan)
    } catch (queueError) {
      setError(
        queueError instanceof Error
          ? queueError.message
          : "Failed to remove queued page."
      )
    } finally {
      setQueueActionUrl(null)
    }
  }

  async function prioritizeQueuedPage(pageUrl: string) {
    if (!activeScan || queueActionUrl) {
      return
    }
    if (!token) {
      setError("Please log in before changing the scan queue.")
      return
    }

    setQueueActionUrl(pageUrl)
    setError("")
    try {
      const updatedScan = await prioritizeScanQueuePage(activeScan.id, pageUrl, token)
      setActiveScan(updatedScan)
    } catch (queueError) {
      setError(
        queueError instanceof Error
          ? queueError.message
          : "Failed to prioritize queued page."
      )
    } finally {
      setQueueActionUrl(null)
    }
  }

  const canCancel =
    isScanning &&
    (activeScan?.status === "queued" || activeScan?.status === "running")

  return {
    url,
    setUrl,
    result,
    error,
    isScanning,
    isCancelling,
    canCancel,
    progress,
    progressText,
    progressState,
    activeScan,
    queueActionUrl,
    notifications,
    handleScan,
    cancelScan,
    dismissNotification,
    removeQueuedPage,
    prioritizeQueuedPage,
  }
}

function shortenUrl(pageUrl: string): string {
  try {
    const parsedUrl = new URL(pageUrl)
    return `${parsedUrl.hostname}${parsedUrl.pathname}`.slice(0, 80)
  } catch {
    return pageUrl.slice(0, 80)
  }
}
