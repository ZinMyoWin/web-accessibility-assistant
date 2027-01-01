import { act, renderHook } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { useDashboardScan } from "@/hooks/useDashboardScan"
import {
  cancelSavedScan,
  fetchSavedScan,
  fetchSavedScans,
  type SavedScanDetail,
  type SavedScanIssue,
} from "@/lib/saved-scans"
import { SCAN_CANCELLED_PROGRESS_TEXT } from "@/lib/scan-notifications"
import { makeSavedScanDetail } from "@/test/saved-scan-fixtures"

// These tests count single polls, so every poll takes the same time here.
vi.mock("@/lib/poll-interval", () => ({ getPollInterval: () => 2000 }))

vi.mock("@/lib/contexts/AuthContext", () => ({
  useAuth: () => ({ token: "test-token" }),
}))

vi.mock("@/lib/saved-scans", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/saved-scans")>()
  return {
    ...actual,
    fetchSavedScan: vi.fn(),
    fetchSavedScans: vi.fn(),
    removeScanQueuePage: vi.fn(),
    prioritizeScanQueuePage: vi.fn(),
    cancelSavedScan: vi.fn(),
  }
})

const preferences = {
  default_page_limit: 5,
  crawl_depth: 3,
  request_delay_ms: 250,
  page_timeout_ms: 15000,
  ignored_url_patterns: [],
  stay_within_domain: true,
  respect_robots_txt: true,
  skip_previously_scanned_pages: true,
  notify_on_scan_complete: true,
  notify_on_scan_failed: true,
  notify_on_high_severity: false,
  notify_severities: ["high"],
  notify_score_threshold_enabled: false,
  notify_score_threshold: 70,
}

const queuedScanResponse = {
  scan_id: "scan-1",
  status: "queued",
  url: "https://example.com",
  scanned_at: "2026-07-12T00:00:00.000Z",
  mode: "multi",
  pages_scanned: 0,
  pages_skipped: 0,
  scanned_page_urls: [],
  skipped_page_urls: [],
  queued_page_urls: [],
  excluded_page_urls: [],
  current_page_url: null,
  worker_attempts: 0,
  max_worker_attempts: 3,
  last_error: null,
  summary: { total_issues: 0, high: 0, medium: 0, low: 0 },
  issues: [],
}

const extraIssue: SavedScanIssue = {
  rule_id: "color-contrast",
  severity: "low",
  element: '<p class="muted">Subtext</p>',
  message: "Element must meet colour contrast minimums.",
  recommendation: "Increase the contrast ratio.",
  line: 40,
  column: 2,
  source_hint: '<p class="muted">',
  dom_path: "html > body > p:nth-of-type(2)",
  text_preview: "Subtext",
  screenshot_data_url: null,
  wcag_criteria: ["WCAG 1.4.3 AA"],
  source: "axe-core",
  page_url: "https://example.com",
}

/** The scans that the API knows when the dashboard opens. */
function unfinishedScans(...scans: SavedScanDetail[]) {
  vi.mocked(fetchSavedScans).mockImplementation(async (_token, query) => {
    const items = scans.filter((scan) => scan.status === query?.status)
    return { items, total: items.length, limit: 1, offset: 0 }
  })
}

beforeEach(() => unfinishedScans())

/** Lightweight poll payload: same metadata, no issues. */
function withoutIssues(scan: SavedScanDetail): SavedScanDetail {
  return { ...scan, issues: [] }
}

/**
 * Mock `fetchSavedScan` for polling tests: lightweight requests read the
 * current phase; full detail requests only happen when the hook asks for them.
 */
function mockPolling(state: { phase: "running" | "complete" | "error" }) {
  const runningScan = makeSavedScanDetail({
    status: "running",
    completed_at: null,
    current_page_url: "https://example.com/contact",
  })
  const completeScan = makeSavedScanDetail({ status: "complete" })
  const failedScan = makeSavedScanDetail({
    status: "error",
    completed_at: null,
    error_message: "Connection timeout",
  })

  vi.mocked(fetchSavedScan).mockImplementation(async (_scanId, _token, options) => {
    const base =
      state.phase === "complete"
        ? completeScan
        : state.phase === "error"
          ? failedScan
          : runningScan
    return options?.includeIssues === false ? withoutIssues(base) : base
  })
}

