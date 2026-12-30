import { describe, expect, it } from "vitest"
import { getSafeCallbackPath } from "./safe-callback"

const origin = "https://audit.example.com"

describe("getSafeCallbackPath", () => {
  it.each([
    ["/preferences?tab=ai#sec-mcp", "/preferences?tab=ai#sec-mcp"],
    ["https://audit.example.com/reports/1", "/reports/1"],
    [null, "/dashboard"],
    ["", "/dashboard"],
  ])("keeps a page of this website (%s)", (value, expected) => {
    expect(getSafeCallbackPath(value, origin)).toBe(expected)
  })

  it.each([
    "https://evil.example.com/login",
    "//evil.example.com",
    "/\\evil.example.com",
    "\\\\evil.example.com",
    "/\t/evil.example.com",
    "javascript:alert(1)",
    "https://audit.example.com.evil.example.com/",
    "http://[broken",
  ])("sends another address to the dashboard (%s)", (value) => {
    expect(getSafeCallbackPath(value, origin)).toBe("/dashboard")
  })

  it("does not return a path that a browser reads as another website", () => {
    expect(getSafeCallbackPath("https://audit.example.com//evil.example.com", origin)).toBe("/dashboard")
  })
})
