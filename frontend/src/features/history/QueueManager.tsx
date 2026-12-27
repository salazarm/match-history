import { Effect } from "effect";
import { useRef, useState } from "react";
import { z } from "zod";
import { request } from "../../api/client";
import { useUiStore } from "../../app/store";
import { Portrait } from "../../components/Portrait";
import { dateLabel, modeLabel, number } from "../../domain/format";
import type { HistoryRow } from "../../domain/model";

type Action =
  | "pauseAll"
  | "resumeAll"
  | "pause"
  | "resume"
  | "first"
  | "up"
  | "down"
  | "cancel"
  | "undo";

export function QueueManager({ rows }: { rows: HistoryRow[] }) {
  const queue = useUiStore((s) => s.queue);
  const dialog = useRef<HTMLDialogElement>(null);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [undo, setUndo] = useState<string[]>([]);
  const progress = useUiStore((s) => (open ? s.progress : null));
  const limited = useUiStore((s) => s.replayAllowance?.limited);
  if (!queue) return null;
  const { ids, active, held, paused, retryAt, deferred } = queue;
  const count = ids.length;
  const byId = new Map(open ? rows.map((row) => [row.matchId, row]) : []);
  function change(action: Action, matchId?: string) {
    if (busy) return;
    setError("");
    setBusy(true);
    Effect.runFork(
      request("/api/download-queue", z.object({ saved: z.literal(true) }), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action, matchId }),
      }).pipe(
        Effect.tap(() =>
          Effect.sync(() => {
            if (matchId && action === "cancel")
              setUndo((old) => [matchId, ...old.filter((id) => id !== matchId)]);
            if (action === "undo") setUndo((old) => old.filter((id) => id !== matchId));
          }),
        ),
        Effect.catch((e) => Effect.sync(() => setError(e.message))),
        Effect.ensuring(Effect.sync(() => setBusy(false))),
      ),
    );
  }
  const last = undo.find((id) => progress?.[id]?.status === "canceled");
  const controls = (id: string, index: number) => {
    const summary = byId.get(id)?.summary;
    const champion = summary?.participants.find(
      (p) => p.id === summary.selfParticipantId,
    )?.champion;
    const label = summary ? dateLabel(summary.playedAt) : id;
    const hold = held.includes(id);
    const until = deferred[id];
    const isActive = index < 0;
    const pct = progress?.[id]?.downloadProgress;
    return (
      <li key={id} className="dq-row">
        <span className="dq-rank">{isActive ? "â" : index + 1}</span>
        {champion && <Portrait champion={champion} size={34} />}
        <div className="dq-match">
          <strong>{champion ?? id}</strong> {summary && modeLabel(summary.queueId, summary.mapId)}
          <small>
            {label}
            {hold ? " Â· Paused" : until ? ` Â· Retry ${dateLabel(until)}` : ""}
          </small>
        </div>
        {isActive ? (
          <strong>Downloading {pct != null ? `${Math.round(pct)}%` : ""}</strong>
        ) : (
          <fieldset
            disabled={busy}
            aria-label={`${champion ?? id} ${label}`}
            className="dq-actions"
          >
            <button
              type="button"
              disabled={index === 0}
              title="Move to front"
              onClick={() => change("first", id)}
            >
              First
            </button>
            <button
              type="button"
              disabled={index === 0}
              aria-label="Move up"
              onClick={() => change("up", id)}
            >
              â
            </button>
            <button
              type="button"
              disabled={index === count - 1}
              aria-label="Move down"
              onClick={() => change("down", id)}
            >
              â
            </button>
            <button type="button" onClick={() => change(hold ? "resume" : "pause", id)}>
              {hold ? "Resume" : "Pause"}
            </button>
            <button type="button" onClick={() => change("cancel", id)}>
              Cancel
            </button>
          </fieldset>
        )}
      </li>
    );
  };
  return (
    <>
      <button
        type="button"
        className="replay-allowance"
        aria-haspopup="dialog"
        title="Manage replay downloads across all pages and filters"
        onClick={() => {
          setOpen(true);
          dialog.current?.showModal();
        }}
      >
        {number(count)} {count === 1 ? "download" : "downloads"} queued{paused ? " Â· Paused" : ""}
      </button>
      <dialog className="dq" ref={dialog} aria-labelledby="dq-title" onClose={() => setOpen(false)}>
        {open && (
          <div className="dq-body">
            <header>
              <h2 id="dq-title">Replay downloads</h2>
              <button
                type="button"
                disabled={busy}
                onClick={() => change(paused ? "resumeAll" : "pauseAll")}
              >
                {paused ? "Resume queue" : "Pause queue"}
              </button>
              <button type="button" onClick={() => dialog.current?.close()}>
                Close
              </button>
            </header>
            <p>
              {count} queued{held.length > 0 ? ` including ${held.length} individually paused` : ""}
              . {paused ? "New downloads paused. " : ""}
              {active ? "Current download will finish. " : ""}Paused and unavailable replays are
              skipped.
            </p>
            {retryAt ? (
              <p className="dq-note">
                {limited ? "League replay limit reached" : "Waiting for League"} Â· Retry{" "}
                {dateLabel(retryAt)}
              </p>
            ) : ids.some((id) => progress?.[id]?.message.startsWith("Open League")) ? (
              <p>Open League of Legends to start downloading.</p>
            ) : null}
            {active && <ul>{controls(active, -1)}</ul>}
            {error && <p role="alert">{error}</p>}
            {last && (
              <div className="dq-note" role="status">
                Download canceled. Match stays in History.{" "}
                <button type="button" disabled={busy} onClick={() => change("undo", last)}>
                  Undo
                </button>
              </div>
            )}
            {count ? (
              <ol aria-label="Download order" aria-busy={busy}>
                {ids.map(controls)}
              </ol>
            ) : (
              <p>No downloads waiting.</p>
            )}
          </div>
        )}
      </dialog>
    </>
  );
}
