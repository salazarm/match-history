import { create } from "zustand";
import { createJSONStorage, persist } from "zustand/middleware";
import type { DownloadQueue, Progress, TimeRange } from "../domain/model";

export type MatchTab = "overview" | "graphs" | "stats" | "spikes" | "killmap" | "actions";
export type GraphMetric = "cumulative" | "interval" | "instances" | "ks" | "gold" | "cs";
export type InstanceKind = "all" | "attack" | "spell" | "unknown";
export type MatchView = {
  tab: MatchTab;
  metric: GraphMetric;
  instanceKind: InstanceKind;
  interval: number;
  range: TimeRange;
  enabled: number[];
  showEliminations: boolean;
  scroll: Partial<Record<MatchTab, number>>;
};
type HistoryView = {
  search: string;
  availability: string;
  outcome: string;
  mode: string;
  page: number;
  scroll: number;
  filtersOpen: boolean;
};
type Toast = { id: number; message: string };
type State = {
  sessions: Record<string, MatchView>;
  history: HistoryView;
  spikeTimelines: { casts: boolean; hits: boolean };
  queue?: DownloadQueue | undefined;
  replayAllowance?: { remaining: number; limited: boolean } | undefined;
  progress: Record<string, Progress | null>;
  toasts: Toast[];
  ensureSession: (id: string, duration: number, players: number[]) => void;
  updateSession: (id: string, change: Partial<MatchView>) => void;
  resetSession: (id: string) => void;
  updateHistory: (change: Partial<HistoryView>) => void;
  setSpikeTimeline: (timeline: "casts" | "hits", visible: boolean) => void;
  setProgress: (id: string, value: Progress | null) => void;
  notify: (message: string) => void;
  dismiss: (id: number) => void;
};
export const useUiStore = create<State>()(
  persist(
    (set, get) => ({
      sessions: {},
      history: {
        search: "",
        availability: "all",
        outcome: "all",
        mode: "all",
        page: 0,
        scroll: 0,
        filtersOpen: false,
      },
      progress: {},
      spikeTimelines: { casts: false, hits: true },
      toasts: [],
      ensureSession: (id, duration, players) => {
        if (get().sessions[id]) return;
        set((state) => ({
          sessions: {
            ...state.sessions,
            [id]: {
              tab: "overview",
              metric: "cumulative",
              instanceKind: "all",
              interval: 60,
              range: { from: 0, until: duration },
              enabled: players,
              showEliminations: true,
              scroll: {},
            },
          },
        }));
      },
      updateSession: (id, change) =>
        set((state) => {
          const session = state.sessions[id];
          return session
            ? { sessions: { ...state.sessions, [id]: { ...session, ...change } } }
            : state;
        }),
      resetSession: (id) =>
        set((state) => {
          if (!state.sessions[id]) return state;
          const sessions = { ...state.sessions };
          delete sessions[id];
          return { sessions };
        }),
      updateHistory: (change) => set((state) => ({ history: { ...state.history, ...change } })),
      setSpikeTimeline: (timeline, visible) =>
        set((state) => ({ spikeTimelines: { ...state.spikeTimelines, [timeline]: visible } })),
      setProgress: (id, value) => {
        if (JSON.stringify(get().progress[id]) === JSON.stringify(value)) return;
        set((state) => ({ progress: { ...state.progress, [id]: value } }));
      },
      notify: (message) => {
        if (get().toasts.some((t) => t.message === message)) return;
        set((state) => ({
          toasts: [...state.toasts, { id: Date.now() + Math.random(), message }].slice(-3),
        }));
      },
      dismiss: (id) =>
        set((state) => ({ toasts: state.toasts.filter((toast) => toast.id !== id) })),
    }),
    {
      name: "match-history-view-v2",
      storage: createJSONStorage(() => sessionStorage),
      partialize: (state) => ({
        sessions: state.sessions,
        history: state.history,
        spikeTimelines: state.spikeTimelines,
      }),
    },
  ),
);
