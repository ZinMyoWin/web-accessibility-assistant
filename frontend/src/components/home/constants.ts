import type { IssueSeverity, ProgressState, ScanSummary } from "@/components/home/types"
import { API_BASE_URL } from "@/lib/api"

export const API = API_BASE_URL

export const EMPTY_SUMMARY: ScanSummary = {
  total_issues: 0,
  high: 0,
  medium: 0,
  low: 0,
}

export const severityBadgeClass: Record<IssueSeverity, string> = {
  high: "bg-[var(--high-bg)] text-[var(--high-text)]",
  medium: "bg-[var(--medium-bg)] text-[var(--medium-text)]",
  low: "bg-[var(--low-bg)] text-[var(--low-text)]",
}

export const severityBarClass: Record<IssueSeverity, string> = {
  high: "bg-[var(--high)]",
  medium: "bg-[var(--medium)]",
  low: "bg-[var(--low)]",
}

export const severityValueClass: Record<IssueSeverity, string> = {
  high: "text-[var(--high-text)]",
  medium: "text-[var(--medium-text)]",
  low: "text-[var(--low-text)]",
}

export const progressStateClass: Record<ProgressState, string> = {
  idle: "text-muted-foreground",
  active: "text-primary",
  waiting: "text-muted-foreground font-medium",
  done: "text-accent-foreground font-medium",
  error: "text-destructive",
  cancelled: "text-muted-foreground font-medium",
}

export const severityFilters = ["all", "high", "medium", "low"] as const
