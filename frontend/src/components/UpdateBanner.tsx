import { useEffect, useState } from "react";
import { z } from "zod";

const ReleaseNotice = z.object({ version: z.string() });
type ReleaseNotice = z.infer<typeof ReleaseNotice>;

declare global {
  interface Window {
    matchHistoryUpdates?: {
      current(): Promise<unknown>;
      openReleases(): Promise<void>;
      subscribe(notify: (state: unknown) => void): () => void;
    };
  }
}

export function UpdateBanner() {
  const [notice, setNotice] = useState<ReleaseNotice | null>(null);
  const [linkFailed, setLinkFailed] = useState(false);
  const bridge = window.matchHistoryUpdates;
  useEffect(() => {
    if (!bridge) return;
    let active = true;
    let received = false;
    function receive(value: unknown) {
      const result = ReleaseNotice.safeParse(value);
      setNotice(result.success ? result.data : null);
    }
    const stop = bridge.subscribe((value) => {
      received = true;
      receive(value);
    });
    void bridge.current().then(
      (value) => {
        if (active && !received) receive(value);
      },
      () => {},
    );
    return () => {
      active = false;
      stop();
    };
  }, []);
  if (!bridge || !notice) return null;
  return (
    <aside className="update-banner" aria-label="App updates">
      <span role="status">Match History {notice.version} is available.</span>
      <button
        type="button"
        onClick={() => {
          setLinkFailed(false);
          void bridge.openReleases().catch(() => setLinkFailed(true));
        }}
      >
        View on GitHub
      </button>
      {linkFailed && <span role="alert">Could not open GitHub Releases.</span>}
    </aside>
  );
}
