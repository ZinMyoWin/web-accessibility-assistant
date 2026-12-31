/**
 * Add https:// when the user left it out.
 * The API only accepts full addresses, but people often type "example.com".
 */
export function normalizeWebsiteUrl(input: string): string {
  const address = input.trim()
  if (/^[a-z][a-z0-9+.-]*:\/\//i.test(address)) {
    return address
  }
  // "//example.com" would otherwise become "https:////example.com".
  return `https://${address.replace(/^\/+/, "")}`
}
