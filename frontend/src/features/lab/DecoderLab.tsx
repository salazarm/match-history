import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { getLab, updateLab } from "../../api/client";
import { useCatalog } from "../../api/resources";
import type { Catalog, MatchData } from "../../domain/model";
import type { Answer, LabCommand, Question } from "./schema";
import "./lab.css";

function useLab(latest = false) {
  const client = useQueryClient();
  const queryKey = ["decoder-lab", latest];
  const query = useQuery({
    queryKey,
    queryFn: ({ signal }) => getLab(signal, latest),
    retry: false,
    refetchInterval: (snapshot) => (snapshot.state.data?.busy ? 2500 : 20000),
  });
  const predictions = query.data?.predictions;
  useEffect(() => {
    if (!predictions) return;
    client.setQueriesData<MatchData>({ queryKey: ["match"] }, (match) => {
      if (!match) return match;
      const localGrants = predictions[match.matchId] ?? [];
      return JSON.stringify(match.localGrants ?? []) === JSON.stringify(localGrants)
        ? match
        : { ...match, localGrants };
    });
  }, [client, predictions]);
  const mutation = useMutation({
    mutationFn: (command: LabCommand) => updateLab(command),
    onMutate: () => client.cancelQueries({ queryKey }),
    onSuccess: (data) => {
      client.setQueryData(queryKey, data);
      client.setQueryData(["decoder-lab", !latest], data);
    },
  });
  const [active, open] = useState<Question | null>(null);
  function save(command: LabCommand) {
    mutation.mutate(command, { onSuccess: () => open(null) });
  }
  return { query, mutation, save, active, open };
}
type Lab = ReturnType<typeof useLab>;
function label(catalog: Catalog | undefined, id: number) {
  return catalog?.augments[String(id)]?.name ?? `Augment ${id}`;
}
function description(q: Question, catalog?: Catalog) {
  const v = q.answer;
  if (v === null) return "Unanswered";
  if (v === "skip") return "Skipped";
  if (Array.isArray(v)) return v.map((id) => label(catalog, id)).join(", ");
  if (typeof v === "boolean") return v ? "Yes" : "No";
  return v.toLocaleString();
}

