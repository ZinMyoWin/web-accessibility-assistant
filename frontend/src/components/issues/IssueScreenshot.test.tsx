import { fireEvent, render, screen } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import { IssueScreenshot } from "./IssueScreenshot"

describe("IssueScreenshot", () => {
  it("shows a small element at its real size", () => {
    render(<IssueScreenshot src="data:image/jpeg;base64,AA==" alt="Screenshot for button-name" />)

    const image = screen.getByRole("img", { name: "Screenshot for button-name" })
    expect(image).toHaveClass("w-auto", "max-w-full")
    expect(image).not.toHaveClass("w-full")
  })

  it("explains why there is no picture", () => {
    render(<IssueScreenshot src={null} alt="Screenshot" />)

    expect(screen.queryByRole("img")).not.toBeInTheDocument()
    expect(screen.getByText(/No screenshot\. The element may be hidden/)).toBeInTheDocument()
  })

  it("says so when the picture cannot be loaded", () => {
    render(<IssueScreenshot src="https://example.com/gone.jpg" alt="Screenshot" />)

    fireEvent.error(screen.getByRole("img"))

    expect(screen.getByText("The screenshot could not be loaded.")).toBeInTheDocument()
  })
})
