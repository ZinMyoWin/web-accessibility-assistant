"use client"

import { useEffect, useMemo, useState } from "react"
import { useAuth } from "@/lib/contexts/AuthContext"
import {
  fetchSavedScan,
  fetchSavedScans,
  mapSavedScanToIssueList,
  type IssueListItem,
  type SavedScanDetail,
  type SavedScanListItem,
} from "@/lib/saved-scans"

const SEVERITY_ORDER: Record<IssueListItem["severity"], number> = {
  high: 0,
  medium: 1,
  low: 2,
}

export function useSavedScanIssues(requestedScanId: string | null) {
  const { token } = useAuth()

  const [scans, setScans] = useState<SavedScanListItem[]>([])
  const [activeScanId, setActiveScanId] = useState<string | null>(requestedScanId)
  const [activeScan, setActiveScan] = useState<SavedScanDetail | null>(null)
  const [selectedIssueId, setSelectedIssueId] = useState<string | null>(null)
  const [pageFilter, setPageFilter] = useState("all")
  const [severityFilter, setSeverityFilter] = useState("all")
  const [categoryFilter, setCategoryFilter] = useState("all")
  const [searchQuery, setSearchQuery] = useState("")
  const [sortBy, setSortBy] = useState<"severity" | "frequency" | "category">(
    "severity"
  )
  const [loadingScans, setLoadingScans] = useState(true)
  const [loadingIssues, setLoadingIssues] = useState(false)
  const [listError, setListError] = useState("")
  const [detailError, setDetailError] = useState("")

  useEffect(() => {
    setActiveScanId(requestedScanId)
  }, [requestedScanId])

  useEffect(() => {
    let cancelled = false

    async function loadSavedScans() {
      if (!token) {
        setLoadingScans(false)
        return
      }
      const authToken = token

      setLoadingScans(true)
      setListError("")

      try {
        const response = await fetchSavedScans(authToken, { limit: 50, offset: 0 })

        if (cancelled) {
          return
        }

        setScans(response.items)

        const defaultScanId =
          requestedScanId ?? response.items[0]?.id ?? null

        setActiveScanId(defaultScanId)
      } catch (loadError) {
        if (cancelled) {
          return
        }

        setListError(
          loadError instanceof Error
            ? loadError.message
            : "Failed to load saved scans."
        )
        setScans([])
        setActiveScanId(requestedScanId)
      } finally {
        if (!cancelled) {
          setLoadingScans(false)
        }
      }
    }

    void loadSavedScans()

    return () => {
      cancelled = true
    }
  }, [requestedScanId, token])

  useEffect(() => {
    if (!activeScanId || !token) {
      setActiveScan(null)
      setDetailError("")
      setLoadingIssues(false)
      return
    }

    const scanId = activeScanId
    const authToken = token
    let cancelled = false

    async function loadSavedScan() {
      setActiveScan(null)
      setLoadingIssues(true)
      setDetailError("")

      try {
        const response = await fetchSavedScan(scanId, authToken)

        if (cancelled) {
          return
        }

        setActiveScan(response)
      } catch (loadError) {
        if (cancelled) {
          return
        }

        setActiveScan(null)
        setDetailError(
          loadError instanceof Error
            ? loadError.message
            : "Failed to load saved scan."
        )
      } finally {
        if (!cancelled) {
          setLoadingIssues(false)
        }
      }
    }

    void loadSavedScan()

    return () => {
      cancelled = true
    }
  }, [activeScanId, token])

  const issues = useMemo(() => {
    return activeScan ? mapSavedScanToIssueList(activeScan) : []
  }, [activeScan])

  const categories = useMemo(() => {
    return Array.from(new Set(issues.map((issue) => issue.category))).sort()
  }, [issues])

  const pageOptions = useMemo(() => {
    const issueCountByPage = new Map<string, number>()

    issues.forEach((issue) => {
      issueCountByPage.set(issue.pageUrl, (issueCountByPage.get(issue.pageUrl) ?? 0) + 1)
    })

    const scannedPageUrls = activeScan?.scanned_page_urls ?? []
    const issuePageUrls = issues.map((issue) => issue.pageUrl)

    return uniqueUrls([...scannedPageUrls, ...issuePageUrls]).map((url) => ({
      url,
      label: formatPageOption(url),
      issueCount: issueCountByPage.get(url) ?? 0,
    }))
  }, [activeScan?.scanned_page_urls, issues])

  const filteredIssues = useMemo(() => {
    const result = [...issues]

    const normalizedSearch = searchQuery.trim().toLowerCase()

    const visibleIssues = result.filter((issue) => {
      const matchesPage = pageFilter === "all" || issue.pageUrl === pageFilter
      const matchesSeverity =
        severityFilter === "all" || issue.severity === severityFilter
      const matchesCategory =
        categoryFilter === "all" || issue.category === categoryFilter
      const matchesSearch =
        !normalizedSearch ||
        issue.title.toLowerCase().includes(normalizedSearch) ||
        issue.category.toLowerCase().includes(normalizedSearch) ||
        issue.selector.toLowerCase().includes(normalizedSearch) ||
        issue.wcag.toLowerCase().includes(normalizedSearch)

      return matchesPage && matchesSeverity && matchesCategory && matchesSearch
    })

    if (sortBy === "severity") {
      visibleIssues.sort(
        (a, b) => SEVERITY_ORDER[a.severity] - SEVERITY_ORDER[b.severity]
      )
    } else if (sortBy === "frequency") {
      visibleIssues.sort((a, b) => b.affectedPageCount - a.affectedPageCount)
    } else {
      visibleIssues.sort((a, b) => a.category.localeCompare(b.category))
    }

    return visibleIssues
  }, [categoryFilter, issues, pageFilter, searchQuery, severityFilter, sortBy])

  useEffect(() => {
    setPageFilter("all")
  }, [activeScanId])

  useEffect(() => {
    if (
      pageFilter !== "all" &&
      !pageOptions.some((page) => page.url === pageFilter)
    ) {
      setPageFilter("all")
    }
  }, [pageFilter, pageOptions])

  useEffect(() => {
    setSelectedIssueId((current) => {
      if (filteredIssues.length === 0) {
        return null
      }
      if (current && filteredIssues.some((issue) => issue.id === current)) {
        return current
      }
      return filteredIssues[0]?.id ?? null
    })
  }, [filteredIssues])

  const counts = useMemo(() => {
    return filteredIssues.reduce(
      (summary, issue) => {
        summary[issue.severity] += 1
        return summary
      },
      { high: 0, medium: 0, low: 0 }
    )
  }, [filteredIssues])

  const selectedIssue =
    selectedIssueId !== null
      ? filteredIssues.find((issue) => issue.id === selectedIssueId) ?? null
      : null

  const scanOptions = activeScan && activeScan.id === activeScanId && !scans.some((scan) => scan.id === activeScan.id)
    ? [activeScan, ...scans] : scans
  const activeScanSummary = scanOptions.find((scan) => scan.id === activeScanId) ?? null
  const headerSubtitle = activeScanSummary
    ? `${activeScanSummary.url} | ${formatScanTimestamp(activeScanSummary.started_at)}`
    : "Select a saved scan to inspect its issues."

  return {
    scans: scanOptions,
    activeScanId,
    setActiveScanId,
    selectedIssueId,
    setSelectedIssueId,
    pageFilter,
    setPageFilter,
    severityFilter,
    setSeverityFilter,
    categoryFilter,
    setCategoryFilter,
    searchQuery,
    setSearchQuery,
    sortBy,
    setSortBy,
    loadingScans,
    loadingIssues,
    error: detailError || (activeScan ? "" : listError),
    categories,
    pageOptions,
    filteredIssues,
    counts,
    selectedIssue,
    headerSubtitle,
  }
}


function formatScanTimestamp(iso: string): string {
  const date = new Date(iso)
  return date.toLocaleString("en-GB", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  })
}

export function formatScanOption(scan: SavedScanListItem): string {
  return `${scan.url} | ${formatScanTimestamp(scan.started_at)}`
}

function uniqueUrls(urls: string[]): string[] {
  return Array.from(new Set(urls.filter(Boolean)))
}

function formatPageOption(url: string): string {
  try {
    const parsed = new URL(url)
    const path = `${parsed.pathname}${parsed.search}` || "/"
    return path === "/" ? parsed.host : path
  } catch {
    return url
  }
}