function Review({ lab, q }: { lab: Lab; q: Question }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const catalog = useCatalog().data;
  const [search, setSearch] = useState("");
  const [value, setValue] = useState<Answer>(q.answer === "skip" ? null : q.answer);
  const selected = Array.isArray(value) ? value : [];
  const limit = q.count ?? q.choices?.length ?? 1;
  useEffect(() => {
    const node = dialog.current;
    node?.showModal();
    return () => node?.close();
  }, []);
  const options = Object.entries(catalog?.augments ?? {})
    .filter(
      ([id, entry]) =>
        (q.choices ||
          q.suggested.includes(+id) ||
          selected.includes(+id) ||
          (!/^(?:[?]+|Augment [0-9]+)$/.test(entry.name) &&
            !(+id < 1000 && catalog?.augments[String(+id + 1000)]?.name === entry.name))) &&
        (q.choices
          ? q.choices.includes(Number(id))
          : q.rarity
            ? entry.rarity === q.rarity
            : ["silver", "gold", "prismatic"].includes(entry.rarity ?? "")) &&
        (selected.includes(Number(id)) ||
          entry.name.toLowerCase().includes(search.trim().toLowerCase())),
    )
    .sort(
      ([a, x], [b, y]) =>
        Number(q.suggested.includes(+b)) - Number(q.suggested.includes(+a)) ||
        x.name.localeCompare(y.name),
    );
  const valid = Array.isArray(value)
    ? value.length > 0 && (!q.count || value.length === q.count)
    : value !== null &&
      value !== "skip" &&
      (typeof value !== "number" || (Number.isInteger(value) && value >= 0 && value <= 10000000));
  function answer(next: Answer) {
    lab.save({ action: "answer", key: q.key, value: next });
  }
  return (
    <dialog
      ref={dialog}
      className="lab-review"
      aria-labelledby="review-title"
      onCancel={(e) => {
        e.preventDefault();
        lab.open(null);
      }}
    >
      <div className="lab-row">
        <small>
          {q.champion} · {new Date(q.played).toLocaleString()}
        </small>
        <button type="button" onClick={() => lab.open(null)}>
          Close
        </button>
      </div>
      <h2 id="review-title">{q.prompt}</h2>
      <fieldset disabled={lab.mutation.isPending}>
        {q.kind === "number" ? (
          <label>
            Damage shown on the item tooltip{" "}
            <input
              type="number"
              min={0}
              max={10000000}
              value={typeof value === "number" ? value : ""}
              onChange={(e) => setValue(e.target.value === "" ? null : e.target.valueAsNumber)}
            />
          </label>
        ) : q.kind === "yesno" ? (
          <div className="lab-row">
            {[true, false].map((v) => (
              <button
                type="button"
                key={String(v)}
                aria-pressed={value === v}
                onClick={() => setValue(v)}
              >
                {v ? "Yes" : "No"}
              </button>
            ))}
          </div>
        ) : (
          <>
            {q.kind === "grant" && (
              <input
                type="search"
                aria-label="Find an augment"
                placeholder="Find an augment"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            )}
            <p>
              {q.count ? `Choose ${q.count}` : "Choose all that apply"} · {selected.length} selected
            </p>
            <div className="lab-choices">
              {options.map(([key, entry]) => {
                const id = Number(key);
                const icon = entry.icon?.replace(/^assets\//, "/assets/");
                return (
                  <button
                    key={key}
                    type="button"
                    aria-pressed={selected.includes(id)}
                    disabled={limit > 1 && selected.length >= limit && !selected.includes(id)}
                    onClick={() =>
                      setValue(
                        selected.includes(id)
                          ? selected.filter((i) => i !== id)
                          : limit === 1
                            ? [id]
                            : [...selected, id],
                      )
                    }
                  >
                    {icon?.startsWith("/assets/") && (
                      <img alt="" width="30" height="30" src={icon} />
                    )}
                    <span>
                      {entry.name}
                      {q.suggested.includes(id) && <small>Suggested from other games</small>}
                    </span>
                  </button>
                );
              })}
              {!options.length && (
                <p>{catalog ? "No matching augments" : "Waiting for augment data"}</p>
              )}
            </div>
          </>
        )}
        <p>Your answer stays in this library. You can change it in Decoder Lab.</p>
        {lab.mutation.isError && <p role="alert">Could not save. Try again.</p>}
        <div className="lab-row">
          <button type="button" disabled={!valid} onClick={() => answer(value)}>
            Save answer
          </button>
          <button type="button" onClick={() => answer("skip")}>
            I don’t remember
          </button>
          {q.answer !== null && (
            <button type="button" onClick={() => answer(null)}>
              Clear answer
            </button>
          )}
        </div>
      </fieldset>
    </dialog>
  );
}

export function PostgameReview() {
  const lab = useLab(true);
  const data = lab.query.data;
  const recent =
    data?.questions.filter((q) => q.match === data.latest && !q.dismissed).slice(0, 2) ?? [];
  const next = recent.find((q) => q.answer === null);
  if (!data?.enabled || (!next && !lab.active)) return null;
  return (
    <>
      {next && (
        <div className="lab-banner lab-row">
          <div>
            <strong>Help improve match analysis · {next.champion}</strong>
            <small>{next.prompt}</small>
          </div>
          <button type="button" onClick={() => lab.open(next)}>
            Review ({recent.filter((q) => q.answer === null).length})
          </button>
          <button
            type="button"
            disabled={lab.mutation.isPending}
            onClick={() => lab.save({ action: "dismiss", match: next.match })}
          >
            Dismiss
          </button>
          {lab.mutation.isError && !lab.active && (
            <span role="alert">Could not save. Try again.</span>
          )}
        </div>
      )}
      {lab.active && <Review lab={lab} q={lab.active} />}
    </>
  );
}

export function DecoderLab() {
  const lab = useLab();
  const data = lab.query.data;
  const catalog = useCatalog().data;
  const [filter, setFilter] = useState("open");
  const [search, setSearch] = useState("");
  const [conflicts, showConflicts] = useState(false);
  const models =
    data?.models.filter(
      (m) =>
        (conflicts || !m.conflicts) &&
        label(catalog, m.augment).toLowerCase().includes(search.toLowerCase()),
    ) ?? [];
  return (
    <section className="decoder-lab" aria-label="Decoder Lab">
      <small>DEVELOPER</small>
      <h3>Decoder Lab</h3>
      <p>
        Help identify effects in replays. Answers and observations stay in this library. Suggestions
        never change verified game totals.
      </p>
      {lab.query.isPending && <p role="status">Loading local evidence…</p>}
      {lab.query.isError && (
        <button type="button" onClick={() => void lab.query.refetch()}>
          Retry loading local evidence
        </button>
      )}
      {data && (
        <>
          <div className="lab-row">
            <label>
              <input
                type="checkbox"
                checked={data.enabled}
                disabled={lab.mutation.isPending}
                onChange={(e) => lab.save({ action: "enabled", value: e.target.checked })}
              />{" "}
              Ask after games
            </label>
            <button
              type="button"
              disabled={data.busy || lab.mutation.isPending}
              onClick={() => lab.save({ action: "scan" })}
            >
              {data.busy ? "Reading replays…" : "Review last 30 games"}
            </button>
          </div>
          {data.failures > 0 && (
            <p role="status">{data.failures} observations could not be read.</p>
          )}
          {lab.mutation.isError && !lab.active && <p role="alert">Could not save. Try again.</p>}
          <details open>
            <summary>
              Match questions · {data.questions.filter((q) => q.answer === null).length} unanswered
            </summary>
            <select
              aria-label="Question status"
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
            >
              <option value="open">Unanswered</option>
              <option value="saved">Saved answers</option>
              <option value="skip">Skipped</option>
            </select>
            <div className="lab-list">
              {data.questions
                .filter(
                  (q) =>
                    filter ===
                    (q.answer === null ? "open" : q.answer === "skip" ? "skip" : "saved"),
                )
                .map((q) => (
                  <div className="lab-row" key={q.key}>
                    <div>
                      <Link to={`/matches/${q.match}.html`}>
                        {q.champion} · {new Date(q.played).toLocaleString()}
                      </Link>
                      <p>{q.prompt}</p>
                      <small>{description(q, catalog)}</small>
                      {q.check && <p>{q.check}</p>}
                    </div>
                    <button type="button" onClick={() => lab.open(q)}>
                      {q.answer === null ? "Review" : "Edit"}
                    </button>
                  </div>
                ))}
            </div>
          </details>
          <details>
            <summary>Patch compatibility · {Object.keys(data.coverage).length} builds</summary>
            <p>
              Games with observations. A missing observation can mean the effect never occurred or
              the decoder lacks support.
            </p>
            {Object.entries(data.coverage).map(([build, counts]) => (
              <div key={build}>
                <strong>
                  {build} · {counts.Games} games
                </strong>
                {Object.entries(counts)
                  .filter(([k]) => k !== "Games")
                  .map(([name, n]) => (
                    <div key={name} className="lab-row">
                      <span>{name}</span>
                      <span>
                        {n} / {counts.Games}
                      </span>
                    </div>
                  ))}
              </div>
            ))}
          </details>
          <details>
            <summary>Item counters · {data.items.length} candidates</summary>
            <p>
              Compare your tooltip readings against replay damage totals. Candidates need matching
              readings from at least two champions.
            </p>
            {data.items.map((item) => (
              <div className="lab-row" key={item.name + item.build + item.signal}>
                <div>
                  {item.name}
                  <small>
                    {item.build} · {item.signal}
                  </small>
                </div>
                {item.support} matching · {item.conflicts} conflicting
              </div>
            ))}
          </details>
          <details>
            <summary>
              Effect fingerprints · {data.models.filter((m) => !m.conflicts).length} candidates
              without conflicts
            </summary>
            <p>
              Each candidate pairs effects seen together on multiple champions. A shared effect
              alone cannot prove its source.
            </p>
            <div className="lab-row">
              <input
                type="search"
                aria-label="Find a fingerprint"
                placeholder="Search augment"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
              <label>
                <input
                  type="checkbox"
                  checked={conflicts}
                  onChange={(e) => showConflicts(e.target.checked)}
                />{" "}
                Include conflicts
              </label>
            </div>
            <div className="lab-list">
              {models.map((m) => (
                <details key={m.build + m.signal + m.augment}>
                  <summary>
                    {label(catalog, m.augment)} · {m.support} supporting · {m.conflicts} conflicting
                  </summary>
                  <small>
                    {m.build} · {m.signal}
                  </small>
                  {Object.entries(m.matches).map(([id, name]) => (
                    <Link key={id} to={`/matches/${id}.html`}>
                      {name} · {id}
                    </Link>
                  ))}
                  {m.against.map((id) => (
                    <Link key={id} to={`/matches/${id}.html`}>
                      Conflict · {id}
                    </Link>
                  ))}
                </details>
              ))}
            </div>
          </details>
        </>
      )}
      {lab.active && <Review lab={lab} q={lab.active} />}
    </section>
  );
}
