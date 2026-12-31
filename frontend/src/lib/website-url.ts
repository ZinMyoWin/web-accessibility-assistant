/**
 * Add https:// when the user left it out.
 * The API only accepts full addresses, but people often type "example.com".
 */
export function normalizeWebsiteUrl(input: string): string {
  const address = input.trim()
  // "http:/example.com" has a typo, but the API can still read it.
  if (/^([a-z][a-z0-9+.-]*:\/\/|https?:)/i.test(address)) {
    return address
  }
  // "//example.com" would otherwise become "https:////example.com".
  return `https://${address.replace(/^\/+/, "")}`
}

/**
 * The same key means the same page. The rules copy `_normalize_url` of the
 * backend crawler, which is why this does not use `new URL`: that changes more.
 */
export function getPageKey(url: string): string {
  const parts = /^([a-z][a-z0-9+.-]*:\/\/[^/?#]*)([^?#]*)(\?[^#]*)?(#.*)?$/i.exec(url.trim())
  if (!parts) {
    return url
  }
  // The #fragment (parts[4]) is left out: it points inside the same page.
  const [, origin, path, query = ""] = parts
  const page = origin.toLowerCase() + (path.replace(/\/+$/, "") || "/")
  return (page + (query === "?" ? "" : query)).replace(/\/+$/, "")
}
