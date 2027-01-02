import { render, screen } from "@testing-library/react"
import { describe, expect, it } from "vitest"

import { ProgressPanel } from "@/components/home/ProgressPanel"

describe("ProgressPanel", () => {
  it("exposes the scan percentage to assistive technology", () => {
    render(<ProgressPanel progress={42} progressText="Scanning pages" progressState="active" />)
    expect(screen.getByRole("progressbar", { name: "Scan progress" })).toHaveAttribute("aria-valuenow", "42")
  })
  it("renders active scan progress and percentage", () => {
    render(
      <ProgressPanel
        progress={42}
        progressText="Running axe-core across crawled pages..."
        progressState="active"
      />
    )

    expect(screen.getByText("Running axe-core across crawled pages...")).toBeInTheDocument()
    expect(screen.getByText("42%")).toBeInTheDocument()
  })

  it("moves the bar without an animation when the user turned it off", () => {
    const panel = { progress: 42, progressText: "Scanning pages", progressState: "active" } as const
    const { rerender } = render(<ProgressPanel {...panel} />)
    const bar = screen.getByRole("progressbar").firstElementChild
    expect(bar).toHaveClass("transition-[width]")

    rerender(<ProgressPanel {...panel} animate={false} />)
    expect(bar).not.toHaveClass("transition-[width]")
    expect(bar).toHaveStyle({ width: "42%" })
  })

  it("renders completed scan state", () => {
    render(
      <ProgressPanel
        progress={100}
        progressText="Scan complete - 0 issues found across 1 page"
        progressState="done"
      />
    )

    expect(screen.getByText("Scan complete - 0 issues found across 1 page")).toBeInTheDocument()
    expect(screen.getByText("100%")).toBeInTheDocument()
  })
})
