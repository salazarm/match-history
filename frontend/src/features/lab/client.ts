import { Effect } from "effect";
import { request } from "../../api/client";
import { type LabCommand, LabSchema } from "./schema";
export const getLab = (signal?: AbortSignal, latest = false) =>
  Effect.runPromise(request(latest ? "/api/decoder-lab/latest" : "/api/decoder-lab", LabSchema), {
    signal,
  });
export const updateLab = (command: LabCommand) =>
  Effect.runPromise(
    request("/api/decoder-lab", LabSchema, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(command),
    }),
  );
