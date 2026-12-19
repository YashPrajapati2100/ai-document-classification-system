const META: Record<string, { text: string; tone: string }> = {
  auto: { text: "Classified automatically", tone: "accept" },
  review: { text: "Needs a person", tone: "review" },
  unknown: { text: "Unknown", tone: "review" },
  reviewed: { text: "Decided by a person", tone: "neutral" },
  queued: { text: "Queued", tone: "neutral" },
  processing: { text: "Processing", tone: "neutral" },
  failed: { text: "Failed", tone: "fail" },
  duplicate: { text: "Duplicate", tone: "neutral" },
};

export function StatusBadge({ status }: { status: string }) {
  const meta = META[status] ?? { text: status, tone: "neutral" };
  return <span className={`status status-${meta.tone}`}>{meta.text}</span>;
}
