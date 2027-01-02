import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { ApiError } from "@/lib/api-error"
import { fetchSavedScan } from "@/lib/saved-scans"
import { getPollInterval } from "./poll-interval"
import { pollScanUntilComplete } from "./scan-polling"

vi.mock("@/lib/saved-scans", () => ({ fetchSavedScan: vi.fn() }))

const finishedScan = {
  id: "scan-1", status: "complete", requested_url: "https://example.com",
  summary: { total_issues: 0 }, issues: [],
} as never

describe("scan polling", () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => {
    vi.useRealTimers()
    vi.mocked(fetchSavedScan).mockReset()
  })

  it("shows a finished scan after half a second instead of two", async () => {
    vi.mocked(fetchSavedScan).mockResolvedValue(finishedScan)

    const result = pollScanUntilComplete("scan-1", undefined, "token", () => false)
    await vi.advanceTimersByTimeAsync(500)

    await expect(result).resolves.toMatchObject({ scan_id: "scan-1", status: "complete" })
  })

  it.each([
    ["the network", new TypeError("Failed to fetch")],
    ["a restarting server", new ApiError("The server is not available right now.", 503)],
  ])("goes on after a short problem with %s", async (_name, problem) => {
    vi.mocked(fetchSavedScan)
      .mockRejectedValueOnce(problem)
      .mockRejectedValueOnce(problem)
      .mockResolvedValue(finishedScan)

    const result = pollScanUntilComplete("scan-1", undefined, "token", () => false)
    await vi.advanceTimersByTimeAsync(10_000)

    await expect(result).resolves.toMatchObject({ status: "complete" })
  })

  it("gives up when the problem does not go away", async () => {
    vi.mocked(fetchSavedScan).mockRejectedValue(new TypeError("Failed to fetch"))

    const result = pollScanUntilComplete("scan-1", undefined, "token", () => false)
    const check = expect(result).rejects.toThrow("Failed to fetch")
    await vi.advanceTimersByTimeAsync(60_000)

    await check
    expect(vi.mocked(fetchSavedScan).mock.calls.length).toBeLessThan(10)
  })

  it.each([401, 403, 404])("does not ask again after the final answer %i", async (status) => {
    vi.mocked(fetchSavedScan).mockRejectedValue(new ApiError("No.", status))

    const result = pollScanUntilComplete("scan-1", undefined, "token", () => false)
    const check = expect(result).rejects.toThrow("No.")
    await vi.advanceTimersByTimeAsync(600)

    await check
    expect(fetchSavedScan).toHaveBeenCalledTimes(1)
  })

  it("stops waiting for the next try when the user leaves the page", async () => {
    let left = false
    vi.mocked(fetchSavedScan).mockRejectedValue(new TypeError("Failed to fetch"))

    const result = pollScanUntilComplete("scan-1", undefined, "token", () => left)
    const check = expect(result).rejects.toThrow("Scan cancelled.")
    await vi.advanceTimersByTimeAsync(600)
    left = true
    await vi.advanceTimersByTimeAsync(5000)

    await check
    expect(fetchSavedScan).toHaveBeenCalledTimes(1)
  })

  it("asks less often when a scan takes long", () => {
    const intervals = Array.from({ length: 10 }, (_, index) => getPollInterval(index))

    expect(intervals[0]).toBe(500)
    expect(intervals.at(-1)).toBe(2000)
    expect([...intervals].sort((a, b) => a - b)).toEqual(intervals)
  })
})
