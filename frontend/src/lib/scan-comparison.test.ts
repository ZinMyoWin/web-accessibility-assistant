import { describe, expect, it } from "vitest"
import { makeSavedScanDetail } from "@/test/saved-scan-fixtures"
import { compareScans } from "./scan-comparison"

const HOME = "https://example.com/"
const CONTACT = "https://example.com/contact"
const ABOUT = "https://example.com/about"

const [sample] = makeSavedScanDetail().issues
const issueOn = (page_url: string | null, rule_id = sample.rule_id) => ({ ...sample, page_url, rule_id })
const scanOf = (scanned_page_urls: string[], issues: (typeof sample)[]) => ({ scanned_page_urls, issues })

describe("compareScans", () => {
  it("keeps the same problem on two pages apart", () => {
    const home = issueOn(HOME)
    const contact = issueOn(CONTACT)

    const result = compareScans(
      scanOf([HOME, CONTACT], [home, contact]),
      scanOf([HOME, CONTACT], [contact]),
    )

    expect(result.resolved).toEqual([home])
    expect(result.persistent).toEqual([contact])
    expect(result.added).toEqual([])
  })

  it("does not call problems on skipped pages resolved", () => {
    const home = issueOn(HOME)
    const before = scanOf(
      [HOME, CONTACT, ABOUT],
      [home, issueOn(CONTACT), issueOn(ABOUT), issueOn(ABOUT, "link-name")],
    )

    const result = compareScans(before, scanOf([HOME], [home]))

    expect(result.resolved).toEqual([])
    expect(result.added).toEqual([])
    expect(result.persistent).toEqual([home])
    expect(result.sharedPageCount).toBe(1)
    expect(result.onlyInOlder).toEqual([
      { url: CONTACT, issueCount: 1 },
      { url: ABOUT, issueCount: 2 },
    ])
    expect(result.onlyInNewer).toEqual([])
    expect(result.before).toEqual({ total: 1, high: 1 })
    expect(result.after).toEqual({ total: 1, high: 1 })
  })

  it("counts a fixed problem on a shared page as resolved", () => {
    const fixed = issueOn(HOME)

    const result = compareScans(scanOf([HOME], [fixed]), scanOf([HOME], []))

    expect(result.resolved).toEqual([fixed])
    expect(result.before).toEqual({ total: 1, high: 1 })
    expect(result.after).toEqual({ total: 0, high: 0 })
  })

  it("does not call problems on a newly checked page new", () => {
    const result = compareScans(
      scanOf([HOME], []),
      scanOf([HOME, CONTACT], [issueOn(CONTACT)]),
    )

    expect(result.added).toEqual([])
    expect(result.after).toEqual({ total: 0, high: 0 })
    expect(result.onlyInNewer).toEqual([{ url: CONTACT, issueCount: 1 }])
  })

  it("compares nothing when the scans share no page", () => {
    const result = compareScans(
      scanOf([HOME], [issueOn(HOME)]),
      scanOf([CONTACT], [issueOn(CONTACT)]),
    )

    expect(result.sharedPageCount).toBe(0)
    expect([result.resolved, result.persistent, result.added]).toEqual([[], [], []])
    expect(result.onlyInOlder).toEqual([{ url: HOME, issueCount: 1 }])
    expect(result.onlyInNewer).toEqual([{ url: CONTACT, issueCount: 1 }])
  })

  it("lists a skipped page without problems with 0", () => {
    const result = compareScans(scanOf([HOME, CONTACT], []), scanOf([HOME], []))

    expect(result.onlyInOlder).toEqual([{ url: CONTACT, issueCount: 0 }])
  })

  it.each([
    ["a #fragment", "https://example.com/#pricing", HOME],
    ["a final slash", "https://example.com/about/", ABOUT],
  ])("sees one page when two spellings differ by %s", (_name, oldUrl, newUrl) => {
    const old = issueOn(oldUrl)

    const result = compareScans(scanOf([oldUrl], [old]), scanOf([newUrl], [issueOn(newUrl)]))

    expect(result.sharedPageCount).toBe(1)
    expect(result.persistent).toEqual([old])
    expect([result.resolved, result.added]).toEqual([[], []])
    expect([result.onlyInOlder, result.onlyInNewer]).toEqual([[], []])
  })

  it("lists an unchecked page once, with the first spelling", () => {
    const result = compareScans(
      scanOf(["https://example.com/about/", ABOUT], [issueOn(ABOUT)]),
      scanOf([HOME], []),
    )

    expect(result.onlyInOlder).toEqual([{ url: "https://example.com/about/", issueCount: 1 }])
  })

  it("counts a problem that one scan saved several times only once", () => {
    // Old scans could save one page several times.
    const same = issueOn(HOME)

    const result = compareScans(scanOf([HOME], [same, same, same]), scanOf([HOME], [same]))

    expect(result.before).toEqual({ total: 1, high: 1 })
    expect(result.after).toEqual({ total: 1, high: 1 })
    expect(result.resolved).toEqual([])
    expect(result.persistent).toEqual([same])
  })

  it("keeps comparing a problem that has no page address", () => {
    const old = issueOn(null)

    const result = compareScans(scanOf([HOME], [old]), scanOf([HOME], [old]))

    expect(result.persistent).toEqual([old])
    expect(result.before).toEqual({ total: 1, high: 1 })
  })
})
