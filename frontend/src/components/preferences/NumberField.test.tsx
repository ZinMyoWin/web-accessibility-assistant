import { fireEvent, render, screen } from "@testing-library/react"
import { useState } from "react"
import { describe, expect, it, vi } from "vitest"
import { NumberField } from "./NumberField"

const changed = vi.fn()
function Harness() {
  const [value, setValue] = useState(250)
  return <NumberField id="delay" label="Delay" hint="0–5000" value={value} min={0} max={5000} onChange={(next) => { changed(next); setValue(next) }} />
}

describe("NumberField", () => {
  it("never passes on an empty or impossible number", () => {
    changed.mockReset()
    render(<Harness />)
    const input = screen.getByLabelText("Delay")

    fireEvent.change(input, { target: { value: "" } })
    expect(changed).not.toHaveBeenCalled()
    fireEvent.blur(input)
    expect(input).toHaveValue(250)

    fireEvent.change(input, { target: { value: "90000" } })
    expect(changed).not.toHaveBeenCalled()
    fireEvent.blur(input)
    expect(changed).toHaveBeenLastCalledWith(5000)
    expect(input).toHaveValue(5000)

    fireEvent.change(input, { target: { value: "0" } })
    expect(changed).toHaveBeenLastCalledWith(0)
  })
})
