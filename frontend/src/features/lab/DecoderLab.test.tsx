import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { beforeEach, expect, it, vi } from "vitest";
import { getLab, updateLab } from "./client";
import { DecoderLab, PostgameReview } from "./DecoderLab";
import { LabSchema } from "./schema";

vi.mock("./client", () => ({ getLab: vi.fn(), updateLab: vi.fn() }));
vi.mock("../../api/resources", () => ({
  useCatalog: () => ({
    data: {
      augments: {
        344: { name: "Final Form", rarity: "prismatic" },
        1344: { name: "Final Form", rarity: "prismatic", icon: "/assets/final.png" },
        1181: { name: "Heavy Hitter", rarity: "silver" },
      },
    },
  }),
}));
const q = {
  key: "NA1_1/1/grant-1238",
  match: "NA1_1",
  champion: "Maokai",
  build: "16.24",
  played: "2026-12-26T20:00:00Z",
  prompt: "What did Transmute give you?",
  kind: "grant",
  rarity: "prismatic",
  count: 1,
  suggested: [1344],
  answer: null,
  dismissed: false,
};
const data = LabSchema.parse({
  enabled: true,
  latest: q.match,
  busy: false,
  failures: 0,
  questions: [q],
  models: [],
  coverage: {},
  predictions: {},
});
function mount(child: React.ReactNode) {
  const client = new QueryClient();
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>{child}</MemoryRouter>
    </QueryClientProvider>,
  );
}
beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(getLab).mockResolvedValue(data);
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true;
  };
  HTMLDialogElement.prototype.close = function () {
    this.open = false;
  };
});
it("offers a suggestion without preselecting it and saves only the chosen reward", async () => {
  vi.mocked(updateLab).mockResolvedValue({ ...data, questions: [] });
  mount(<PostgameReview />);
  fireEvent.click(await screen.findByText("Review (1)"));
  const save = screen.getByText("Save answer");
  expect(save.hasAttribute("disabled")).toBe(true);
  expect(screen.queryByText("Heavy Hitter")).toBeNull();
  fireEvent.click(screen.getByText("Final Form"));
  fireEvent.click(save);
  await waitFor(() => expect(screen.queryByText("Review (1)")).toBeNull());
  expect(vi.mocked(updateLab).mock.calls[0]?.[0]).toEqual({
    action: "answer",
    key: q.key,
    value: [1344],
  });
});
it("dismisses a prompt without fabricating an answer", async () => {
  vi.mocked(updateLab).mockResolvedValue({ ...data, questions: [] });
  mount(<PostgameReview />);
  fireEvent.click(await screen.findByText("Dismiss"));
  await waitFor(() => expect(screen.queryByText("Dismiss")).toBeNull());
  expect(vi.mocked(updateLab).mock.calls[0]?.[0]).toEqual({ action: "dismiss", match: q.match });
});
it("lets a skipped question be revisited and preserves the selection when saving fails", async () => {
  vi.mocked(getLab).mockResolvedValue(
    LabSchema.parse({ ...data, questions: [{ ...q, answer: "skip" }] }),
  );
  vi.mocked(updateLab).mockRejectedValue(new Error("offline"));
  mount(<DecoderLab />);
  fireEvent.change(await screen.findByLabelText("Question status"), { target: { value: "skip" } });
  fireEvent.click(screen.getByText("Edit"));
  fireEvent.click(screen.getByText("Final Form"));
  fireEvent.click(screen.getByText("Save answer"));
  await screen.findByRole("alert");
  expect(screen.getByText("Final Form").closest("button")?.getAttribute("aria-pressed")).toBe(
    "true",
  );
});

it("keeps the third and later research questions accessible after answering the first two", async () => {
  const questions = Array.from({ length: 6 }, (_, i) => ({
    ...q,
    key: `question-${i}`,
    prompt: `Question ${i + 1}`,
    answer: i < 2 ? [1344] : null,
  }));
  vi.mocked(getLab).mockResolvedValue(LabSchema.parse({ ...data, questions }));
  mount(<PostgameReview />);
  fireEvent.click(await screen.findByText("Review (4)"));
  expect(screen.getByRole("dialog", { name: "Question 3" })).toBeTruthy();
});
