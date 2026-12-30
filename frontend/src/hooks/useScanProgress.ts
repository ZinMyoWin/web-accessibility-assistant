"use client"

import { useEffect, useRef, useState } from "react"
import type { ProgressState } from "@/components/home/types"

export function useScanProgress() {
  const [progress, setProgress] = useState(0)
  const [progressText, setProgressText] = useState(
    "Ready to scan - enter a URL above"
  )
  const [progressState, setProgressState] = useState<ProgressState>("idle")

  const progressRef = useRef<ReturnType<typeof setInterval> | null>(null)

  useEffect(() => {
    return () => {
      if (progressRef.current) {
        clearInterval(progressRef.current)
      }
    }
  }, [])

  function beginProgress(mode: "single" | "multi") {
    setProgress(0)
    setProgressState("active")
    setProgressText(
      mode === "multi" ? "Starting multi-page crawl..." : "Connecting to page..."
    )

    let currentProgress = 0
    progressRef.current = setInterval(() => {
      currentProgress += Math.random() * 12 + 3
      if (currentProgress > 92) {
        currentProgress = 92
      }

      setProgress(currentProgress)

      if (currentProgress < 25) {
        setProgressText("Rendering page JavaScript...")
      } else if (currentProgress < 50) {
        setProgressText(
          mode === "multi"
            ? "Discovering linked pages from rendered content..."
            : "Running checks against rendered content..."
        )
      } else if (currentProgress < 75) {
        setProgressText(
          mode === "multi"
            ? "Running axe-core across crawled pages..."
            : "Injecting axe-core engine..."
        )
      } else {
        setProgressText(
          mode === "multi"
            ? "Saving full multi-page results..."
            : "Capturing screenshots..."
        )
      }
    }, 600)
  }

  function stopProgress() {
    if (progressRef.current) {
      clearInterval(progressRef.current)
      progressRef.current = null
    }
  }

  return {
    progress,
    setProgress,
    progressText,
    setProgressText,
    progressState,
    setProgressState,
    beginProgress,
    stopProgress,
  }
}
