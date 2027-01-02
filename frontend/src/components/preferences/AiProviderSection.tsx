"use client"

import { Input } from "@/components/ui/input"
import { Button } from "@/components/ui/button"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Switch } from "@/components/ui/switch"
import { SectionCard, FieldRow } from "@/components/preferences/SectionCard"
import { cn } from "@/lib/utils"
import type { AppPreferences } from "@/lib/contexts/PreferencesContext"

const providers = ["openai", "deepseek"] as const
type Provider = (typeof providers)[number]

const providerLabels: Record<Provider, string> = {
  openai: "OpenAI",
  deepseek: "DeepSeek",
}

const providerModels: Record<Provider, string[]> = {
  openai: ["gpt-4o", "gpt-4o-mini", "gpt-4-turbo"],
  deepseek: ["deepseek-v4-flash", "deepseek-v4-pro", "deepseek-chat", "deepseek-reasoner"],
}

interface AiProviderSectionProps {
  draft: AppPreferences
  updateDraft: (update: Partial<AppPreferences>) => void
}

export function AiProviderSection({ draft, updateDraft }: AiProviderSectionProps) {
  // The server uses active_suggestion_provider, so that is the one to show.
  const savedProvider = draft.active_suggestion_provider || draft.ai_provider
  const activeProvider = providers.find((provider) => provider === savedProvider)
  // "Clear" removes the saved key only when the user saves, but show it at once.
  const keepsSavedKey = Boolean(draft.has_api_key) && !draft.clear_api_key
  const hasKey = keepsSavedKey || Boolean(draft.api_key)

  return (
    <SectionCard
      id="sec-ai"
      title="AI Provider"
      subtitle="API keys and model selection for repair suggestions"
      iconClass="bg-secondary text-primary"
      icon={
        <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" className="size-[15px]">
          <path d="M3 8a5 5 0 0110 0M8 3v1M8 12v1M12.2 5.2l-.7.7M4.5 10.5l-.7.7M13 8h-1M4 8H3" strokeLinecap="round" />
        </svg>
      }
    >
      <div className="flex flex-wrap gap-2">
        {providers.map((p) => (
          <button
            key={p}
            aria-pressed={activeProvider === p}
            onClick={() => {
              updateDraft({
                ai_provider: p,
                active_suggestion_provider: p,
                ai_model: providerModels[p][0],
              })
            }}
            className={cn(
              "flex items-center gap-2 rounded-[10px] border px-3 py-2 text-sm font-medium transition-all focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
              activeProvider === p
                ? "border-primary bg-secondary text-primary ring-2 ring-primary/10"
                : "border-input bg-muted text-muted-foreground hover:border-primary/50 hover:text-accent-foreground"
            )}
          >
            <span className={cn("size-[7px] rounded-full", activeProvider === p ? "bg-primary" : "bg-input")} />
            {providerLabels[p]}
            {activeProvider === p && keepsSavedKey && (
              <span className="rounded-full bg-secondary px-1.5 py-px text-sm font-medium text-accent-foreground">
                Connected
              </span>
            )}
          </button>
        ))}
        <button
          disabled
          className="flex cursor-not-allowed items-center gap-2 rounded-[10px] border border-input bg-muted px-3 py-2 text-sm font-medium text-muted-foreground opacity-60"
        >
          Anthropic (coming soon)
        </button>
      </div>
      {!activeProvider && (
        <p className="text-sm text-foreground">Choose a provider to create repair suggestions.</p>
      )}

      {providers.map((p) =>
        activeProvider !== p ? null : (
          <div key={p} className="flex flex-col gap-4">
            <FieldRow label="API Key" htmlFor="preference-api-key" hint="One key is stored. Enter a new key when you change the provider.">
              <div className="relative flex items-center">
                <Input
                  id="preference-api-key"
                  type="password"
                  value={draft.api_key ?? ""}
                  placeholder={keepsSavedKey ? "API key stored. Enter a new key to replace." : "Enter API key"}
                  className="h-11 pr-20 text-sm"
                  onChange={(e) =>
                    updateDraft({ api_key: e.target.value, clear_api_key: false })
                  }
                />
                <div className="absolute right-2 flex items-center gap-1.5">
                  <Button
                    variant="outline"
                    size="sm"
                    className="h-8 gap-1 px-2 text-xs"
                    onClick={() => updateDraft({ api_key: "", clear_api_key: true })}
                  >
                    Clear
                  </Button>
                </div>
              </div>
              <div className={cn(
                "flex items-center gap-2 rounded-[10px] px-3 py-2.5 text-xs",
                hasKey
                  ? "bg-secondary text-accent-foreground"
                  : "bg-muted text-muted-foreground"
              )}>
                <span className={cn("size-[7px] rounded-full", hasKey ? "bg-primary" : "bg-muted-foreground")} />
                {hasKey ? "Configured" : "Not configured"}
              </div>
            </FieldRow>

            <FieldRow label="Model" htmlFor="preference-model" hint="Used for repair suggestion generation and natural language explanations.">
              <Select value={providerModels[p].includes(draft.ai_model) ? draft.ai_model : providerModels[p][0]} onValueChange={(val) => updateDraft({ ai_model: val })}>
                <SelectTrigger id="preference-model" className="h-11 border-input bg-background text-sm">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {providerModels[p].map((m) => (
                    <SelectItem key={m} value={m}>{m}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </FieldRow>
          </div>
        )
      )}

      <div className="h-px bg-border" />

      <FieldRow label="Generate suggestions automatically" hint="Coming soon. For now, create suggestions from a report." horizontal>
        <Switch
          aria-label="Generate suggestions automatically"
          checked={false}
          disabled
        />
      </FieldRow>
    </SectionCard>
  )
}
