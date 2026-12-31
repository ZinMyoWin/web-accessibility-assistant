import { API_BASE_URL } from "@/lib/api"
import { authErrorMessage } from "@/lib/auth-errors"

export type AuthUser = {
  id: string
  name: string
  email: string
  created_at: string
}

export type AuthResponse = {
  token: string
  user: AuthUser
}

type ApiErrorBody = {
  detail?: string
}

/** Create an account. The user logs in after opening the link in the email. */
export async function signup(payload: {
  name: string
  email: string
  password: string
}): Promise<string> {
  return postForMessage("signup", payload)
}

export async function fetchCurrentUser(token: string): Promise<AuthUser> {
  const response = await fetch(`${API_BASE_URL}/auth/me`, {
    headers: {
      Authorization: `Bearer ${token}`,
    },
    cache: "no-store",
  })

  if (!response.ok) {
    throw new Error(await getApiErrorMessage(response))
  }

  return (await response.json()) as AuthUser
}

export async function requestPasswordReset(email: string): Promise<string> {
  return postForMessage("forgot-password", { email })
}

export async function resetPassword(
  token: string,
  password: string
): Promise<string> {
  return postForMessage("reset-password", { token, password })
}

export async function logout(token: string): Promise<void> {
  await fetch(`${API_BASE_URL}/auth/logout`, {
    method: "POST",
    signal: AbortSignal.timeout(5000),
    headers: {
      Authorization: `Bearer ${token}`,
    },
  })
}

/** Goes through our website server, see app/api/account/[action]/route.ts. */
async function postForMessage(
  action: "signup" | "forgot-password" | "reset-password",
  payload: Record<string, string>
): Promise<string> {
  const response = await fetch(`/api/account/${action}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  }).catch(() => {
    throw new Error(authErrorMessage("unavailable", ""))
  })

  if (!response.ok) {
    throw new Error(await getApiErrorMessage(response))
  }

  const data = (await response.json()) as { message: string }
  return data.message
}

async function getApiErrorMessage(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as ApiErrorBody
    return body.detail || "Request failed."
  } catch {
    return "Request failed."
  }
}
