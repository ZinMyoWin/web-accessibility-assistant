"use client"

import { useEffect, useState } from "react"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { fetchSavedScan, type SavedScanDetail, type SavedScanIssue } from "@/lib/saved-scans"
import { compareScans, type UncheckedPage } from "@/lib/scan-comparison"
import { useAuth } from "@/lib/contexts/AuthContext"
import { cn } from "@/lib/utils"

interface ScanHistoryCompareViewProps {
  compareIds: string[]
  onBack: () => void
}

function formatDate(iso: string) {
  return new Date(iso).toLocaleString("en-GB", {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  })
}

export function ScanHistoryCompareView({ compareIds, onBack }: ScanHistoryCompareViewProps) {
  const { token } = useAuth()
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState("")
  const [scans, setScans] = useState<[SavedScanDetail, SavedScanDetail] | null>(null)

  useEffect(() => {
    async function load() {
      if (compareIds.length !== 2) {
        setError("Please select exactly 2 scans to compare.")
        setLoading(false)
        return
      }
      if (!token) {
        setError("Authentication required.")
        setLoading(false)
        return
      }
      const authToken = token

      setLoading(true)
      try {
        const [scan1, scan2] = await Promise.all([
          fetchSavedScan(compareIds[0], authToken),
          fetchSavedScan(compareIds[1], authToken),
        ])

        // Sort older first, newer second
        const sorted = [scan1, scan2].sort(
          (a, b) => new Date(a.started_at).getTime() - new Date(b.started_at).getTime()
        ) as [SavedScanDetail, SavedScanDetail]

        setScans(sorted)
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load scans for comparison.")
      } finally {
        setLoading(false)
      }
    }

    void load()
  }, [compareIds, token])

  if (loading) {
    return (
      <div className="flex animate-in fade-in flex-col items-center justify-center gap-4 rounded-[18px] border border-border bg-card py-20 text-muted-foreground">
        <svg className="size-6 animate-spin" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
          <circle cx="12" cy="12" r="10" strokeOpacity="0.25" />
          <path d="M12 2a10 10 0 0 1 10 10" strokeLinecap="round" />
        </svg>
        <p className="text-sm">Analyzing scan differences...</p>
      </div>
    )
  }

  if (error || !scans) {
    return (
      <div className="rounded-[18px] border border-red-600/20 bg-[var(--severity-critical-bg)] p-6">
        <p className="text-sm text-[var(--severity-critical-text)]">{error || "Could not compare scans."}</p>
        <Button variant="outline" size="sm" onClick={onBack} className="mt-4">
          Go back
        </Button>
      </div>
    )
  }

  const [oldScan, newScan] = scans

  const comparison = compareScans(oldScan, newScan)
  const { sharedPageCount, onlyInOlder, onlyInNewer } = comparison
  const resolvedIssues = comparison.resolved
  const persistentIssues = comparison.persistent
  const newIssues = comparison.added
  const hasSharedPages = sharedPageCount > 0
  const pagesDiffer = onlyInOlder.length > 0 || onlyInNewer.length > 0

  const oldScore = oldScan.score
  const newScore = newScan.score
  const scoreDiff = oldScore != null && newScore != null ? newScore - oldScore : 0
  const totalDiff = comparison.after.total - comparison.before.total
  const highDiff = comparison.after.high - comparison.before.high

  return (
    <div className="flex animate-in fade-in flex-col gap-6">
      <div className="flex items-center justify-between">
        <div>
          <div className="flex items-center gap-2">
            <Button variant="outline" size="sm" onClick={onBack} className="gap-1.5 text-sm text-muted-foreground">
              <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" className="mr-1 size-3">
                <path d="M10 3L5 8l5 5" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
              Back
            </Button>
            <h2 className="text-lg font-semibold tracking-tight">Scan Comparison</h2>
          </div>
          <p className="mt-1 text-sm text-muted-foreground">
            Comparing <strong className="text-foreground">{formatDate(oldScan.started_at)}</strong> against{" "}
            <strong className="text-foreground">{formatDate(newScan.started_at)}</strong>
          </p>
        </div>
      </div>

      {(pagesDiffer || !hasSharedPages) && (
        <p className="rounded-[18px] border border-border bg-card p-5 text-sm text-muted-foreground">
          {hasSharedPages
            ? `These scans did not check the same pages. The numbers below only count the ${sharedPageCount} ${sharedPageCount === 1 ? "page" : "pages"} that both scans checked.`
            : "These scans have no page in common, so their problems cannot be compared."}
        </p>
      )}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <DiffCard
          title="Score"
          oldValue={oldScore}
          newValue={newScore}
          diff={scoreDiff}
          invertColors // Positive diff is good
          notComparableReason={
            pagesDiffer
              ? "The score covers all pages of a scan, and these scans checked different pages."
              : undefined
          }
        />
        {hasSharedPages && <>
        <DiffCard
          title="Total Issues"
          oldValue={comparison.before.total}
          newValue={comparison.after.total}
          diff={totalDiff}
        />
        <DiffCard
          title="High Severity Issues"
          oldValue={comparison.before.high}
          newValue={comparison.after.high}
          diff={highDiff}
        />
        </>}
      </div>

      {hasSharedPages && <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <div className="rounded-[18px] border border-border bg-card p-5">
          <div className="flex items-center justify-between border-b border-border pb-3">
            <h3 className="font-medium text-severity-minor-text">Resolved ({resolvedIssues.length})</h3>
          </div>
          <div className="mt-3 flex max-h-[400px] flex-col gap-3 overflow-y-auto pr-2">
            {resolvedIssues.length === 0 ? (
              <p className="text-xs text-muted-foreground">No issues resolved.</p>
            ) : (
              resolvedIssues.map((i, idx) => (
                <IssueCard key={idx} issue={i} />
              ))
            )}
          </div>
        </div>

        <div className="rounded-[18px] border border-border bg-card p-5">
          <div className="flex items-center justify-between border-b border-border pb-3">
            <h3 className="font-medium text-severity-critical-text">New Issues ({newIssues.length})</h3>
          </div>
          <div className="mt-3 flex max-h-[400px] flex-col gap-3 overflow-y-auto pr-2">
            {newIssues.length === 0 ? (
              <p className="text-xs text-muted-foreground">No new issues introduced.</p>
            ) : (
              newIssues.map((i, idx) => (
                <IssueCard key={idx} issue={i} />
              ))
            )}
          </div>
        </div>

        <div className="rounded-[18px] border border-border bg-card p-5">
          <div className="flex items-center justify-between border-b border-border pb-3">
            <h3 className="font-medium text-muted-foreground">Persistent ({persistentIssues.length})</h3>
          </div>
          <div className="mt-3 flex max-h-[400px] flex-col gap-3 overflow-y-auto pr-2">
            {persistentIssues.length === 0 ? (
              <p className="text-xs text-muted-foreground">No persistent issues.</p>
            ) : (
              persistentIssues.map((i, idx) => (
                <IssueCard key={idx} issue={i} />
              ))
            )}
          </div>
        </div>
      </div>}

      {onlyInOlder.length > 0 && (
        <UncheckedPagesCard
          title="Not checked this time"
          description="The newer scan did not check these pages, so their problems may still be there."
          pages={onlyInOlder}
          countSuffix="in the older scan"
        />
      )}
      {onlyInNewer.length > 0 && (
        <UncheckedPagesCard title="Checked only in the newer scan" pages={onlyInNewer} countSuffix="found" />
      )}
    </div>
  )
}

