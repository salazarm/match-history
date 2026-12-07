import { Context, Data } from "effect";
import type { z } from "zod";

export const ApiTransport = Context.Reference<typeof fetch>("MatchHistory/ApiTransport", {
  defaultValue: () => (input, init) => globalThis.fetch(input, init),
});

export class BackendUnavailable extends Data.TaggedError("BackendUnavailable")<{
  path: string;
  cause: unknown;
  message: string;
}> {}
export class HttpRejection extends Data.TaggedError("HttpRejection")<{
  path: string;
  status: number;
  message: string;
}> {}
export class MalformedJson extends Data.TaggedError("MalformedJson")<{
  path: string;
  cause: unknown;
  message: string;
}> {}
export class InvalidResponse extends Data.TaggedError("InvalidResponse")<{
  path: string;
  cause: z.ZodError;
  message: string;
}> {}
