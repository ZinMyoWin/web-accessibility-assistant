"use client"

import Link from "next/link"
import { useRouter, useSearchParams } from "next/navigation"
import { Suspense, useState, type FormEvent } from "react"
import { ArrowRight, Loader2 } from "lucide-react"
import { AuthAlert } from "@/components/auth/AuthAlert"
import { PasswordField } from "@/components/auth/PasswordField"
import { Button } from "@/components/ui/button"
import { useAuth } from "@/lib/contexts/AuthContext"

const LINK_STYLE =
  "rounded-sm font-semibold text-brand-700 underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-4"

/**
 * The page behind the link in the confirmation email.
 *
 * It asks for the password, because opening the link only proves that you can
 * read the inbox. The password proves that you also made the account.
 */
function VerifyEmailForm() {
  const router = useRouter()
  const { confirmEmail } = useAuth()
  const token = useSearchParams().get("token") ?? ""
  const [password, setPassword] = useState("")
  const [error, setError] = useState("")
  const [submitting, setSubmitting] = useState(false)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (submitting) return
    if (!password) {
      setError("Enter your password.")
      return
    }

    setSubmitting(true)
    setError("")
    try {
      await confirmEmail(token, password)
      router.replace("/dashboard")
    } catch (caught) {
      setError(
        caught instanceof Error
          ? caught.message
          : "Unable to confirm your email. Please try again."
      )
      setSubmitting(false)
    }
  }

  return (
    <section className="motion-safe:animate-in motion-safe:fade-in-0 motion-safe:slide-in-from-bottom-1">
      <h1 className="text-[30px] font-semibold leading-tight tracking-[-0.035em] text-foreground">
        Confirm your email
      </h1>
      <p className="mt-3 text-sm leading-6 text-muted-foreground">
        Enter the password you chose when you signed up. This shows that the
        account is really yours.
      </p>

      <div className="mt-6">
        {error ? <AuthAlert tone="error">{error}</AuthAlert> : null}
        {token ? (
          <form onSubmit={handleSubmit} noValidate>
            <PasswordField
              label="Password"
              value={password}
              onChange={setPassword}
              autoComplete="current-password"
              placeholder="Enter your password"
              required
              disabled={submitting}
            />
            <Button type="submit" disabled={submitting} className="mt-2 h-12 w-full gap-2">
              {submitting ? (
                <>
                  <Loader2 className="size-4 animate-spin" aria-hidden="true" />
                  Confirming…
                </>
              ) : (
                <>
                  Confirm and log in
                  <ArrowRight className="size-4" aria-hidden="true" />
                </>
              )}
            </Button>
          </form>
        ) : (
          <AuthAlert tone="error">
            This link is not complete. Open the link in the email again, or log
            in to get a new one.
          </AuthAlert>
        )}
      </div>

      <p className="mt-7 text-center text-sm text-muted-foreground">
        <Link href="/login" className={LINK_STYLE}>
          Back to log in
        </Link>
        {" · "}
        <Link href="/forgot-password" className={LINK_STYLE}>
          Forgot password?
        </Link>
      </p>
    </section>
  )
}

export default function VerifyEmailPage() {
  return (
    <Suspense
      fallback={
        <div className="flex justify-center py-10">
          <Loader2
            className="size-5 animate-spin text-muted-foreground"
            aria-hidden="true"
          />
        </div>
      }
    >
      <VerifyEmailForm />
    </Suspense>
  )
}
