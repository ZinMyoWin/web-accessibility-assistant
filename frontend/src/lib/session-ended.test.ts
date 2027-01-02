import { afterEach, describe, expect, it, vi } from "vitest"
import { API_BASE_URL, apiFetch, onSessionEnded } from "@/lib/api"
import { authErrorMessage } from "@/lib/auth-errors"
import {
  cancelSavedScan,
  fetchRepairSuggestionBundle,
  fetchRepairSuggestionGroups,
  fetchSavedScan,
  fetchSavedScans,
  generateRepairSuggestionGroup,
  removeScanQueuePage,
} from "@/lib/saved-scans"

afterEach(() => vi.unstubAllGlobals())

describe("requests to the API", () => {
  it("sends the login with every request and keeps the other headers", async () => {
    const fetchMock = vi.fn(async () => new Response(null, { status: 200 }))
    vi.stubGlobal("fetch", fetchMock)

    await apiFetch("/scans", "token", { method: "DELETE", headers: { "X-Test": "1" } })

    expect(fetchMock).toHaveBeenCalledWith(`${API_BASE_URL}/scans`, {
      method: "DELETE",
      headers: { "X-Test": "1", Authorization: "Bearer token" },
    })
  })

  it.each([
    ["the scan list", () => fetchSavedScans("token")],
    ["one scan", () => fetchSavedScan("1", "token")],
    ["cancel", () => cancelSavedScan("1", "token")],
    ["the queue", () => removeScanQueuePage("1", "https://example.com", "token")],
    ["the suggestions", () => fetchRepairSuggestionGroups("1", "token")],
    ["a new suggestion", () => generateRepairSuggestionGroup("1", "key", "token")],
    ["the suggestion file", () => fetchRepairSuggestionBundle("1", "token")],
  ])("notices an ended session in the request for %s", async (_name, request) => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(null, { status: 401 })))
    const listener = vi.fn()
    const stopListening = onSessionEnded(listener)

    await expect(request()).rejects.toThrow()
    stopListening()

    expect(listener).toHaveBeenCalledWith("token")
  })

  it("explains on the login page why the user must log in again", () => {
    expect(authErrorMessage("session_ended", "")).toMatch(/Log in again/)
  })
})
