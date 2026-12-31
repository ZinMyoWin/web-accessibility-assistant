import { AUTH_API_BASE_URL, visitorHeaders } from "@/lib/api-server"
import { authErrorMessage } from "@/lib/auth-errors"

const ACTIONS = ["signup", "forgot-password", "reset-password"]

/**
 * Pass an account form on to the API.
 *
 * The browser could call the API itself, but then the API may see the same
 * address for every visitor, and one person could use up the limit of all.
 * The website server knows the visitor's address and can prove who it is.
 */
export async function POST(request: Request, { params }: { params: Promise<{ action: string }> }) {
  const { action } = await params
  if (!ACTIONS.includes(action)) {
    return Response.json({ detail: "Not found." }, { status: 404 })
  }

  try {
    const response = await fetch(`${AUTH_API_BASE_URL}/auth/${action}`, {
      method: "POST",
      headers: { "Content-Type": "application/json", ...visitorHeaders(request.headers.get("x-real-ip")) },
      body: await request.text(),
    })
    return new Response(await response.text(), {
      status: response.status,
      headers: { "Content-Type": "application/json" },
    })
  } catch {
    return Response.json({ detail: authErrorMessage("unavailable", "") }, { status: 503 })
  }
}