function requestKinds() {
  return vi.mocked(fetchSavedScan).mock.calls.map((call) =>
    call[2]?.includeIssues === false ? "light" : "full"
  )
}

async function startScan() {
  const { result } = renderHook(() => useDashboardScan(preferences))
  act(() => {
    result.current.setUrl("https://example.com")
  })

  let scanPromise: Promise<void> = Promise.resolve()
  act(() => {
    scanPromise = result.current.handleScan("multi")
  })

  return { result, scanPromise: () => scanPromise }
}

describe("useDashboardScan polling", () => {
  beforeEach(() => {
    vi.useFakeTimers()
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => queuedScanResponse,
      })
    )
  })

  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
    vi.clearAllMocks()
  })

  it("polls lightweight and fetches issues once when the summary changes", async () => {
    const state: { phase: "running" | "complete" } = { phase: "running" }
    mockPolling(state)
    const { result, scanPromise } = await startScan()

    await act(async () => {
      await vi.advanceTimersByTimeAsync(2100)
    })

    // First poll: lightweight status, then full detail because the scan
    // already has issues to stream.
    expect(requestKinds()).toEqual(["light", "full"])
    expect(result.current.isScanning).toBe(true)
    expect(result.current.result?.summary.total_issues).toBe(2)
    expect(result.current.result?.issues).toHaveLength(2)

    // Second poll with an unchanged summary: lightweight only, no refetch.
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2100)
    })
    expect(requestKinds()).toEqual(["light", "full", "light"])
    expect(result.current.result?.issues).toHaveLength(2)

    // Terminal status always fetches the full detail once.
    state.phase = "complete"
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2100)
    })
    expect(requestKinds()).toEqual(["light", "full", "light", "light", "full"])
    await act(async () => {
      await scanPromise()
    })

    expect(result.current.isScanning).toBe(false)
    expect(result.current.progressState).toBe("done")
    expect(result.current.result?.issues).toHaveLength(2)
    expect(result.current.notifications.map((item) => item.kind)).toEqual([
      "scan-complete",
    ])
  })

  it("fetches the full detail when the issue total changes mid-scan", async () => {
    const twoIssueScan = makeSavedScanDetail({
      status: "running",
      completed_at: null,
    })
    const threeIssueScan = makeSavedScanDetail({
      status: "running",
      completed_at: null,
      issues: [...makeSavedScanDetail().issues, extraIssue],
      summary: { total_issues: 3, high: 2, medium: 1, low: 0 },
    })

    let currentScan = twoIssueScan
    vi.mocked(fetchSavedScan).mockImplementation(async (_scanId, _token, options) => {
      return options?.includeIssues === false ? withoutIssues(currentScan) : currentScan
    })

    const { result, scanPromise } = await startScan()

    await act(async () => {
      await vi.advanceTimersByTimeAsync(2100)
    })
    expect(requestKinds()).toEqual(["light", "full"])
    expect(result.current.result?.issues).toHaveLength(2)

    currentScan = threeIssueScan
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2100)
    })

    expect(requestKinds()).toEqual(["light", "full", "light", "full"])
    expect(result.current.result?.summary.total_issues).toBe(3)
    expect(result.current.result?.issues).toHaveLength(3)

    // Stop the still-running poll loop.
    vi.mocked(cancelSavedScan).mockResolvedValue(
      makeSavedScanDetail({ status: "cancelled", completed_at: null })
    )
    await act(async () => {
      await result.current.cancelScan()
    })
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2100)
    })
    await act(async () => {
      await scanPromise()
    })
  })

  it("fetches the full detail for a failed scan before reporting the error", async () => {
    const state: { phase: "running" | "error" } = { phase: "error" }
    mockPolling(state)
    const { result, scanPromise } = await startScan()

    await act(async () => {
      await vi.advanceTimersByTimeAsync(2100)
    })
    await act(async () => {
      await scanPromise()
    })

    expect(requestKinds()).toEqual(["light", "full"])
    expect(result.current.progressState).toBe("error")
    expect(result.current.error).toBe("Connection timeout")
    expect(result.current.result?.issues).toHaveLength(2)
    expect(result.current.notifications).toEqual([
      expect.objectContaining({ kind: "scan-failed", title: "Scan failed" }),
    ])
  })

  it("refreshes replacement findings on a retry even when the count stays the same", async () => {
    const running = makeSavedScanDetail({
      status: "running",
      worker_attempts: 2,
      latest_issue_id: "first-attempt-issue",
    })
    let currentScan = running
    vi.mocked(fetchSavedScan).mockImplementation(async (_id, _token, options) =>
      options?.includeIssues === false ? withoutIssues(currentScan) : currentScan
    )
    const { result, scanPromise } = await startScan()
    await act(async () => vi.advanceTimersByTimeAsync(2100))
    expect(result.current.result?.issues).toEqual(running.issues)

    currentScan = {
      ...running,
      latest_issue_id: "retry-issue",
      issues: [extraIssue, running.issues[1]],
    }
    await act(async () => vi.advanceTimersByTimeAsync(2100))
    expect(requestKinds()).toEqual(["light", "full", "light", "full"])
    expect(result.current.result?.issues).toEqual(currentScan.issues)

    currentScan = { ...currentScan, status: "complete" }
    await act(async () => vi.advanceTimersByTimeAsync(2100))
    await act(async () => scanPromise())
  })

  it("shows interruption, keeps polling through retry, and retains saved findings on exhaustion", async () => {
    const running = makeSavedScanDetail({
      status: "running",
      worker_attempts: 1,
      completed_at: null,
    })
    let currentScan = running
    vi.mocked(fetchSavedScan).mockImplementation(async (_id, _token, options) =>
      options?.includeIssues === false ? withoutIssues(currentScan) : currentScan
    )
    const { result, scanPromise } = await startScan()

    await act(async () => vi.advanceTimersByTimeAsync(2100))
    expect(result.current.progressText).toContain("Scan running")
    expect(result.current.result?.issues).toEqual(running.issues)

    currentScan = { ...running, status: "queued", current_page_url: null }
    await act(async () => vi.advanceTimersByTimeAsync(362_000))
    expect(result.current.progressText).toBe("Scan interrupted. Waiting to retry.")
    expect(result.current.progressState).toBe("waiting")
    expect(result.current.canCancel).toBe(true)
    expect(result.current.result?.issues).toEqual(running.issues)
    expect(result.current.notifications).toEqual([])

    currentScan = { ...running, worker_attempts: 2 }
    await act(async () => vi.advanceTimersByTimeAsync(2100))
    expect(result.current.progressText).toContain("Retrying scan · Attempt 2 of")

    currentScan = {
      ...currentScan,
      status: "error",
      error_message: "Scan worker stopped responding and retry attempts were exhausted.",
    }
    await act(async () => vi.advanceTimersByTimeAsync(2100))
    await act(async () => scanPromise())
    expect(result.current.progressText).toBe("Scan failed")
    expect(result.current.error).toContain("retry attempts were exhausted")
    expect(result.current.result?.issues).toEqual(running.issues)
    expect(result.current.canCancel).toBe(false)
  })
})

