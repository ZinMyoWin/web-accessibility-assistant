"use client"

import { Switch } from "@/components/ui/switch"
import { SectionCard, FieldRow } from "@/components/preferences/SectionCard"
import { cn } from "@/lib/utils"
import type { AppPreferences } from "@/lib/contexts/PreferencesContext"

interface AppearanceSectionProps {
  draft: AppPreferences
  updateDraft: (update: Partial<AppPreferences>) => void
}

const themes = [
  { value: "light", label: "Light", previewClass: "bg-[#F5F5F3]", sidebarClass: "bg-[#EEECEA]", barClass: "bg-[#EEECEA]" },
  { value: "dark", label: "Dark", previewClass: "bg-[#1A1A18]", sidebarClass: "bg-[#2A2A28]", barClass: "bg-[#2A2A28]" },
  { value: "system", label: "System", previewClass: "bg-[#E7EBF4]", sidebarClass: "bg-[#8791A4]", barClass: "bg-[#8791A4]" },
]

const densities = ["Compact", "Default", "Comfortable"]

// The other themes and densities have no styles yet, so they cannot be chosen.
const ACTIVE_THEME = "light"
const ACTIVE_DENSITY = "Comfortable"

export function AppearanceSection({ draft, updateDraft }: AppearanceSectionProps) {
  return (
    <SectionCard
      id="sec-appear"
      title="Appearance"
      subtitle="Theme and display density"
      iconClass="bg-input text-muted-foreground"
      icon={
        <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" className="size-[15px]">
          <rect x="2" y="2" width="5" height="12" rx="1" /><rect x="9" y="2" width="5" height="7" rx="1" /><rect x="9" y="11" width="5" height="3" rx="1" />
        </svg>
      }
    >
      {/* Theme cards */}
      <FieldRow label="Theme" hint="Dark and System are coming soon.">
        <div className="flex flex-col gap-3 sm:flex-row">
          {themes.map((t) => (
            <button
              key={t.value}
              disabled={t.value !== ACTIVE_THEME}
              aria-pressed={t.value === ACTIVE_THEME}
              className={cn(
                "flex flex-1 flex-col overflow-hidden rounded-[10px] border transition-all focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
                t.value === ACTIVE_THEME
                  ? "border-primary ring-2 ring-primary/10"
                  : "cursor-not-allowed border-input opacity-60"
              )}
            >
              {/* Preview block */}
              <div className={cn("flex gap-1 p-2", t.previewClass)} style={{ height: 52 }}>
                <div className={cn("w-5 rounded-sm", t.sidebarClass)} />
                <div className="flex flex-1 flex-col gap-1">
                  <div className="h-[5px] w-3/5 rounded-sm bg-primary" />
                  <div className={cn("h-[5px] w-4/5 rounded-sm", t.barClass)} />
                  <div className={cn("h-[5px] w-1/2 rounded-sm", t.barClass)} />
                </div>
              </div>
              {/* Label */}
              <div className="flex items-center px-3 py-2.5">
                <span className={cn("text-sm font-medium", t.value === ACTIVE_THEME ? "text-accent-foreground" : "text-foreground")}>
                  {t.label}
                </span>
                <div className={cn(
                  "ml-auto flex size-3.5 items-center justify-center rounded-full border",
                  t.value === ACTIVE_THEME ? "border-primary bg-primary" : "border-input bg-muted"
                )}>
                  {t.value === ACTIVE_THEME && <div className="size-1.5 rounded-full bg-white" />}
                </div>
              </div>
            </button>
          ))}
        </div>
      </FieldRow>

      {/* Density */}
      <FieldRow label="Interface density" hint="More densities are coming soon.">
        <div className="flex flex-wrap gap-2">
          {densities.map((d) => (
            <button
              key={d}
              disabled={d !== ACTIVE_DENSITY}
              aria-pressed={d === ACTIVE_DENSITY}
              className={cn(
                "flex-1 rounded-[10px] border px-3 py-2 text-center text-sm font-medium transition-all focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
                d === ACTIVE_DENSITY
                  ? "border-primary bg-secondary text-primary"
                  : "cursor-not-allowed border-input bg-muted text-muted-foreground opacity-60"
              )}
            >
              {d}
            </button>
          ))}
        </div>
      </FieldRow>

      <FieldRow label="Animate scan progress" hint="Show live progress bar animation during active scans" horizontal>
        <Switch
          aria-label="Animate scan progress"
          checked={!draft.reduced_motion}
          onCheckedChange={(val) => {
            updateDraft({ reduced_motion: !val })
          }}
        />
      </FieldRow>
    </SectionCard>
  )
}
