"use client"

import { useCallback, useEffect, useRef, useState } from "react"
import { Link2 } from "lucide-react"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog"
import { SectionCard } from "./SectionCard"

const messages: Record<string, string> = {
  failed: "Couldn’t link your Auth0 account. Try again with the account you use for the ChatGPT connection.",
  session: "Sign in to AccessAudit again before linking your Auth0 account.",
  unavailable: "Auth0 linking is unavailable on this deployment.",
}

export function Auth0LinkSection() {
  const [linkStatus, setLinkStatus] = useState<"checking" | "linked" | "unlinked" | "unknown">("checking")
  const [callbackMessage, setCallbackMessage] = useState("")
  const [unlinkFailed, setUnlinkFailed] = useState(false)
  const currentCheck = useRef<AbortController | null>(null)

  const checkLink = useCallback(async () => {
    currentCheck.current?.abort()
    const controller = new AbortController()
    currentCheck.current = controller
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
  }, [])

  async function unlink() {
    setUnlinkFailed(false)
    try {
      const response = await fetch("/api/mcp/link", { method: "DELETE", cache: "no-store" })
      if (!response.ok) throw new Error("Unlink failed")
      setCallbackMessage("Auth0 account unlinked. ChatGPT can no longer read your scans.")
      setLinkStatus("unlinked")
    } catch {
      setUnlinkFailed(true)
    }
  }

  useEffect(() => {
    const status = new URLSearchParams(window.location.search).get("mcpLink")
    if (status && (status === "linked" || Object.hasOwn(messages, status))) {
      if (status !== "linked") setCallbackMessage(messages[status])
      document.getElementById("sec-mcp")?.scrollIntoView()
    }

    function onPageShow(event: PageTransitionEvent) {
      if (event.persisted) void checkLink()
    }
    void checkLink()
    window.addEventListener("pageshow", onPageShow)
    return () => {
      currentCheck.current?.abort()
      window.removeEventListener("pageshow", onPageShow)
    }
  }, [checkLink])

  const message = {
    checking: "Checking your Auth0 connection…",
    linked: unlinkFailed
      ? "Couldn’t unlink your Auth0 account. Try again."
      : "You can use your saved scans in ChatGPT.",
    unlinked: callbackMessage,
    unknown: callbackMessage || "Couldn’t check your Auth0 connection. The server may be starting up.",
  }[linkStatus]

  return (
    <SectionCard
      id="sec-mcp"
      title="ChatGPT connection"
      subtitle="Give your Auth0 account access to your saved AccessAudit scans in ChatGPT."
      iconClass="bg-muted text-muted-foreground"
      icon={<Link2 aria-hidden="true" className="size-5" />}
    >
      <div className="flex flex-wrap items-center gap-3">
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
        {linkStatus === "unknown" && (
          <Button variant="outline" onClick={() => void checkLink()}>Try again</Button>
        )}
        {linkStatus === "linked" && (
          <Dialog>
            <DialogTrigger asChild>
              <Button variant="outline">Unlink</Button>
            </DialogTrigger>
            <DialogContent>
              <DialogHeader>
                <DialogTitle>Unlink your Auth0 account?</DialogTitle>
                <DialogDescription>
                  ChatGPT will no longer be able to read your saved scans. You can link the account again later.
                </DialogDescription>
              </DialogHeader>
              <DialogFooter>
                <DialogClose asChild>
                  <Button variant="outline" size="sm">Cancel</Button>
                </DialogClose>
                <DialogClose asChild>
                  <Button variant="destructive" size="sm" onClick={() => void unlink()}>Yes, unlink</Button>
                </DialogClose>
              </DialogFooter>
            </DialogContent>
          </Dialog>
        )}
      </div>
      <p role="status" className={message ? "text-sm text-foreground" : "sr-only"}>
        {message}
      </p>
    </SectionCard>
  )
}
