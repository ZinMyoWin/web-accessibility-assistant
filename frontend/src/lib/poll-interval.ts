// Most single-page scans end within a few seconds, so ask often at first. A long
// crawl does not need that, so later checks are further apart.
const POLL_INTERVALS_MS = [500, 500, 750, 1000, 1000, 1500]
const LONG_SCAN_POLL_INTERVAL_MS = 2000

export function getPollInterval(completedPolls: number): number {
  return POLL_INTERVALS_MS[completedPolls] ?? LONG_SCAN_POLL_INTERVAL_MS
}
