import { type FormEvent, useEffect, useRef, useState } from "react";
import { z } from "zod";

const AvailableUpdateSchema = z.object({
  version: z.string(),
  status: z.enum(["available", "downloading", "ready", "installing", "failed"]),
});

const UpdateSchema = z.union([z.object({ status: z.literal("setup") }), AvailableUpdateSchema]);
type Update = z.infer<typeof UpdateSchema>;

declare global {
  interface Window {
    matchHistoryUpdates?: {
      current(): Promise<unknown>;
      install(): Promise<void>;
      subscribe(notify: (state: unknown) => void): () => void;
    };
  }
}

const updateLabels: Record<z.infer<typeof AvailableUpdateSchema>["status"], string> = {
  available: "Update {version} available",
  downloading: "Downloading update {version}…",
  ready: "Update {version} ready",
  installing: "Restarting to install update {version}…",
  failed: "Could not complete update {version}",
};

function UpdateSetup() {
  const dialog = useRef<HTMLDialogElement>(null);
  const [automatic, setAutomatic] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(false);
  useEffect(() => {
    dialog.current?.showModal();
  }, []);
  async function save(event: FormEvent) {
    event.preventDefault();
    const settings = window.matchHistorySettings;
    if (!settings) return;
    setSaving(true);
    setError(false);
    try {
      await settings.change({ kind: "automatic", value: automatic });
    } catch {
      setError(true);
      setSaving(false);
    }
  }
  return (
    <dialog
      ref={dialog}
      className="update-setup"
      aria-labelledby="update-setup-title"
      onCancel={(event) => event.preventDefault()}
    >
      <form onSubmit={(event) => void save(event)}>
        <h2 id="update-setup-title">Keep Match History up to date</h2>
        <p>
          Automatic updates download in the background and install when you close the app. You can
          change this in Settings.
        </p>
        <label className="settings-checkbox">
          <input
            type="checkbox"
            checked={automatic}
            onChange={(event) => setAutomatic(event.target.checked)}
          />
          Automatically download and install updates
        </label>
        {error && <p role="alert">Could not save your update preference.</p>}
        <button type="submit" disabled={saving}>
          Continue
        </button>
      </form>
    </dialog>
  );
}

export function UpdateBanner() {
  const [update, setUpdate] = useState<Update | null>(null);
  const bridge = window.matchHistoryUpdates;
  useEffect(() => {
    if (!bridge) return;
    let active = true;
    let received = false;
    function receive(value: unknown) {
      const result = UpdateSchema.safeParse(value);
      setUpdate(result.success ? result.data : null);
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
  if (!bridge || !update) return null;
  if (update.status === "setup") return <UpdateSetup />;
  const canInstall = ["available", "ready", "failed"].includes(update.status);
  return (
    <aside className="update-banner" aria-label="App updates">
      <span role="status">{updateLabels[update.status].replace("{version}", update.version)}</span>
      {canInstall && (
        <button
          type="button"
          onClick={() =>
            void bridge.install().catch(() => setUpdate({ ...update, status: "failed" }))
          }
        >
          {update.status === "failed" ? "Retry update" : "Update now"}
        </button>
      )}
    </aside>
  );
}
