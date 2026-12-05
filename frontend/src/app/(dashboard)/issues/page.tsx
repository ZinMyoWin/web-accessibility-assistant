"use client"

import { Suspense } from "react"
import { useRouter, useSearchParams } from "next/navigation"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Button } from "@/components/ui/button"
import { IssueCountBar } from "@/components/issues/IssueCountBar"
import { IssueDetailPanel } from "@/components/issues/IssueDetailPanel"
import { IssueFilterBar } from "@/components/issues/IssueFilterBar"
import { IssueList } from "@/components/issues/IssueList"
import { useSavedScanIssues, formatScanOption } from "@/hooks/useSavedScanIssues"

export default function IssuesPage() {
  return (
    <Suspense fallback={<div>Loading...</div>}>
      <IssuesPageContent />
    </Suspense>
  )
}

function IssuesPageContent() {
  const router = useRouter()
  const searchParams = useSearchParams()
  const requestedScanId = searchParams.get("scanId")
  const {
    scans, activeScanId, setActiveScanId, selectedIssueId, setSelectedIssueId,
    pageFilter, setPageFilter, severityFilter, setSeverityFilter, categoryFilter,
    setCategoryFilter, searchQuery, setSearchQuery, sortBy, setSortBy,
    loadingScans, loadingIssues, error, categories, pageOptions, filteredIssues,
    counts, selectedIssue, headerSubtitle,
  } = useSavedScanIssues(requestedScanId)

  return (
    <div className="mx-auto flex max-w-[1500px] flex-col gap-6 px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
      <header className="flex flex-col justify-between gap-5 xl:flex-row xl:items-end">
        <div className="min-w-0">
          <h1 className="text-[28px] font-bold tracking-tight sm:text-[32px]">Issues</h1>
          <p className="mt-2 break-all text-sm leading-relaxed text-muted-foreground">{headerSubtitle}</p>
        </div>
        <div className="flex shrink-0 flex-wrap items-center gap-3">
          <Select
            value={activeScanId ?? ""}
            onValueChange={(value) => {
              setActiveScanId(value)
              router.push(`/issues?scanId=${value}`)
            }}
            disabled={loadingScans || scans.length === 0}
          >
            <SelectTrigger
              size="sm"
              aria-label="Saved scan"
              className="h-11 w-full min-w-0 border bg-card text-sm shadow-none sm:w-[270px]"
            >
              <SelectValue placeholder="Select a scan" />
            </SelectTrigger>
            <SelectContent>
              {scans.map((scan) => (
                <SelectItem key={scan.id} value={scan.id}>
                  {formatScanOption(scan)}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Button
            variant="default"
            size="sm"
            className="h-11 gap-2 text-sm"
            disabled={!activeScanId}
            onClick={() => activeScanId && router.push(`/reports?scanId=${activeScanId}`)}
          >
            View Report
          </Button>
        </div>
      </header>

      <div className="grid min-h-[620px] grid-cols-1 overflow-hidden rounded-2xl border border-border bg-card lg:h-[calc(100dvh-220px)] lg:grid-cols-[minmax(0,1fr)_360px] xl:grid-cols-[minmax(0,1fr)_400px]">
        <div className="flex min-h-0 min-w-0 flex-col overflow-hidden lg:border-r lg:border-border">
          <IssueFilterBar
            searchQuery={searchQuery}
            onSearchChange={setSearchQuery}
            pageFilter={pageFilter}
            onPageChange={setPageFilter}
            pageOptions={pageOptions}
            severityFilter={severityFilter}
            onSeverityChange={setSeverityFilter}
            categoryFilter={categoryFilter}
            onCategoryChange={setCategoryFilter}
            categories={categories}
            sortBy={sortBy}
            onSortChange={setSortBy}
          />

          <IssueCountBar total={filteredIssues.length} counts={counts} />

          {error ? (
            <div role="alert" className="m-4 rounded-xl border border-red-600/20 bg-[var(--high-bg)] px-4 py-4 text-sm text-[var(--high-text)]">
              {error}
            </div>
          ) : loadingScans || loadingIssues ? (
            <div className="flex flex-1 items-center justify-center p-6 text-sm text-muted-foreground">
              Loading saved issues...
            </div>
          ) : (
            <IssueList
              issues={filteredIssues}
              selectedId={selectedIssueId}
              onSelect={setSelectedIssueId}
              emptyMessage={
                pageFilter === "all"
                  ? "No issues match your filters."
                  : "No issues found for this scanned page."
              }
            />
          )}
        </div>

        <div className="hidden min-h-0 bg-background/35 lg:flex lg:flex-col lg:overflow-hidden">
          <IssueDetailPanel issue={selectedIssue} />
        </div>
      </div>
    </div>
  )
}
