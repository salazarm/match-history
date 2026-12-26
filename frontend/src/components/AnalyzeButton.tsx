import { Effect } from "effect";
import { useState } from "react";
import { queueAnalysis } from "../api/workflows";
import { useUiStore } from "../app/store";
export function AnalyzeButton({ matchId }: { matchId: string }) {
  const progress = useUiStore((state) => state.progress[matchId]),
    notify = useUiStore((state) => state.notify),
    [pending, setPending] = useState(false);
  const busy =
    pending ||
    (!!progress && ["queued", "downloading", "analyzing", "waiting"].includes(progress.status));
  if (matchId.startsWith("LOCAL_")) return null;
  return (
    <button
      type="button"
      disabled={busy}
      onClick={() => {
        setPending(true);
        Effect.runFork(
          queueAnalysis(matchId).pipe(
            Effect.tap((queued) =>
              Effect.sync(() => {
                const state = useUiStore.getState();
                if (state.progress[matchId] === progress) state.setProgress(matchId, queued);
              }),
            ),
            Effect.catch((error) => Effect.sync(() => notify(error.message))),
            Effect.ensuring(Effect.sync(() => setPending(false))),
          ),
        );
      }}
    >
      {busy
        ? "Processing…"
        : progress?.status === "failed"
          ? "Retry analysis"
          : "Download & analyze"}
    </button>
  );
}
