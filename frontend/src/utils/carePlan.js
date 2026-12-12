// Keep the current plan separate from older suggestions. Server decisions take
// precedence over the initial draft even when the same card appears twice.
export function partitionActions(proposals, records) {
  const latest = new Map(records.map(a => [a.id, a]));
  const ids = new Set(proposals.map(a => a.id));
  return {
    current: [...new Map(proposals.map(a => [a.id, latest.get(a.id) || a])).values()],
    waiting: records.filter(a => !ids.has(a.id) && a.status === "pending"),
    history: records.filter(a => !ids.has(a.id) && a.status !== "pending")
      .sort((a, b) => (b.decided_at || "").localeCompare(a.decided_at || "")),
  };
}

export function statusLabel(a) {
  if (a.status === "pending") return "Needs your OK";
  if (a.status === "declined") return "Declined";
  if (a.status !== "done") return "Not completed";
  return ({
    shared: "Waiting for doctor", acknowledged: "Acknowledged", cancelled: "Cancelled",
    open: "Waiting for review", resolved: "Reviewed", delivered: "Delivered in app",
    saved: "Saved", scheduled: "Scheduled", completed: "Completed", unverified: "Unable to verify",
  })[a.tracking] || "Done";
}
