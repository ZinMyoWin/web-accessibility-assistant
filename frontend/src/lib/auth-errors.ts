/** Codes that the login on the server sends to the login page. */
export type AuthErrorCode = "rate_limited" | "unavailable" | "email_taken"

const MESSAGES: Record<string, string> = {
  rate_limited: "Too many attempts. Wait a minute, then try again.",
  unavailable: "The server is not available right now. It may be starting up. Try again in a minute.",
  email_taken: "An account with this email already exists. Log in instead.",
  AccessDenied: "Google sign-in was not completed. Try again, or use your email and password.",
}

export function authErrorMessage(code: string | null | undefined, fallback: string): string {
  return (code && MESSAGES[code]) || fallback
}