describe("useDashboardScan after coming back to the dashboard", () => {
  const running = makeSavedScanDetail({
    status: "running",
    completed_at: null,
    requested_url: "https://example.com",
    current_page_url: "https://example.com/contact",
  })

  beforeEach(() => {
    vi.useFakeTimers()
    vi.stubGlobal("fetch", vi.fn())
  })

  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
    vi.clearAllMocks()
  })

  it("follows a scan that is still running until it ends", async () => {
    unfinishedScans(running)
    const state: { phase: "running" | "complete" } = { phase: "running" }
    mockPolling(state)
    const { result } = renderHook(() => useDashboardScan(preferences))

    await act(async () => vi.advanceTimersByTimeAsync(2100))
    expect(result.current.isScanning).toBe(true)
    expect(result.current.canCancel).toBe(true)
    expect(result.current.url).toBe("https://example.com")
    expect(result.current.progressText).toContain("Scan running")
    expect(result.current.result?.issues).toHaveLength(2)

    state.phase = "complete"
    await act(async () => vi.advanceTimersByTimeAsync(2100))
    expect(result.current.isScanning).toBe(false)
    expect(result.current.progressState).toBe("done")
    expect(result.current.notifications.map((item) => item.kind)).toEqual(["scan-complete"])
    // It was started before. Coming back must not start it again.
    expect(fetch).not.toHaveBeenCalled()
  })

  it("follows a waiting scan, and the newest one when there are two", async () => {
    unfinishedScans(
      { ...running, id: "older", started_at: "2026-01-01T00:00:00.000Z" },
      { ...running, id: "newer", status: "queued", started_at: "2026-01-02T00:00:00.000Z" }
    )
    mockPolling({ phase: "running" })
    renderHook(() => useDashboardScan(preferences))

    await act(async () => vi.advanceTimersByTimeAsync(2100))

    expect(vi.mocked(fetchSavedScan).mock.calls[0][0]).toBe("newer")
  })

  it("does not replace a scan that the user starts before the answer arrives", async () => {
    let answer = () => {}
    vi.mocked(fetchSavedScans).mockImplementation(
      () => new Promise((resolve) => {
        answer = () => resolve({ items: [{ ...running, id: "other" }], total: 1, limit: 1, offset: 0 })
      })
    )
    mockPolling({ phase: "running" })
    vi.mocked(fetch).mockResolvedValue(Response.json(queuedScanResponse))
    await startScan()

    await act(async () => answer())
    await act(async () => vi.advanceTimersByTimeAsync(2100))

    expect(vi.mocked(fetchSavedScan).mock.calls.map((call) => call[0])).not.toContain("other")
  })

  it("stays ready for a new scan when there is nothing to follow or the question fails", async () => {
    vi.mocked(fetchSavedScans).mockRejectedValue(new Error("Failed to fetch"))
    const { result } = renderHook(() => useDashboardScan(preferences))
    await act(async () => vi.advanceTimersByTimeAsync(2100))

    expect(result.current.isScanning).toBe(false)
    expect(result.current.error).toBe("")
    expect(result.current.progressState).toBe("idle")
  })

  it("stops following when the page closes", async () => {
    unfinishedScans(running)
    mockPolling({ phase: "running" })
    const { unmount } = renderHook(() => useDashboardScan(preferences))
    await act(async () => vi.advanceTimersByTimeAsync(2100))
    unmount()
    const requests = vi.mocked(fetchSavedScan).mock.calls.length

    await vi.advanceTimersByTimeAsync(10_000)

    expect(fetchSavedScan).toHaveBeenCalledTimes(requests)
  })
})

