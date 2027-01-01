import { apiFetch } from "@/lib/api"
import { ApiError, getApiErrorMessage } from "@/lib/api-error"
import type {
  SavedScanListResponse,
  SavedScanDetail,
  SavedScanQuery,
  RepairSuggestion,
  RepairSuggestionGroupsResponse,
  RepairSuggestionBundleFormat,
  RepairSuggestionBundle,
  FetchSavedScanOptions,
} from "./types"

export async function fetchSavedScans(
  token: string,
  query: SavedScanQuery = {}
): Promise<SavedScanListResponse> {
  const params = new URLSearchParams()

  if (query.limit != null) {
    params.set("limit", String(query.limit))
  }
  if (query.offset != null) {
    params.set("offset", String(query.offset))
  }
  if (query.status) {
    params.set("status", query.status)
  }
  if (query.mode) {
    params.set("mode", query.mode)
  }
  if (query.q) {
    params.set("q", query.q)
  }
  if (query.sort) {
    params.set("sort", query.sort)
  }

  const response = await apiFetch(`/scans?${params}`, token, { cache: "no-store" })

  if (!response.ok) {
    throw new Error(await getApiErrorMessage(response))
  }

  return (await response.json()) as SavedScanListResponse
}

const SCAN_ERROR_MESSAGES: Record<number, string> = {
  401: "Sign in to view this scan.",
  403: "Your account does not have access to this scan.",
  404: "This scan could not be found or is unavailable to your account.",
}

export async function fetchSavedScan(
  scanId: string,
  token: string,
  options: FetchSavedScanOptions = {}
): Promise<SavedScanDetail> {
  const query = options.includeIssues === false ? "?include_issues=false" : ""
  const response = await apiFetch(`/scans/${scanId}${query}`, token, { cache: "no-store" })

  if (!response.ok) {
    const message =
      SCAN_ERROR_MESSAGES[response.status] ?? (await getApiErrorMessage(response))
    throw new ApiError(message, response.status)
  }

  return (await response.json()) as SavedScanDetail
}

export async function fetchRepairSuggestionGroups(
  scanId: string,
  token: string
): Promise<RepairSuggestionGroupsResponse> {
  const response = await apiFetch(`/scans/${scanId}/repair-suggestion-groups`, token, {
    cache: "no-store",
  })

  if (!response.ok) {
    throw new Error(await getApiErrorMessage(response))
  }

  return (await response.json()) as RepairSuggestionGroupsResponse
}

export async function generateRepairSuggestionGroup(
  scanId: string,
  groupKey: string,
  token: string,
  options: { force?: boolean } = {}
): Promise<RepairSuggestion> {
  const response = await apiFetch(
    `/scans/${scanId}/repair-suggestion-groups/${groupKey}/generate`,
    token,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ force: options.force ?? false }),
    }
  )

  if (!response.ok) {
    throw new Error(await getApiErrorMessage(response))
  }

  return (await response.json()) as RepairSuggestion
}

export async function fetchRepairSuggestionBundle(
  scanId: string,
  token: string,
  format: RepairSuggestionBundleFormat = "markdown"
): Promise<RepairSuggestionBundle> {
  const response = await apiFetch(
    `/scans/${scanId}/repair-suggestion-bundle?format=${format}`,
    token,
    { cache: "no-store" }
  )

  if (!response.ok) {
    throw new Error(await getApiErrorMessage(response))
  }

  return (await response.json()) as RepairSuggestionBundle
}

export async function removeScanQueuePage(
  scanId: string,
  pageUrl: string,
  token: string
): Promise<SavedScanDetail> {
  return updateScanQueue(scanId, "remove", pageUrl, token)
}

export async function prioritizeScanQueuePage(
  scanId: string,
  pageUrl: string,
  token: string
): Promise<SavedScanDetail> {
  return updateScanQueue(scanId, "prioritize", pageUrl, token)
}

export async function cancelSavedScan(
  scanId: string,
  token: string
): Promise<SavedScanDetail> {
  const response = await apiFetch(`/scans/${scanId}/cancel`, token, { method: "POST" })

  if (!response.ok) {
    if (response.status === 409) {
      throw new ScanAlreadyFinishedError()
    }
    throw new Error(await getApiErrorMessage(response))
  }

  return (await response.json()) as SavedScanDetail
}

/** Raised when cancelling a scan that already reached a terminal state. */
export class ScanAlreadyFinishedError extends Error {
  constructor() {
    super("This scan has already finished. Refresh scan history to see the final result.")
    this.name = "ScanAlreadyFinishedError"
  }
}

async function updateScanQueue(
  scanId: string,
  action: "remove" | "prioritize",
  pageUrl: string,
  token: string
): Promise<SavedScanDetail> {
  const response = await apiFetch(`/scans/${scanId}/queue/${action}`, token, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ url: pageUrl }),
  })

  if (!response.ok) {
    throw new Error(await getApiErrorMessage(response))
  }

  return (await response.json()) as SavedScanDetail
}
