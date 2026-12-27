import { type FormEvent, lazy, Suspense, useEffect, useState } from "react";
import { z } from "zod";
import overlayPreview from "../../../docs/screenshots/mayhem-ranks.png";

const DecoderLab =
  import.meta.env.MODE === "research"
    ? lazy(() => import("../features/lab/DecoderLab").then((m) => ({ default: m.DecoderLab })))
    : null;
const LeagueInstallationSchema = z.object({ directory: z.string().nullable() });

const SettingsSchema = z.object({
  active: z.string(),
  profiles: z.array(
    z.object({ id: z.string(), name: z.string(), library: z.string(), league: z.string() }),
  ),
  connected: z.boolean(),
  overlayAvailable: z.boolean(),
  mayhemOverlay: z.boolean(),
  customLibrary: z.boolean(),
});

type SettingsSnapshot = z.infer<typeof SettingsSchema>;
type Change =
  | { kind: "mayhem-overlay"; enabled: boolean }
  | { kind: "create"; name: string }
  | { kind: "switch"; id: string }
  | { kind: "league" | "library" | "default-league" | "default-library" | "connect" };

declare global {
  interface Window {
    matchHistorySettings?: {
      read(): Promise<unknown>;
      change(request: Change): Promise<unknown>;
    };
  }
}

export function Settings() {
  const bridge = window.matchHistorySettings;
  const [settings, setSettings] = useState<SettingsSnapshot>();
  const [detectedLeague, setDetectedLeague] = useState<string | null>();
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!bridge) return;
    let active = true;
    void bridge.read().then(
      (value) => {
        const result = SettingsSchema.safeParse(value);
        if (!active) return;
        if (result.success) setSettings(result.data);
        else setError("Could not read settings.");
      },
      () => {
        if (active) setError("Could not read settings.");
      },
    );
    const controller = new AbortController();
    void fetch("/api/profile/league-installation", { signal: controller.signal })
      .then(async (response) => {
        if (!response.ok) throw new Error("Could not detect League");
        const result = LeagueInstallationSchema.parse(await response.json());
        if (active) setDetectedLeague(result.directory);
      })
      .catch(() => {
        if (active) setDetectedLeague(null);
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, []);

  async function change(request: Change) {
    if (!bridge || busy) return;
    setBusy(true);
    setError("");
    try {
      const result = SettingsSchema.parse(await bridge.change(request));
      setSettings(result);
      if (request.kind === "create") setName("");
    } catch (failure) {
      setError(
        failure instanceof Error
          ? failure.message.replace(/^Error invoking remote method '[^']+': Error: /, "")
          : "Could not save settings.",
      );
    }
    setBusy(false);
  }

  const profile = settings?.profiles.find((entry) => entry.id === settings.active);
  function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (
      settings?.profiles.some((entry) => entry.name.toLowerCase() === name.trim().toLowerCase())
    ) {
      setError("A profile already uses that name.");
      return;
    }
    void change({ kind: "create", name });
  }

  return (
    <section className="settings-page">
      {error && <p role="alert">{error}</p>}
      {!bridge && <p>Open the desktop app to change settings.</p>}
      {bridge && !settings && !error && <p role="status">Loading settings…</p>}
      {settings && profile && (
        <fieldset disabled={busy}>
          <section>
            <div className="mayhem-heading">
              <h3 id="mayhem-label">Mayhem augment overlay</h3>
              <label className="mayhem-toggle">
                <input
                  type="checkbox"
                  role="switch"
                  aria-checked={settings.mayhemOverlay}
                  aria-labelledby="mayhem-label"
                  aria-describedby="mayhem-description"
                  checked={settings.mayhemOverlay}
                  disabled={!settings.overlayAvailable}
                  onChange={(event) =>
                    void change({ kind: "mayhem-overlay", enabled: event.currentTarget.checked })
                  }
                />
                {settings.mayhemOverlay ? "On" : "Off"}
              </label>
            </div>
            <p id="mayhem-description">
              {settings.overlayAvailable
                ? "Compare local performance with ARAMMayhem.com pick popularity. Turning this off stops the overlay and card capture for all profiles. Saved choices stay in your history."
                : "Disabled at launch. Reopen Match History without --disable-augment-companion to enable it."}
            </p>
            <figure className="mayhem-preview">
              <img
                src={overlayPreview}
                width="840"
                height="150"
                alt="Three augment cards with Heavy Hitter ranked highest and a Heartsteel synergy hint"
              />
              <figcaption>
                Preview with sample local ranks · Pick rank #1 means most popular
              </figcaption>
            </figure>
          </section>
          <section>
            <h3>Profiles</h3>
            <p>
              Switch to a profile before signing into its League account. Each profile keeps a
              separate library. Switching restarts Match History.
            </p>
            {profile.id !== "default" &&
              (settings.connected ? (
                <p>Active profile is linked to a League account.</p>
              ) : (
                <button type="button" onClick={() => void change({ kind: "connect" })}>
                  Connect signed-in League account
                </button>
              ))}
            <ul className="settings-profiles">
              {settings.profiles.map((entry) => (
                <li key={entry.id}>
                  <span>{entry.name}</span>
                  {entry.id === settings.active ? (
                    <span>Active</span>
                  ) : (
                    <button
                      type="button"
                      onClick={() => void change({ kind: "switch", id: entry.id })}
                    >
                      Switch to {entry.name}
                    </button>
                  )}
                </li>
              ))}
            </ul>
            <form className="settings-profile-form" onSubmit={create}>
              <label htmlFor="profile-name">New profile name</label>
              <input
                id="profile-name"
                value={name}
                maxLength={60}
                required
                onChange={(event) => setName(event.target.value)}
              />
              <button type="submit" disabled={!name.trim()}>
                Add profile
              </button>
            </form>
          </section>
          <section>
            <h3>Directories for {profile.name}</h3>
            <p>Match library</p>
            <p className="settings-path">{profile.library}</p>
            <button type="button" onClick={() => void change({ kind: "library" })}>
              Choose library location
            </button>
            {settings.customLibrary && (
              <button type="button" onClick={() => void change({ kind: "default-library" })}>
                Use default library location
              </button>
            )}
            <p>Changing the location restarts the app. Files stay in their original folders.</p>
            <p>League installation</p>
            <p className="settings-path">
              {profile.league ||
                (detectedLeague === undefined
                  ? "Detecting…"
                  : (detectedLeague ?? "League installation not found"))}
            </p>
            <button type="button" onClick={() => void change({ kind: "league" })}>
              Choose League folder
            </button>
            {profile.league && (
              <button type="button" onClick={() => void change({ kind: "default-league" })}>
                Use automatic detection
              </button>
            )}
          </section>
        </fieldset>
      )}
      {DecoderLab && (
        <Suspense fallback={null}>
          <DecoderLab />
        </Suspense>
      )}
    </section>
  );
}
