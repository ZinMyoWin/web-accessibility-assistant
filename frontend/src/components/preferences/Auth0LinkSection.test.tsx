import { fireEvent, render, screen, waitFor } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"
import { Auth0LinkSection } from "./Auth0LinkSection"

afterEach(() => vi.unstubAllGlobals())

describe("Auth0LinkSection", () => {
  it("can check again after the status could not be loaded", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(new Response(null, { status: 502 }))
      .mockResolvedValueOnce(Response.json({ linked: false }))
    vi.stubGlobal("fetch", fetchMock)
    render(<Auth0LinkSection />)

    fireEvent.click(await screen.findByRole("button", { name: "Try again" }))

    await waitFor(() => expect(screen.getByRole("button", { name: "Link Auth0 account" })).toBeEnabled())
    expect(screen.queryByRole("button", { name: "Try again" })).not.toBeInTheDocument()
  })

  it("unlinks after the user confirms", async () => {
    const fetchMock = vi.fn(async (_url: string, init?: RequestInit) =>
      Response.json(init?.method === "DELETE" ? { unlinked: 1 } : { linked: true }))
    vi.stubGlobal("fetch", fetchMock)
    render(<Auth0LinkSection />)

    fireEvent.click(await screen.findByRole("button", { name: "Unlink" }))
    expect(fetchMock).toHaveBeenCalledTimes(1)
    fireEvent.click(await screen.findByRole("button", { name: "Yes, unlink" }))

    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("no longer read your scans"))
    expect(fetchMock).toHaveBeenLastCalledWith("/api/mcp/link", expect.objectContaining({ method: "DELETE" }))
    expect(screen.getByRole("button", { name: "Link Auth0 account", hidden: true })).toBeEnabled()
  })

  it("keeps the linked state when unlinking fails", async () => {
    vi.stubGlobal("fetch", vi.fn(async (_url: string, init?: RequestInit) =>
      init?.method === "DELETE" ? new Response(null, { status: 502 }) : Response.json({ linked: true })))
    render(<Auth0LinkSection />)

    fireEvent.click(await screen.findByRole("button", { name: "Unlink" }))
    fireEvent.click(await screen.findByRole("button", { name: "Yes, unlink" }))

    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Couldn’t unlink"))
    expect(screen.getByRole("button", { name: "Unlink", hidden: true })).toBeInTheDocument()
  })
})
