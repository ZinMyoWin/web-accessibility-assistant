import { fireEvent, render, screen } from "@testing-library/react"
import { describe, expect, it, vi } from "vitest"
import { AiProviderSection } from "./AiProviderSection"
import { makePreferences } from "@/test/make-preferences"

describe("AiProviderSection", () => {
  it("names the key, model and provider controls and preserves key replacement/clear semantics", () => {
    const updateDraft = vi.fn()
    render(<AiProviderSection draft={makePreferences({ has_api_key: true })} updateDraft={updateDraft} />)
    expect(screen.getByRole("button", { name: /OpenAI/ })).toHaveAttribute("aria-pressed", "true")
    fireEvent.change(screen.getByLabelText("API Key"), { target: { value: "replacement" } })
    expect(updateDraft).toHaveBeenCalledWith({ api_key: "replacement", clear_api_key: false })
    fireEvent.click(screen.getByRole("button", { name: "Clear" }))
    expect(updateDraft).toHaveBeenCalledWith({ api_key: "", clear_api_key: true })
    expect(screen.getByRole("combobox", { name: "Model" })).toBeInTheDocument()
    expect(screen.getByRole("switch", { name: "Generate suggestions automatically" })).toBeInTheDocument()
  })

  it("says at once that no key is left after Clear, and shows a new key again", () => {
    const saved = makePreferences({ has_api_key: true })
    const { rerender } = render(<AiProviderSection draft={saved} updateDraft={vi.fn()} />)
    expect(screen.getByText("Configured")).toBeInTheDocument()
    expect(screen.getByText("Connected")).toBeInTheDocument()

    rerender(<AiProviderSection draft={{ ...saved, api_key: "", clear_api_key: true }} updateDraft={vi.fn()} />)
    expect(screen.getByText("Not configured")).toBeInTheDocument()
    expect(screen.queryByText("Connected")).not.toBeInTheDocument()
    expect(screen.getByLabelText("API Key")).toHaveAttribute("placeholder", "Enter API key")

    rerender(<AiProviderSection draft={{ ...saved, api_key: "new-key", clear_api_key: false }} updateDraft={vi.fn()} />)
    expect(screen.getByText("Configured")).toBeInTheDocument()
  })

  it("uses the chosen provider for suggestions as well", () => {
    const updateDraft = vi.fn()
    render(<AiProviderSection draft={makePreferences()} updateDraft={updateDraft} />)
    fireEvent.click(screen.getByRole("button", { name: "DeepSeek" }))
    expect(updateDraft).toHaveBeenCalledWith({
      ai_provider: "deepseek",
      active_suggestion_provider: "deepseek",
      ai_model: "deepseek-v4-flash",
    })
  })

  it("does not offer features that do not exist yet", () => {
    render(<AiProviderSection draft={makePreferences({ active_suggestion_provider: "anthropic" })} updateDraft={vi.fn()} />)
    expect(screen.getByRole("button", { name: /Anthropic/ })).toBeDisabled()
    expect(screen.getByRole("switch", { name: "Generate suggestions automatically" })).toBeDisabled()
    expect(screen.getByText("Choose a provider to create repair suggestions.")).toBeInTheDocument()
  })

  it("reflects the restored provider when a draft is discarded", () => {
    const updateDraft = vi.fn()
    const { rerender } = render(<AiProviderSection draft={makePreferences({ ai_provider: "deepseek", active_suggestion_provider: "deepseek" })} updateDraft={updateDraft} />)
    expect(screen.getByRole("button", { name: "DeepSeek" })).toHaveAttribute("aria-pressed", "true")
    rerender(<AiProviderSection draft={makePreferences({ ai_provider: "openai" })} updateDraft={updateDraft} />)
    expect(screen.getByRole("button", { name: /OpenAI/ })).toHaveAttribute("aria-pressed", "true")
    expect(screen.getByRole("button", { name: "DeepSeek" })).toHaveAttribute("aria-pressed", "false")
  })
})
