"use client"

import { useState } from "react"

interface IssueScreenshotProps {
  src: string | null | undefined
  alt: string
}

/**
 * Picture of the one element an issue is about.
 *
 * The picture can be as small as one button, so it keeps its real size. Making
 * it as wide as the panel would only make it blurry.
 */
export function IssueScreenshot({ src, alt }: IssueScreenshotProps) {
  const [failed, setFailed] = useState(false)

  if (!src || failed) {
    return (
      <p className="rounded-lg border border-border bg-background p-3 text-xs leading-relaxed text-muted-foreground">
        {src
          ? "The screenshot could not be loaded."
          : "No screenshot. The element may be hidden, the issue may be about the whole page, or the page has more issues than the screenshot limit."}
      </p>
    )
  }

  return (
    <div className="flex justify-center overflow-hidden rounded-lg border border-border bg-muted p-4">
      <img
        className="block h-auto max-h-[300px] w-auto max-w-full object-contain"
        src={src}
        alt={alt}
        onError={() => setFailed(true)}
      />
    </div>
  )
}