describe("useDashboardScan cancel", () => {
  beforeEach(() => {
    vi.useFakeTimers()
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => queuedScanResponse,
      })
    )
  })

  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
    vi.clearAllMocks()
  })

  it("ignores a delayed poll after retry cancellation is accepted and shows the final partial results", async () => {
    const waitingForCancel = makeSavedScanDetail({
      status: "running",
      worker_attempts: 2,
      completed_at: null,
      cancel_requested_at: "2026-07-12T00:00:00.000Z",
    })
    let currentScan: SavedScanDetail = { ...waitingForCancel, cancel_requested_at: null }
    vi.mocked(fetchSavedScan).mockImplementation(async (_id, _token, options) =>
      options?.includeIssues === false ? withoutIssues(currentScan) : currentScan
    )
    vi.mocked(cancelSavedScan).mockResolvedValue(waitingForCancel)

    const { result, scanPromise } = await startScan()

    await act(async () => {
      await vi.advanceTimersByTimeAsync(2100)
    })

    expect(result.current.canCancel).toBe(true)
    expect(result.current.activeScan?.status).toBe("running")
    expect(result.current.progressText).toContain("Retrying scan")

    const oldStatus = withoutIssues(currentScan)
    let releaseOldPoll!: (value: SavedScanDetail) => void
    const delayedPoll = new Promise<SavedScanDetail>((resolve) => {
      releaseOldPoll = resolve
    })
    vi.mocked(fetchSavedScan).mockImplementationOnce(() => delayedPoll)
    await act(async () => vi.advanceTimersByTimeAsync(2100))
    expect(requestKinds()).toEqual(["light", "full", "light"])

    await act(async () => {
      await result.current.cancelScan()
    })

    expect(cancelSavedScan).toHaveBeenCalledWith("scan-1", "test-token")
    expect(result.current.progressText).toContain("Cancellation requested")
    expect(result.current.activeScan?.status).toBe("running")
    expect(result.current.canCancel).toBe(false)
    expect(result.current.result?.issues).toHaveLength(2)

    await act(async () => releaseOldPoll(oldStatus))
    expect(result.current.progressText).toContain("Cancellation requested")
    expect(result.current.canCancel).toBe(false)

    currentScan = {
      ...waitingForCancel,
      status: "cancelled",
      issues: [...waitingForCancel.issues, extraIssue],
      summary: { ...waitingForCancel.summary, total_issues: 3, low: 1 },
    }
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5000)
    })
    await act(async () => {
      await scanPromise()
    })

    expect(requestKinds().slice(-2)).toEqual(["light", "full"])
    expect(result.current.progressState).toBe("cancelled")
    expect(result.current.progressText).toBe(SCAN_CANCELLED_PROGRESS_TEXT)
    expect(result.current.notifications.map((item) => item.kind)).toEqual(["scan-cancelled"])
    expect(result.current.isScanning).toBe(false)
    expect(result.current.result?.issues).toHaveLength(3)
  })

  it("shows the backend message and keeps polling when the scan already finished", async () => {
    const state: { phase: "running" | "complete" } = { phase: "running" }
    mockPolling(state)
    vi.mocked(cancelSavedScan).mockRejectedValue(
      new Error(
        "This scan has already finished. Refresh scan history to see the final result."
      )
    )

    const { result, scanPromise } = await startScan()

    await act(async () => {
      await vi.advanceTimersByTimeAsync(2100)
    })

    await act(async () => {
      await result.current.cancelScan()
    })

    expect(result.current.error).toContain("already finished")
    expect(result.current.progressState).toBe("active")
    expect(result.current.isCancelling).toBe(false)

    // The scan keeps polling after the rejected cancel and can still finish.
    state.phase = "complete"
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2100)
    })
    await act(async () => {
      await scanPromise()
    })

    expect(result.current.progressState).toBe("done")
    expect(requestKinds().at(-2)).toBe("light")
    expect(requestKinds().at(-1)).toBe("full")
  })
})

