"use client"

import Link from "next/link"
import { useEffect, useRef } from "react"

/** Shown after sign-up, in place of the form. */
export function CheckEmailNotice({ email }: { email: string }) {
  const headingRef = useRef<HTMLHeadingElement>(null)

  // The form is gone, so move the keyboard and screen reader to the new text.
  useEffect(() => headingRef.current?.focus(), [])

  return (
    <section>
      <h1
        ref={headingRef}
        tabIndex={-1}
        className="text-[30px] font-semibold leading-tight tracking-[-0.035em] text-foreground outline-none"
      >
        Check your email
      </h1>
      <p className="mt-3 text-sm leading-6 text-muted-foreground">
        We sent a link to{" "}
        <strong className="break-words font-semibold text-foreground">{email}</strong>.
        Open it and enter your password to finish your account. The link works
        for 24 hours.
      </p>
      <p className="mt-3 text-sm leading-6 text-muted-foreground">
        No email? Look in your spam folder first. If it is not there,{" "}
        <Link
          href="/login"
          className="rounded-sm font-semibold text-brand-700 underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-4"
        >
          log in
        </Link>{" "}
        and we will send a new link.
      </p>
    </section>
  )
}
