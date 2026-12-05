"use client"

import { useEffect, useState } from "react"
import { Link2 } from "lucide-react"
import { Button } from "@/components/ui/button"
import { SectionCard } from "./SectionCard"

const messages: Record<string, string> = {
  linked: "Auth0 account linked. You can now use your saved scans in ChatGPT.",
  failed: "Couldn’t link your Auth0 account. Try again with the account you use for the ChatGPT connection.",
  session: "Sign in to AccessAudit again before linking your Auth0 account.",
  unavailable: "Auth0 linking is unavailable on this deployment.",
}

export function Auth0LinkSection() {
  const [message, setMessage] = useState("")

  useEffect(() => {
    const status = new URLSearchParams(window.location.search).get("mcpLink")
    if (status && Object.hasOwn(messages, status)) {
      setMessage(messages[status])
      document.getElementById("sec-mcp")?.scrollIntoView()
    }
  }, [])

  return (
    <SectionCard
      id="sec-mcp"
      title="ChatGPT connection"
      subtitle="Give your Auth0 account access to your saved AccessAudit scans in ChatGPT."
      iconClass="bg-muted text-muted-foreground"
      icon={<Link2 aria-hidden="true" className="size-5" />}
    >
      <form method="post" action="/api/mcp/link/auth0">
        <Button type="submit">Link Auth0 account</Button>
      </form>
      <p role="status" className={message ? "text-sm text-foreground" : "sr-only"}>
        {message}
      </p>
    </SectionCard>
  )
}
