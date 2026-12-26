import {
  Activity,
  type ErrorInfo,
  PureComponent,
  type ReactNode,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { Link, Route, Routes, useLocation, useParams } from "react-router";
import { reportError } from "../api/client";
import { useImportEvents, useMatch } from "../api/resources";
import { ProgressIndicator } from "../components/ProgressIndicator";
import { Toasts } from "../components/Toasts";
import { UpdateBanner } from "../components/UpdateBanner";
import { MatchIdSchema } from "../domain/model";
import { Actions } from "../features/actions/Actions";
import { Graphs } from "../features/graphs/Graphs";
import { History } from "../features/history/History";
import { KillMap } from "../features/killmap/KillMap";
import { Overview } from "../features/overview/Overview";
import { Spikes } from "../features/spikes/Spikes";
import { Stats } from "../features/stats/Stats";
import { DesktopTitleBar } from "./DesktopTitleBar";
import { MatchHeader } from "./MatchHeader";
import { Settings } from "./Settings";
import { type MatchTab, useUiStore } from "./store";
import "./app.css";

class ErrorBoundary extends PureComponent<{ children: ReactNode }, { error: Error | null }> {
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
  const tab = useUiStore((state) => state.sessions[id]?.tab ?? "overview");
  const [visited, setVisited] = useState<MatchTab[]>([tab]);
  const content = useRef<HTMLDivElement>(null);
  const loaded = !!query.data;
  useEffect(() => {
    const data = query.data;
    if (!data) return;
    const existing = useUiStore.getState().sessions[id];
    useUiStore.getState().ensureSession(
      id,
      data.duration,
      data.players.map((player) => player.id),
    );
    if (!existing && window.location.hash)
      window.history.replaceState(
        window.history.state,
        "",
        window.location.pathname + window.location.search,
      );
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
  const data = query.data;
  function selectTab(next: MatchTab) {
    useUiStore.getState().updateSession(id, { tab: next });
    window.history.replaceState(window.history.state, "", `#${next}`);
  }
  const navigation = (
    <div className="match-tabs" role="tablist" aria-label="Match analysis">
      {tabs.map(([key, label]) => (
        <button
          type="button"
          role="tab"
          key={key}
          id={`tab-${key}`}
          aria-selected={tab === key}
          aria-controls="match-panel"
          disabled={
            !data || (!data.analysisReady && !["overview", "stats", "actions"].includes(key))
          }
          onClick={() => selectTab(key)}
        >
          {label}
        </button>
      ))}
    </div>
  );
  if (!data)
    return (
      <section className="match-page">
        {navigation}
        <div
          id="match-panel"
          role="tabpanel"
          aria-labelledby={`tab-${tab}`}
          className="match-content"
        >
          {query.error ? (
            <section className="empty-state" role="alert">
              <h2>Match details are unavailable</h2>
              <p>{query.error.message}</p>
              <button type="button" onClick={() => void query.refetch()}>
                Try again
              </button>
              <Link to="/history.html">Back to history</Link>
            </section>
          ) : (
            <div className="match-skeleton" role="status" aria-label="Opening match details">
              {tab === "overview" && <span aria-hidden="true">Scoreboard</span>}
              <div />
              <div />
              <div />
              <div />
            </div>
          )}
        </div>
      </section>
    );
  const inspect = (participantId: number, from = 0, until?: number) => {
    useUiStore.getState().updateSession(id, {
      tab: "graphs",
      enabled: [participantId],
      range: { from, until: until ?? data.duration },
    });
  };
  return (
    <section className="match-page">
      {navigation}
      <ProgressIndicator matchId={id} />
      {query.error && (
        <div className="inline-error refresh-error" role="status">
          <span>Could not refresh analysis. Showing your last loaded results.</span>
          <button type="button" disabled={query.isFetching} onClick={() => void query.refetch()}>
            {query.isFetching ? "Retrying…" : "Retry"}
          </button>
        </div>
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
              <Overview data={data} onInspectPlayer={data.analysisReady ? inspect : undefined} />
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
  const { pathname } = useLocation();
  const desktopIndex =
    window.matchHistoryTitleBar && (pathname === "/" || pathname === "/history.html");
  const previousMatch = useRef<string | null>(null);
  useEffect(() => {
    const route = /^\/matches\/(.+)\.html$/.exec(pathname);
    const parsed = MatchIdSchema.safeParse(route?.[1]);
    const current = parsed.success ? parsed.data : null;
    if (previousMatch.current && previousMatch.current !== current)
      useUiStore.getState().resetSession(previousMatch.current);
    previousMatch.current = current;
  }, [pathname]);
  return (
    <ErrorBoundary>
      <DesktopTitleBar />
      <div className={desktopIndex ? "app-shell desktop-history-shell" : "app-shell"}>
        {!desktopIndex && <MatchHeader />}
        <UpdateBanner />
        <main className="app-main" aria-label={desktopIndex ? "Match history" : undefined}>
          <Routes>
            <Route path="/" element={<History />} />
            <Route path="/history.html" element={<History />} />
            <Route path="/settings.html" element={<Settings />} />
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
