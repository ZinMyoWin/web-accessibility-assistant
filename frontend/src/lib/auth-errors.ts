/** Codes that the login on the server sends to the login page. */
export type AuthErrorCode = "rate_limited" | "unavailable" | "email_unconfirmed" | "link_invalid" | "session_ended"

const MESSAGES: Record<string, string> = {
  rate_limited: "Too many attempts. Wait a minute, then try again.",
  unavailable: "The server is not available right now. It may be starting up. Try again in a minute.",
  email_unconfirmed: "Confirm your email first. Open the link that we emailed to you. If you cannot find it, look in your spam folder.",
  link_invalid: "This link does not work anymore. If you already confirmed your email, log in. If not, log in to get a new link.",
  session_ended: "Your login has ended. Log in again to continue.",
  AccessDenied: "Google sign-in was not completed. Try again, or use your email and password.",
}

export function authErrorMessage(code: string | null | undefined, fallback: string): string {
  return (code && MESSAGES[code]) || fallback
}
