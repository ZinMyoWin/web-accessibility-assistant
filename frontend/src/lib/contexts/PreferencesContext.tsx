"use client"

import React, { createContext, useCallback, useContext, useEffect, useState } from "react"
import { apiFetch } from "@/lib/api"
import { ApiError, getApiErrorMessage } from "@/lib/api-error"
import { useAuth } from "@/lib/contexts/AuthContext"

export interface AppPreferences {
  ai_provider: string
  ai_model: string
  active_suggestion_provider: string
  auto_generate_suggestions: boolean

  default_scan_mode: string
  default_page_limit: number
  crawl_depth: number
  request_delay_ms: number
  page_timeout_ms: number
  ignored_url_patterns: string[]
  stay_within_domain: boolean
  respect_robots_txt: boolean
  skip_previously_scanned_pages: boolean

  wcag_standard: string
  include_best_practices: boolean
  fail_on_experimental: boolean

  email_notifications: boolean
  email_address: string | null
  notify_on_scan_complete: boolean
  notify_on_scan_failed: boolean
  notify_on_high_severity: boolean
  notify_score_threshold_enabled: boolean
  notify_score_threshold: number
  notify_severities: string[]
  weekly_summary: boolean

  theme: string
  reduced_motion: boolean
  high_contrast: boolean
  density: string

  has_api_key?: boolean
  api_key?: string | null
  clear_api_key?: boolean
}

const defaultPreferences: AppPreferences = {
  ai_provider: "openai",
  ai_model: "gpt-4o",
  active_suggestion_provider: "openai",
  auto_generate_suggestions: true,

  default_scan_mode: "multi",
  default_page_limit: 5,
  crawl_depth: 3,
  request_delay_ms: 250,
  page_timeout_ms: 15000,
  ignored_url_patterns: ["/logout", "/admin", "*.pdf"],
  stay_within_domain: true,
  respect_robots_txt: true,
  skip_previously_scanned_pages: true,

  wcag_standard: "wcag21aa",
  include_best_practices: true,
  fail_on_experimental: false,

  email_notifications: false,
  email_address: null,
  notify_on_scan_complete: true,
  notify_on_scan_failed: true,
  notify_on_high_severity: false,
  notify_score_threshold_enabled: false,
  notify_score_threshold: 70,
  notify_severities: ["high"],
  weekly_summary: false,

  theme: "light",
  reduced_motion: false,
  high_contrast: false,
  density: "comfortable",
}

interface PreferencesContextValue {
  preferences: AppPreferences
  isLoading: boolean
  error: string | null
  reloadPreferences: () => void
  /** Returns the settings as the server saved them. */
  updatePreferences: (newPrefs: Partial<AppPreferences>) => Promise<AppPreferences>
  clearScanHistory: () => Promise<void>
  resetPreferences: () => Promise<void>
}

const PreferencesContext = createContext<PreferencesContextValue | undefined>(undefined)

export function PreferencesProvider({ children }: { children: React.ReactNode }) {
  const { status, token } = useAuth()
  const [preferences, setPreferences] = useState<AppPreferences>(defaultPreferences)
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [reloadCount, setReloadCount] = useState(0)
  const reloadPreferences = useCallback(() => setReloadCount((count) => count + 1), [])

  useEffect(() => {
    async function fetchPreferences() {
      if (status === "loading") {
        return
      }
      if (!token) {
        setIsLoading(false)
        setPreferences(defaultPreferences)
        return
      }

      setIsLoading(true)
      setError(null)
      try {
        const response = await apiFetch("/preferences", token)
        if (!response.ok) {
          throw new Error("Failed to load preferences.")
        }

        const data = (await response.json()) as AppPreferences
        setPreferences(data)
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load preferences.")
      } finally {
        setIsLoading(false)
      }
    }
    void fetchPreferences()
  }, [status, token, reloadCount])

  async function updatePreferences(newPrefs: Partial<AppPreferences>): Promise<AppPreferences> {
    if (!token) {
      throw new Error("Authentication required.")
    }

    const payload = { ...newPrefs } as Partial<AppPreferences> & {
      clear_api_key?: boolean
    }

    if ("api_key" in payload && payload.api_key !== undefined) {
      const apiKey = payload.api_key ?? ""
      if (!apiKey.trim() && !payload.clear_api_key) {
        delete payload.api_key
      }
    }

    try {
      const response = await apiFetch("/preferences", token, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      })

      if (!response.ok) {
        const message = await getApiErrorMessage(response, "Failed to save preferences.")
        throw new ApiError(message, response.status)
      }

      const updated = (await response.json()) as AppPreferences
      setPreferences(updated)
      return updated
    } catch (err) {
      throw err instanceof Error ? err : new Error("Failed to save preferences.")
    }
  }

  async function clearScanHistory() {
    if (!token) {
      throw new Error("Authentication required.")
    }

    const response = await apiFetch("/scans", token, { method: "DELETE" })
    if (!response.ok) {
      throw new Error("Failed to clear scan history.")
    }
  }

  async function resetPreferences() {
    if (!token) {
      throw new Error("Authentication required.")
    }

    const response = await apiFetch("/preferences/reset", token, { method: "POST" })
    if (!response.ok) {
      throw new Error("Failed to reset preferences.")
    }

    const updated = (await response.json()) as AppPreferences
    setPreferences(updated)
  }

  return (
    <PreferencesContext.Provider
      value={{
        preferences,
        isLoading,
        error,
        reloadPreferences,
        updatePreferences,
        clearScanHistory,
        resetPreferences,
      }}
    >
      {children}
    </PreferencesContext.Provider>
  )
}

export function usePreferences() {
  const context = useContext(PreferencesContext)
  if (context === undefined) {
    throw new Error("usePreferences must be used within a PreferencesProvider")
  }
  return context
}
