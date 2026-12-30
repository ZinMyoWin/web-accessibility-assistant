import { act, renderHook, waitFor } from "@testing-library/react"
import { beforeEach, describe, expect, it, vi } from "vitest"

import { useSavedScanIssues } from "@/hooks/useSavedScanIssues"
import { fetchSavedScan, fetchSavedScans } from "@/lib/saved-scans"
import { makeSavedScanDetail } from "@/test/saved-scan-fixtures"

vi.mock("@/lib/contexts/AuthContext", () => ({
  useAuth: () => ({ token: "test-token" }),
}))

vi.mock("@/lib/saved-scans", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/saved-scans")>()),
  fetchSavedScan: vi.fn(),
  fetchSavedScans: vi.fn(),
}))

beforeEach(() => {
  vi.resetAllMocks()
  const scan = makeSavedScanDetail()
  vi.mocked(fetchSavedScans).mockResolvedValue({
    items: [scan], total: 1, limit: 50, offset: 0,
  })
  vi.mocked(fetchSavedScan).mockResolvedValue(scan)
})

describe("saved issue state", () => {
  it("keeps an older linked scan and sorts each finding by distinct pages for its rule", async () => {
    const scan = makeSavedScanDetail({ id: "older-scan" })
    const repeated = scan.issues[1]
    scan.issues.push({ ...repeated, page_url: scan.url }, { ...repeated, page_url: scan.url })
    vi.mocked(fetchSavedScan).mockResolvedValue(scan)
    const { result } = renderHook(() => useSavedScanIssues(scan.id))
    await waitFor(() => expect(result.current.scans.map((item) => item.id)).toEqual(["older-scan", "scan-1"]))
    act(() => result.current.setSortBy("frequency"))
    expect(result.current.filteredIssues.map((issue) => issue.affectedPageCount)).toEqual([2, 2, 2, 1])
    expect(fetchSavedScan).toHaveBeenCalledTimes(1)
  })

  it("loads the selected scan and keeps filters, counts and selection together", async () => {
    const { result } = renderHook(() => useSavedScanIssues("scan-1"))
    await waitFor(() => expect(result.current.filteredIssues).toHaveLength(2))
    expect(fetchSavedScan).toHaveBeenCalledWith("scan-1", "test-token")
    expect(result.current.selectedIssue?.severity).toBe("high")
    expect(result.current.pageOptions.map((page) => page.url)).toEqual([
      "https://example.com", "https://example.com/contact",
    ])

    act(() => result.current.setPageFilter("https://example.com/contact"))
    await waitFor(() => expect(result.current.selectedIssue?.severity).toBe("medium"))
    expect(result.current.counts).toEqual({ high: 0, medium: 1, low: 0 })

    act(() => result.current.setSearchQuery("does not match"))
    await waitFor(() => expect(result.current.selectedIssue).toBeNull())
    expect(result.current.filteredIssues).toEqual([])
  })

  it("shows detail loading failures without retaining issues from that scan", async () => {
    vi.mocked(fetchSavedScan).mockRejectedValue(new Error("Scan not found"))
    const { result } = renderHook(() => useSavedScanIssues(null))
    await waitFor(() => expect(result.current.error).toBe("Scan not found"))
    expect(result.current.filteredIssues).toEqual([])
    expect(result.current.loadingIssues).toBe(false)
  })

  it("ignores a detail response that arrives after the hook unmounts", async () => {
    let resolveDetail!: (scan: ReturnType<typeof makeSavedScanDetail>) => void
    vi.mocked(fetchSavedScan).mockReturnValue(new Promise((resolve) => {
      resolveDetail = resolve
    }))
    const { result, unmount } = renderHook(() => useSavedScanIssues("scan-1"))
    await waitFor(() => expect(fetchSavedScan).toHaveBeenCalled())
    unmount()
    await act(async () => resolveDetail(makeSavedScanDetail()))
    expect(result.current.filteredIssues).toEqual([])
  })
})
