import type { Player } from "./model";

const integerFormatter = new Intl.NumberFormat(undefined, { maximumFractionDigits: 0 });
export const number = (value: number) => integerFormatter.format(value);
export const clock = (value: number) =>
  `${Math.floor(Math.max(0, value) / 60)}:${String(Math.floor(Math.max(0, value) % 60)).padStart(2, "0")}`;
export const summonerName = (name: string) => name.split("#")[0] ?? name;
export const teamColor = (team: string | number) =>
  String(team) === "100" ? "#1db1c4" : "#f0204a";
export const PLAYER_COLORS = [
  "#56b4e9",
  "#e69f00",
  "#cc79a7",
  "#009e73",
  "#f0e442",
  "#ff6b6b",
  "#b59aff",
  "#d6b585",
  "#66e0c2",
  "#f4f0e6",
];
export function playerColor(player: Player, index = 0): string {
  return player.color ?? PLAYER_COLORS[(player.id - 1 + index) % PLAYER_COLORS.length] ?? "#c8aa6e";
}
export function patchLabel(build: string): string {
  const [major, minor] = build.split(".");
  return major && minor ? `Patch ${Number(major) + 10}.${minor}` : "Patch unknown";
}
export function modeLabel(queue?: number | null, map?: number | null): string {
  const modes: Record<number, string> = {
    400: "Normal Draft",
    420: "Ranked Solo/Duo",
    430: "Normal Blind",
    440: "Ranked Flex",
    450: "ARAM",
    480: "Swiftplay",
    490: "Quickplay",
    1700: "Arena",
    1710: "Arena",
    2300: "Brawl",
    2400: "ARAM: Mayhem",
  };
  return (
    (queue && modes[queue]) ||
    (map === 12 ? "Howling Abyss" : map === 11 ? "Summoner’s Rift" : "Match")
  );
}
export function dateLabel(value?: string | null): string {
  if (!value) return "Saved replay";
  const date = new Date(value);
  return Number.isNaN(date.valueOf())
    ? "Saved replay"
    : date.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}
