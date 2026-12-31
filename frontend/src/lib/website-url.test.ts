import { describe, expect, it } from "vitest"

import { getPageKey, normalizeWebsiteUrl } from "@/lib/website-url"

describe("normalizeWebsiteUrl", () => {
  it.each([
    ["example.com", "https://example.com"],
    [" example.com/a?b=1 ", "https://example.com/a?b=1"],
    ["http://example.com", "http://example.com"],
    ["HTTPS://Example.com", "HTTPS://Example.com"],
    ["localhost:3000", "https://localhost:3000"],
    ["//example.com", "https://example.com"],
    // The API can read these, so adding https:// in front would break them.
    ["http:/example.com", "http:/example.com"],
    ["https:example.com", "https:example.com"],
    ["HTTPS:/Example.com", "HTTPS:/Example.com"],
  ])("turns %j into %j", (typed, expected) => {
    expect(normalizeWebsiteUrl(typed)).toBe(expected)
  })
})

// The same rules as _normalize_url in the backend crawler.
describe("getPageKey", () => {
  it.each([
    ["https://a.com/#pricing", "https://a.com/"],
    ["https://a.com/about#team", "https://a.com/about"],
    ["https://a.com/about/", "https://a.com/about"],
    ["https://a.com", "https://a.com/"],
    ["HTTPS://A.COM/about", "https://a.com/about"],
    ["https://a.com/about/?tab=1", "https://a.com/about?tab=1"],
    ["https://a.com/about?", "https://a.com/about"],
  ])("sees %j and %j as one page", (first, second) => {
    expect(getPageKey(first)).toBe(getPageKey(second))
  })

  it.each([
    ["https://a.com/about?tab=1", "https://a.com/about?tab=2"],
    ["https://a.com/about?tab=1", "https://a.com/about"],
    ["https://a.com/About", "https://a.com/about"],
    ["http://a.com/about", "https://a.com/about"],
  ])("keeps %j and %j apart", (first, second) => {
    expect(getPageKey(first)).not.toBe(getPageKey(second))
  })

  it("returns text that is not an address as it is", () => {
    expect(getPageKey("Page URL not recorded/")).toBe("Page URL not recorded/")
  })
})