describe("useDashboardScan address and request errors", () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    vi.clearAllMocks()
  })

  async function scanAddress(address: string, response: Response) {
    const fetchMock = vi.fn().mockResolvedValue(response)
    vi.stubGlobal("fetch", fetchMock)
    const { result } = renderHook(() => useDashboardScan(preferences))
    act(() => result.current.setUrl(address))
    await act(async () => result.current.handleScan("single"))
    return { result, fetchMock }
  }

  it("adds https:// to the request and shows it in the field", async () => {
    const { result, fetchMock } = await scanAddress(
      "example.com",
      Response.json({ ...queuedScanResponse, status: "complete" })
    )

    expect(JSON.parse(fetchMock.mock.calls[0][1].body).url).toBe("https://example.com")
    expect(result.current.url).toBe("https://example.com")
  })

  it("shows a sentence when the API rejects the address with a list", async () => {
    const { result } = await scanAddress(
      "not a website",
      Response.json(
        { detail: [{ type: "url_parsing", loc: ["body", "url"], msg: "Input should be a valid URL" }] },
        { status: 422 }
      )
    )

    expect(result.current.error).toBe("Enter a valid website address, for example https://example.com.")
    expect(result.current.error).not.toContain("[object Object]")
  })

  it("says the server is not available when a proxy answers with a page", async () => {
    const { result } = await scanAddress(
      "example.com",
      new Response("<html>Bad gateway</html>", { status: 502 })
    )

    expect(result.current.error).toBe(
      "The server is not available right now. It may be starting up. Try again in a minute."
    )
  })
})
