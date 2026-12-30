import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { fetchSavedScan } from "@/lib/saved-scans"
import { getPollInterval } from "./poll-interval"
import { pollScanUntilComplete } from "./scan-polling"

vi.mock("@/lib/saved-scans", () => ({ fetchSavedScan: vi.fn() }))

describe("scan polling", () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => vi.useRealTimers())

  it("shows a finished scan after half a second instead of two", async () => {
    vi.mocked(fetchSavedScan).mockResolvedValue({
      id: "scan-1", status: "complete", requested_url: "https://example.com",
      summary: { total_issues: 0 }, issues: [],
    } as never)

    const result = pollScanUntilComplete("scan-1", undefined, "token", () => false)
    await vi.advanceTimersByTimeAsync(500)

    await expect(result).resolves.toMatchObject({ scan_id: "scan-1", status: "complete" })
  })

  it("asks less often when a scan takes long", () => {
    const intervals = Array.from({ length: 10 }, (_, index) => getPollInterval(index))

    expect(intervals[0]).toBe(500)
    expect(intervals.at(-1)).toBe(2000)
    expect([...intervals].sort((a, b) => a - b)).toEqual(intervals)
  })
})
