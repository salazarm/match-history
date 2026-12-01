import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  Component,
  type ErrorInfo,
  type ReactNode,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { Link, Route, Routes, useLocation, useParams } from "react-router";
import { reportError, requestAnalysis } from "../api/client";
import { matchKey, useImportEvents, useMatch } from "../api/resources";
import { ProgressIndicator } from "../components/ProgressIndicator";
import { Toasts } from "../components/Toasts";
import { clock, patchLabel } from "../domain/format";
import { type MatchData, MatchIdSchema } from "../domain/model";
import { Actions } from "../features/actions/Actions";
import { Graphs } from "../features/graphs/Graphs";
import { History } from "../features/history/History";
import { KillMap } from "../features/killmap/KillMap";
import { Overview } from "../features/overview/Overview";
import { Spikes } from "../features/spikes/Spikes";
import { Stats } from "../features/stats/Stats";
import { type MatchTab, useUiStore } from "./store";
import "./app.css";

class ErrorBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state: { error: Error | null } = { error: null };
  static getDerivedStateFromError(error: Error) {
    return { error };
  }
  componentDidCatch(error: Error, info: ErrorInfo) {
    reportError(error, `react-boundary ${info.componentStack ?? ""}`);
  }
  render() {
    if (this.state.error)
      return (
        <section className="empty-state" role="alert">
          <h2>This view could not be displayed</h2>
          <p>Your saved games are still available. The error has been recorded locally.</p>
          <button type="button" onClick={() => window.location.reload()}>
            Try again
          </button>
        </section>
      );
    return this.props.children;
  }
}
function Header() {
  const location = useLocation();
  const match = location.pathname.match(/^\/matches\/([A-Z0-9]+_[0-9]+|LOCAL_[0-9a-f]{24})\.html$/);
  const id = match?.[1];
  const query = useQuery<MatchData>({ queryKey: matchKey(id ?? ""), enabled: false });
  const data = query.data;
  return (
    <header className="app-header" data-testid="app-header">
      <Link
        className="app-emblem"
        to="/history.html"
        aria-label={id ? "Back to match history" : "Match history"}
      >
        <img
          src={id ? "/assets/back-arrow.svg" : "/assets/app-icon.svg"}
          width="76"
          height="76"
          alt=""
        />
        {id && <span>HISTORY</span>}
      </Link>
      <div className="app-heading">
        <h1>{id ? "MATCH ANALYSIS" : "MATCH HISTORY"}</h1>
        {data && id && (
          <p
            className={
              data.result === "victory"
                ? "outcome-victory"
                : data.result === "defeat"
                  ? "outcome-defeat"
                  : ""
            }
          >
            {data.result?.toUpperCase() ?? "MATCH"} · {clock(data.duration)} ·{" "}
            {patchLabel(data.version)}
          </p>
        )}
      </div>
      {id && (
        <div className="app-match-source">
          <strong>LOCAL REPLAY</strong>
          <span>{data?.file ?? `${id.replace("_", "-")}.rofl`}</span>
        </div>
      )}
    </header>
  );
}
const tabs: [MatchTab, string][] = [
  ["overview", "OVERVIEW"],
  ["graphs", "GRAPHS"],
  ["stats", "STATS"],
  ["spikes", "SPIKE ANALYZER"],
  ["killmap", "KILL MAP"],
  ["actions", "ACTIONS"],
];
function MatchPage({ id }: { id: string }) {
  const query = useMatch(id);
  const requestedTab =
    tabs.find(([key]) => key === window.location.hash.slice(1))?.[0] ?? "overview";
  const tab = useUiStore((state) => state.sessions[id]?.tab ?? requestedTab);
  const [visited, setVisited] = useState<MatchTab[]>([tab]);
  const content = useRef<HTMLDivElement>(null);
  const initialized = useRef(false);
  const loaded = !!query.data;
  useEffect(() => {
    const data = query.data;
    if (!data) return;
    useUiStore.getState().ensureSession(
      id,
      data.duration,
      data.players.map((player) => player.id),
    );
    const hash = window.location.hash.slice(1),
      selected = tabs.find(([key]) => key === hash);
    if (!initialized.current && selected)
      useUiStore.getState().updateSession(id, { tab: selected[0] });
    initialized.current = true;
  }, [id, query.data]);
  useEffect(() => {
    setVisited((previous) => (previous.includes(tab) ? previous : [...previous, tab]));
  }, [tab]);
  useLayoutEffect(() => {
    if (!loaded) return;
    const element = content.current;
    if (!element) return;
    element.scrollTop = useUiStore.getState().sessions[id]?.scroll[tab] ?? 0;
    return () => {
      const view = useUiStore.getState().sessions[id];
      if (view)
        useUiStore
          .getState()
          .updateSession(id, { scroll: { ...view.scroll, [tab]: element.scrollTop } });
    };
  }, [id, tab, loaded]);
  if (query.isPending)
    return (
      <div className="match-skeleton" role="status" aria-label="Opening match details">
        <div />
        <div />
        <div />
      </div>
    );
  if (query.error && !query.data)
    return (
      <section className="empty-state" role="alert">
        <h2>Match details are unavailable</h2>
        <p>{query.error.message}</p>
        <button type="button" onClick={() => void query.refetch()}>
          Try again
        </button>
        <Link to="/history.html">Back to history</Link>
      </section>
    );
  const data = query.data;
  if (!data) return null;
  const inspect = (participantId: number, from = 0, until = data.duration) => {
    useUiStore
      .getState()
      .updateSession(id, { tab: "graphs", enabled: [participantId], range: { from, until } });
  };
  const analyze = async () => {
    try {
      await requestAnalysis(id);
      useUiStore.getState().setProgress(id, {
        status: "queued",
        message: "Queued for analysis",
        requestedAt: Date.now() / 1000,
        elapsedSeconds: 0,
      });
    } catch (error) {
      useUiStore
        .getState()
        .notify(error instanceof Error ? error.message : "Could not queue analysis");
    }
  };
  function selectTab(next: MatchTab) {
    useUiStore.getState().updateSession(id, { tab: next });
    window.history.replaceState(window.history.state, "", `#${next}`);
  }
  return (
    <section className="match-page">
      <div className="match-tabs" role="tablist" aria-label="Match analysis">
        {tabs.map(([key, label]) => (
          <button
            type="button"
            role="tab"
            key={key}
            id={`tab-${key}`}
            aria-selected={tab === key}
            aria-controls="match-panel"
            disabled={!data.analysisReady && !["overview", "stats"].includes(key)}
            onClick={() => selectTab(key)}
          >
            {label}
          </button>
        ))}
      </div>
      <ProgressIndicator matchId={id} />
      {query.error && (
        <p className="inline-error" role="status">
          Could not refresh analysis. Showing your last loaded results.
        </p>
      )}
      <div
        ref={content}
        className="match-content"
        role="tabpanel"
        id="match-panel"
        aria-labelledby={`tab-${tab}`}
      >
        {(visited.includes("overview") || tab === "overview") && (
          <Activity mode={tab === "overview" ? "visible" : "hidden"}>
            <div className="feature-page">
              <Overview
                data={data}
                onInspectPlayer={inspect}
                onAnalyze={data.analysisReady ? undefined : () => void analyze()}
              />
            </div>
          </Activity>
        )}
        {(visited.includes("graphs") || tab === "graphs") && (
          <Activity mode={tab === "graphs" ? "visible" : "hidden"}>
            <div className="feature-page">
              <Graphs data={data} />
            </div>
          </Activity>
        )}
        {(visited.includes("stats") || tab === "stats") && (
          <Activity mode={tab === "stats" ? "visible" : "hidden"}>
            <div className="feature-page">
              <Stats data={data} />
            </div>
          </Activity>
        )}
        {(visited.includes("spikes") || tab === "spikes") && (
          <Activity mode={tab === "spikes" ? "visible" : "hidden"}>
            <div className="feature-page">
              <Spikes data={data} onInspect={inspect} />
            </div>
          </Activity>
        )}
        {(visited.includes("killmap") || tab === "killmap") && (
          <Activity mode={tab === "killmap" ? "visible" : "hidden"}>
            <div className="feature-page">
              <KillMap data={data} />
            </div>
          </Activity>
        )}
        {(visited.includes("actions") || tab === "actions") && (
          <Activity mode={tab === "actions" ? "visible" : "hidden"}>
            <div className="feature-page">
              <Actions data={data} />
            </div>
          </Activity>
        )}
        <footer className="data-quality">
          <strong>DATA QUALITY</strong>{" "}
          {data.events.length
            ? `${data.events.length.toLocaleString()} damage events`
            : `${data.damageSamples.length.toLocaleString()} damage observations`}{" "}
          · {data.players.filter((player) => Math.floor(player.decoded) === player.expected).length}
          /{data.players.length} damage totals verified.
        </footer>
      </div>
    </section>
  );
}
function MatchRoute() {
  const { file } = useParams();
  const parsed = MatchIdSchema.safeParse(file?.replace(/\.html$/, ""));
  return parsed.success ? (
    <MatchPage key={parsed.data} id={parsed.data} />
  ) : (
    <section className="empty-state">
      <h2>Match not found</h2>
      <Link to="/history.html">Back to match history</Link>
    </section>
  );
}
export function App() {
  useImportEvents();
  return (
    <ErrorBoundary>
      <div className="app-shell">
        <Header />
        <main className="app-main">
          <Routes>
            <Route path="/" element={<History />} />
            <Route path="/history.html" element={<History />} />
            <Route path="/matches/:file" element={<MatchRoute />} />
            <Route
              path="*"
              element={
                <section className="empty-state">
                  <h2>Page not found</h2>
                  <Link to="/history.html">Open match history</Link>
                </section>
              }
            />
          </Routes>
        </main>
        <Toasts />
      </div>
    </ErrorBoundary>
  );
}
