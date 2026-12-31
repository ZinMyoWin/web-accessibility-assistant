import { describe, expect, it } from "vitest"

import { normalizeWebsiteUrl } from "@/lib/website-url"

describe("normalizeWebsiteUrl", () => {
  it.each([
    ["example.com", "https://example.com"],
    [" example.com/a?b=1 ", "https://example.com/a?b=1"],
    ["http://example.com", "http://example.com"],
    ["HTTPS://Example.com", "HTTPS://Example.com"],
    ["localhost:3000", "https://localhost:3000"],
    ["//example.com", "https://example.com"],
  ])("turns %j into %j", (typed, expected) => {
    expect(normalizeWebsiteUrl(typed)).toBe(expected)
  })
})
