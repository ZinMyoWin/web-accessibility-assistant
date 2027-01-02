const DEFAULT_PATH = "/dashboard"

/**
 * Turn the `callbackUrl` of a login link into a page of this website.
 *
 * The value comes from the address bar, so anybody can write it. Without this
 * check, a link to our real login page could end on a copy of our website that
 * asks for the password again.
 */
export function getSafeCallbackPath(value: string | null, origin: string): string {
  if (!value) return DEFAULT_PATH
  try {
    // The browser's own rules decide where the address leads, not our guess.
    const url = new URL(value, origin)
    if (url.origin !== origin || url.pathname.startsWith("//")) return DEFAULT_PATH
    return `${url.pathname}${url.search}${url.hash}`
  } catch {
    return DEFAULT_PATH
  }
}
