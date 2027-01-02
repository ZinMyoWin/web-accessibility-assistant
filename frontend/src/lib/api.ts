export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000"

type SessionEndedListener = (token: string) => void

const sessionEndedListeners = new Set<SessionEndedListener>()

/** Tells you when the API does not accept a login anymore. Returns a function that stops it. */
export function onSessionEnded(listener: SessionEndedListener): () => void {
  sessionEndedListeners.add(listener)
  return () => {
    sessionEndedListeners.delete(listener)
  }
}

/**
 * Send a request to the API as the logged-in user.
 *
 * The website and the API each have their own session. The API can end its
 * session first, for example after a password reset. Every request goes through
 * here, so that AuthContext hears about it, whichever page sent the request.
 */
export async function apiFetch(
  path: string,
  token: string,
  init: Omit<RequestInit, "headers"> & { headers?: Record<string, string> } = {}
): Promise<Response> {
  const response = await fetch(new URL(path, API_BASE_URL).toString(), {
    ...init,
    headers: authHeaders(token, init.headers),
  })
  if (response.status === 401) {
    sessionEndedListeners.forEach((listener) => listener(token))
  }
  return response
}

function authHeaders(
  token: string,
  headers: Record<string, string> = {}
): Record<string, string> {
  return {
    ...headers,
    Authorization: `Bearer ${token}`,
  }
}
