import type { SavedScanListItem } from "@/lib/saved-scans"

export function scanStatusLabel(
  scan: Pick<SavedScanListItem, "status" | "worker_attempts" | "cancel_requested_at">
): string {
  switch (scan.status) {
    case "queued":
      return scan.worker_attempts > 0 ? "Waiting to retry" : "Queued"
    case "running":
      if (scan.cancel_requested_at) return "Cancelling"
      return scan.worker_attempts > 1 ? "Retrying" : "Running"
    case "error":
      return "Failed"
    case "cancelled":
      return "Cancelled"
    case "complete":
      return "Complete"
  }
}
