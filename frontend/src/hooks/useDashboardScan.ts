"use client"

import { useEffect, useRef, useState } from "react"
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
import { getApiErrorMessage } from "@/lib/api-error"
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
import { normalizeWebsiteUrl } from "@/lib/website-url"

export { ScanCancelledError } from "@/lib/scan-polling"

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
  const cancelConfirmedRef = useRef(false)
  const scanControllerRef = useRef<AbortController | null>(null)

  useEffect(() => () => scanControllerRef.current?.abort(), [])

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

    // Show the completed address, so the user sees what is scanned.
    const address = normalizeWebsiteUrl(url)
    setUrl(address)
    setIsScanning(true)
    setError("")
    setResult(null)
    setActiveScan(null)
    setNotifications([])
    setIsCancelling(false)
    cancelConfirmedRef.current = false
    latestScanRef.current = null
    const controller = new AbortController()
    scanControllerRef.current = controller
    beginProgress(mode)
    let pendingScanId: string | null | undefined

    try {
      const response = await fetch(`${API}/scan/page`, {
        method: "POST",
        signal: controller.signal,
        headers: authHeaders(token, { "Content-Type": "application/json" }),
        body: JSON.stringify({
          url: address,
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
        throw new Error(await getApiErrorMessage(response, "Scan request failed."))
      }

      const data = (await response.json()) as ScanResponse
      pendingScanId = isPendingScan(data) ? data.scan_id : null

      if (isPendingScan(data)) {
        if (!pendingScanId) {
          throw new Error("Scan was queued but no scan ID was returned.")
        }
        stopProgress()
        setProgress(0)
        setProgressState(data.status === "queued" ? "waiting" : "active")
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
              if (controller.signal.aborted || cancelConfirmedRef.current) {
                return
              }
              const isPending = scan.status === "queued" || scan.status === "running"
              if (isPending && latestScanRef.current?.cancel_requested_at && !scan.cancel_requested_at) {
                return
              }
              latestScanRef.current = scan
              setActiveScan(scan)
              // A lightweight response omits findings even when the summary has them.
              if (scan.issues.length > 0 || (scan.pages_scanned > 0 && scan.summary.total_issues === 0)) {
                setResult(mapSavedScanToScanResponse(scan))
              }
              if (scan.page_limit) {
                setProgress(Math.min(99, (scan.pages_scanned / scan.page_limit) * 100))
              }
              if (isPending) {
                setProgressState(scan.status === "queued" || scan.cancel_requested_at ? "waiting" : "active")
                setProgressText(scanProgressMessage(scan))
              }
            },
            token,
            () => controller.signal.aborted || cancelConfirmedRef.current
          )
        : data

      if (controller.signal.aborted) return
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
      if (controller.signal.aborted) return
      if (scanError instanceof ScanCancelledError) {
        if (scanError.scan) {
          latestScanRef.current = scanError.scan
          setActiveScan(scanError.scan)
          if (scanError.scan.pages_scanned > 0 || scanError.scan.issues.length > 0) {
            setResult(mapSavedScanToScanResponse(scanError.scan))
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
      const terminalScan = getLatestScan()
      setError(message)
      setProgressState("error")
      if (pendingScanId && terminalScan?.status !== "error") {
        setProgressText("Could not check scan status. See Scan History.")
        return
      }
      setProgressText("Scan failed")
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
    if (!activeScan || isCancelling || latestScanRef.current?.cancel_requested_at) {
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
    const controller = scanControllerRef.current

    try {
      const updatedScan = await cancelSavedScan(activeScan.id, token)
      if (controller?.signal.aborted || controller !== scanControllerRef.current) return
      const latestStatus = getLatestScan()?.status
      if (latestStatus === "complete" || latestStatus === "error" || latestStatus === "cancelled") return
      latestScanRef.current = updatedScan
      setActiveScan(updatedScan)
      if (updatedScan.pages_scanned > 0 || updatedScan.issues.length > 0) {
        setResult(mapSavedScanToScanResponse(updatedScan))
      }
      if (updatedScan.status === "cancelled") {
        cancelConfirmedRef.current = true
        setProgressState("cancelled")
        setProgressText(SCAN_CANCELLED_PROGRESS_TEXT)
        setNotifications([buildScanCancelledNotification()])
      } else {
        setProgressState("waiting")
        setProgressText(scanProgressMessage(updatedScan))
      }
    } catch (cancelError) {
      if (controller?.signal.aborted || controller !== scanControllerRef.current) return
      // The scan may have finished between the click and the request; let the
      // poll loop settle on its terminal state instead of forcing a cancel.
      setError(
        cancelError instanceof Error ? cancelError.message : "Failed to cancel the scan."
      )
    } finally {
      if (controller === scanControllerRef.current) setIsCancelling(false)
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
      if (latestScanRef.current?.id === updatedScan.id && !latestScanRef.current.cancel_requested_at) {
        setActiveScan(updatedScan)
      }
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
      if (latestScanRef.current?.id === updatedScan.id && !latestScanRef.current.cancel_requested_at) {
        setActiveScan(updatedScan)
      }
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
    !activeScan?.cancel_requested_at &&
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

function scanProgressMessage(scan: SavedScanDetail): string {
  if (scan.cancel_requested_at) return "Cancellation requested. Waiting for the scan to stop."
  if (scan.status === "queued") {
    return scan.worker_attempts > 0
      ? "Scan interrupted. Waiting to retry."
      : "Scan queued. Waiting for a worker."
  }
  const page = scan.current_page_url ? ` · Scanning ${shortenUrl(scan.current_page_url)}` : ""
  if (scan.worker_attempts > 1) {
    return `Retrying scan · Attempt ${scan.worker_attempts} of ${scan.max_worker_attempts}${page}`
  }
  return `Scan running${page}`
}

function shortenUrl(pageUrl: string): string {
  try {
    const parsedUrl = new URL(pageUrl)
    return `${parsedUrl.hostname}${parsedUrl.pathname}`.slice(0, 80)
  } catch {
    return pageUrl.slice(0, 80)
  }
}
