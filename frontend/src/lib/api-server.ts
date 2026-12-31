import { API_BASE_URL } from "@/lib/api"

/** Address of the API for the website server. In Docker it differs from the browser's. */
export const AUTH_API_BASE_URL = process.env.AUTH_API_BASE_URL ?? API_BASE_URL

/**
 * Tell the API which visitor a request comes from, so its limit counts attempts
 * per visitor. Vercel sets `x-real-ip` itself and overwrites what a visitor
 * sends. Elsewhere the header could be invented, so it is not used.
 *
 * Only for code that runs on the website server: it uses a secret.
 */
export function visitorHeaders(visitorIp: unknown): Record<string, string> {
  const proxySecret = process.env.OAUTH_PROXY_SECRET
  if (!process.env.VERCEL || !proxySecret || typeof visitorIp !== "string") return {}
  return { "X-Client-IP": visitorIp, "X-OAuth-Proxy-Secret": proxySecret }
}
