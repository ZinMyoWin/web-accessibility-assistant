import { API_BASE_URL, authHeaders } from "@/lib/api"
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

type ApiErrorBody = {
  detail?: string
}

export async function fetchSavedScans(
  token: string,
  query: SavedScanQuery = {}
): Promise<SavedScanListResponse> {
  const url = new URL("/scans", API_BASE_URL)

  if (query.limit != null) {
    url.searchParams.set("limit", String(query.limit))
  }
  if (query.offset != null) {
    url.searchParams.set("offset", String(query.offset))
  }
  if (query.status) {
    url.searchParams.set("status", query.status)
  }
  if (query.mode) {
    url.searchParams.set("mode", query.mode)
  }
  if (query.q) {
    url.searchParams.set("q", query.q)
  }

  const response = await fetch(url.toString(), {
    headers: authHeaders(token),
    cache: "no-store",
  })

  if (!response.ok) {
    throw new Error(await getApiErrorMessage(response))
  }

  return (await response.json()) as SavedScanListResponse
}

export async function fetchSavedScan(
  scanId: string,
  token: string,
  options: FetchSavedScanOptions = {}
): Promise<SavedScanDetail> {
  const url = new URL(`/scans/${scanId}`, API_BASE_URL)
  if (options.includeIssues === false) {
    url.searchParams.set("include_issues", "false")
  }

  const response = await fetch(url.toString(), {
    headers: authHeaders(token),
    cache: "no-store",
  })

  if (!response.ok) {
    if (response.status === 404) throw new Error("This scan could not be found or is unavailable to your account.")
    if (response.status === 403) throw new Error("Your account does not have access to this scan.")
    if (response.status === 401) throw new Error("Sign in to view this scan.")
    throw new Error(await getApiErrorMessage(response))
  }

  return (await response.json()) as SavedScanDetail
}

export async function fetchRepairSuggestionGroups(
  scanId: string,
  token: string
): Promise<RepairSuggestionGroupsResponse> {
  const response = await fetch(
    `${API_BASE_URL}/scans/${scanId}/repair-suggestion-groups`,
    {
      headers: authHeaders(token),
      cache: "no-store",
    }
  )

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
  const response = await fetch(
    `${API_BASE_URL}/scans/${scanId}/repair-suggestion-groups/${groupKey}/generate`,
    {
      method: "POST",
      headers: authHeaders(token, { "Content-Type": "application/json" }),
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
  const url = new URL(
    `/scans/${scanId}/repair-suggestion-bundle`,
    API_BASE_URL
  )
  url.searchParams.set("format", format)

  const response = await fetch(url.toString(), {
    headers: authHeaders(token),
    cache: "no-store",
  })

  if (!response.ok) {
    throw new Error(await getApiErrorMessage(response))
  }

  return (await response.json()) as RepairSuggestionBundle
}

async function getApiErrorMessage(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as ApiErrorBody
    return body.detail || "Request failed."
  } catch {
    return "Request failed."
  }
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
  const response = await fetch(`${API_BASE_URL}/scans/${scanId}/cancel`, {
    method: "POST",
    headers: authHeaders(token),
  })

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
  const response = await fetch(`${API_BASE_URL}/scans/${scanId}/queue/${action}`, {
    method: "POST",
    headers: authHeaders(token, { "Content-Type": "application/json" }),
    body: JSON.stringify({ url: pageUrl }),
  })

  if (!response.ok) {
    throw new Error(await getApiErrorMessage(response))
  }

  return (await response.json()) as SavedScanDetail
}
