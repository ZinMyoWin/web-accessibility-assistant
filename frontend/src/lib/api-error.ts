import { authErrorMessage } from "@/lib/auth-errors"

/** One entry of the list that FastAPI sends when an input is wrong. */
type ApiInputError = {
  loc?: unknown[]
  msg?: string
}

/** A proxy in front of the API sends these when the API cannot answer. */
const UNAVAILABLE_STATUSES = [502, 503, 504]

/** A failed API request. The status lets the caller decide what to do next. */
export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message)
    this.name = "ApiError"
  }
}

/** Turn a failed API response into a sentence that we can show to the user. */
export async function getApiErrorMessage(response: Response, fallback = "Request failed."): Promise<string> {
  try {
    const body = (await response.json()) as { detail?: unknown } | null
    const detail = body?.detail
    const message = Array.isArray(detail) ? describeInputErrors(detail) : detail
    if (typeof message === "string" && message) {
      return message
    }
  } catch {
    // A proxy answers with an HTML page, which is not JSON.
  }

  return UNAVAILABLE_STATUSES.includes(response.status)
    ? authErrorMessage("unavailable", fallback)
    : fallback
}

function describeInputErrors(errors: (ApiInputError | null)[]): string {
  const sentences = errors.map(describeInputError).filter(Boolean)
  // Several entries can give the same sentence, so keep each one only once.
  return [...new Set(sentences)].join(" ")
}

function describeInputError(error: ApiInputError | null): string {
  if (error?.loc?.at(-1) === "url") {
    // The API's own words about addresses are too technical.
    return "Enter a valid website address, for example https://example.com."
  }
  // Pydantic, which checks the API's input, puts "Value error, " before our own messages.
  const message = error?.msg?.replace(/^Value error, /, "")
  if (!message) return ""
  return /[.!?]$/.test(message) ? message : `${message}.`
}
