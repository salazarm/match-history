import { memo, useEffect, useState } from "react";
import { useUiStore } from "../app/store";

function elapsedLabel(seconds: number) {
  const whole = Math.max(0, Math.floor(seconds));
  return whole < 60
    ? `${whole}s`
    : `${Math.floor(whole / 60)}m ${String(whole % 60).padStart(2, "0")}s`;
}
export const ProgressIndicator = memo(function ProgressIndicator({
  matchId,
  compact = false,
}: {
  matchId: string;
  compact?: boolean;
}) {
  const progress = useUiStore((state) => state.progress[matchId]);
  const [now, setNow] = useState(Date.now);
  const active =
    !!progress && ["queued", "downloading", "analyzing", "waiting"].includes(progress.status);
  useEffect(() => {
    if (!active || compact) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [active, compact]);
  if (
    compact &&
    progress &&
    (active || progress.status === "failed" || progress.status === "unavailable")
  ) {
    const percent = progress.status === "downloading" ? progress.downloadProgress : null;
    const message =
      progress.status === "failed" && progress.message.includes("does not reconcile")
        ? "Replay saved · Damage totals differ"
        : progress.message;
    return (
      <div role="status" className="history-analysis-status">
        <span>
          {message}
          {percent != null ? ` ${Math.round(percent)}%` : ""}
        </span>
        {percent != null && <progress max={100} value={percent} aria-label="Replay download" />}
      </div>
    );
  }
  if (progress && ["failed", "unavailable"].includes(progress.status))
    return (
      <div className="inline-error" role="status">
        {progress.message}
      </div>
    );
  if (!active || !progress) return null;
  const elapsed = progress.requestedAt
    ? Math.max(0, now / 1000 - progress.requestedAt)
    : (progress.elapsedSeconds ?? 0);
  const stage = ["queued", "downloading", "analyzing"].indexOf(progress.status);
  const remaining = progress.estimatedRemainingSeconds;
  return (
    <div className="analysis-progress" role="status" aria-live="polite">
      <span className="analysis-stage">
        {progress.message}
        {progress.status === "downloading" && typeof progress.downloadProgress === "number"
          ? ` ${Math.round(progress.downloadProgress)}%`
          : ""}
      </span>
      <span className="analysis-rail" aria-hidden="true">
        {[0, 1, 2].map((step) => (
          <i key={step} className={step < stage ? "done" : step === stage ? "active" : ""} />
        ))}
      </span>
      <small>
        {elapsedLabel(elapsed)} elapsed
        {["queued", "waiting"].includes(progress.status)
          ? ""
          : remaining == null
            ? ` · ${progress.estimateLabel ?? "Estimating…"}`
            : ` · ~${elapsedLabel(remaining)} left`}
      </small>
    </div>
  );
});