function UncheckedPagesCard({ title, description, pages, countSuffix }: { title: string, description?: string, pages: UncheckedPage[], countSuffix: string }) {
  return (
    <div className="rounded-[18px] border border-border bg-card p-5">
      <h3 className="font-medium text-foreground">{title} ({pages.length})</h3>
      {description && <p className="mt-1 text-xs text-muted-foreground">{description}</p>}
      <ul className="mt-3 flex max-h-[400px] flex-col gap-2 overflow-y-auto pr-2">
        {pages.map(({ url, issueCount }) => (
          <li key={url} className="rounded-[10px] border border-border/50 bg-muted/30 p-2.5">
            <p className="break-all text-sm text-foreground">{url}</p>
            <p className="mt-1 text-xs text-muted-foreground">
              {issueCount} {issueCount === 1 ? "problem" : "problems"} {countSuffix}
            </p>
          </li>
        ))}
      </ul>
    </div>
  )
}

function DiffCard({ title, oldValue, newValue, diff, invertColors = false, notComparableReason }: { title: string, oldValue: number | null, newValue: number | null, diff: number, invertColors?: boolean, notComparableReason?: string }) {
  if (notComparableReason) {
    return (
      <div className="rounded-[18px] border border-border bg-card p-5">
        <h3 className="text-sm font-medium text-muted-foreground">{title}</h3>
        <div className="mt-2 text-sm font-semibold text-foreground">Not comparable</div>
        <p className="mt-1 text-xs text-muted-foreground">{notComparableReason}</p>
      </div>
    )
  }

  if (oldValue == null || newValue == null) {
    return (
      <div className="rounded-[18px] border border-border bg-card p-5">
        <h3 className="text-sm font-medium text-muted-foreground">{title}</h3>
        <div className="mt-2 text-sm text-muted-foreground">Not available</div>
      </div>
    )
  }

  const isPositive = diff > 0
  const isZero = diff === 0

  const colorClass = isZero
    ? "text-muted-foreground bg-muted"
    : (isPositive && !invertColors) || (!isPositive && invertColors)
    ? "text-severity-critical-text bg-[var(--severity-critical-bg)]"
    : "text-severity-minor-text bg-[var(--severity-minor-bg)]"

  return (
    <div className="rounded-[18px] border border-border bg-card p-5">
      <h3 className="text-sm font-medium text-muted-foreground">{title}</h3>
      <div className="mt-2 flex items-baseline gap-3">
        <span className="text-2xl font-semibold tracking-tight">{newValue}</span>
        <div className="flex items-center gap-1.5 text-sm text-muted-foreground">
          <span className="line-through opacity-70">{oldValue}</span>
          <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" className="size-3 opacity-50">
            <path d="M4 8h8M8 4l4 4-4 4" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
          <span className={cn("rounded px-1.5 py-0.5 text-xs font-semibold", colorClass)}>
            {diff > 0 ? "+" : ""}{diff}
          </span>
        </div>
      </div>
    </div>
  )
}

function IssueCard({ issue }: { issue: SavedScanIssue }) {
  return (
    <div className="flex flex-col gap-1.5 rounded-[10px] border border-border/50 bg-muted/30 p-2.5">
      <div className="flex items-start justify-between gap-2">
        <span className="line-clamp-2 text-sm font-medium text-foreground">{issue.message}</span>
        <Badge variant={issue.severity} className="shrink-0 px-1.5 py-0 text-xs">
          {issue.severity}
        </Badge>
      </div>
      <code className="line-clamp-1 rounded bg-muted px-1 py-0.5 text-xs text-muted-foreground">
        {issue.element}
      </code>
    </div>
  )
}
