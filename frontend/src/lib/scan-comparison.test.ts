import { describe, expect, it } from "vitest"
import { makeSavedScanDetail } from "@/test/saved-scan-fixtures"
import { compareScanIssues } from "./scan-comparison"

describe("compareScanIssues", () => {
  it("keeps the same problem on two pages apart", () => {
    const [issue] = makeSavedScanDetail().issues
    const home = { ...issue, page_url: "https://example.com/" }
    const contact = { ...issue, page_url: "https://example.com/contact" }

    const result = compareScanIssues([home, contact], [contact])

    expect(result.resolved).toEqual([home])
    expect(result.persistent).toEqual([contact])
    expect(result.added).toEqual([])
  })
})
