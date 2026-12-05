"use client"

import { useEffect, useState } from "react"
import { Link2 } from "lucide-react"
import { Button } from "@/components/ui/button"
import { SectionCard } from "./SectionCard"

const messages: Record<string, string> = {
  failed: "Couldn’t link your Auth0 account. Try again with the account you use for the ChatGPT connection.",
  session: "Sign in to AccessAudit again before linking your Auth0 account.",
  unavailable: "Auth0 linking is unavailable on this deployment.",
}

export function Auth0LinkSection() {
  const [linkStatus, setLinkStatus] = useState<"checking" | "linked" | "unlinked" | "unknown">("checking")
  const [callbackMessage, setCallbackMessage] = useState("")

  useEffect(() => {
    const status = new URLSearchParams(window.location.search).get("mcpLink")
    if (status && (status === "linked" || Object.hasOwn(messages, status))) {
      if (status !== "linked") setCallbackMessage(messages[status])
      document.getElementById("sec-mcp")?.scrollIntoView()
    }

    let controller: AbortController | undefined
    async function checkLink() {
      controller?.abort()
      controller = new AbortController()
      const { signal } = controller
      setLinkStatus("checking")
      try {
        const response = await fetch("/api/mcp/link", { cache: "no-store", signal })
        if (!response.ok) throw new Error("Link status unavailable")
        const { linked } = await response.json()
        if (typeof linked !== "boolean") throw new Error("Invalid link status")
        if (!signal.aborted) setLinkStatus(linked ? "linked" : "unlinked")
      } catch {
        if (!signal.aborted) setLinkStatus("unknown")
      }
    }
    function onPageShow(event: PageTransitionEvent) {
      if (event.persisted) void checkLink()
    }
    void checkLink()
    window.addEventListener("pageshow", onPageShow)
    return () => {
      controller?.abort()
      window.removeEventListener("pageshow", onPageShow)
    }
  }, [])

  const message = {
    checking: "Checking your Auth0 connection…",
    linked: "You can use your saved scans in ChatGPT.",
    unlinked: callbackMessage,
    unknown: callbackMessage || "Couldn’t check your Auth0 connection. Refresh Preferences to try again.",
  }[linkStatus]

  return (
    <SectionCard
      id="sec-mcp"
      title="ChatGPT connection"
      subtitle="Give your Auth0 account access to your saved AccessAudit scans in ChatGPT."
      iconClass="bg-muted text-muted-foreground"
      icon={<Link2 aria-hidden="true" className="size-5" />}
    >
      <form method="post" action="/api/mcp/link/auth0">
        <Button
          type="submit"
          variant={linkStatus === "linked" ? "secondary" : "default"}
          className={linkStatus === "linked" ? "disabled:opacity-100" : undefined}
          disabled={linkStatus !== "unlinked"}
        >
          {linkStatus === "linked" ? "Auth0 account linked" : "Link Auth0 account"}
        </Button>
      </form>
      <p role="status" className={message ? "text-sm text-foreground" : "sr-only"}>
        {message}
      </p>
    </SectionCard>
  )
}
