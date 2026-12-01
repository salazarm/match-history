import babel from "@rolldown/plugin-babel";
import react, { reactCompilerPreset } from "@vitejs/plugin-react";
import type { LoggerEvent } from "babel-plugin-react-compiler";
import { defineConfig } from "vitest/config";

const compilation = new Map<string, LoggerEvent[]>();
const sourceFile = (filename: string | null) =>
  filename?.replaceAll("\\", "/").split("/frontend/")[1]?.split("?")[0];

export default defineConfig({
  plugins: [
    react(),
    babel({
      presets: [
        reactCompilerPreset({
          target: "19",
          logger: {
            logEvent(filename, event) {
              const file = sourceFile(filename);
              if (!file || file.includes(".test.") || !file.startsWith("src/")) return;
              const events = compilation.get(file) ?? [];
              events.push(event);
              compilation.set(file, events);
            },
          },
        }),
      ],
    }),
    {
      name: "verify-react-compiler",
      buildStart() {
        compilation.clear();
      },
      generateBundle() {
        for (const id of this.getModuleIds()) {
          const file = sourceFile(id);
          if (
            file?.startsWith("src/") &&
            file.endsWith(".tsx") &&
            file !== "src/main.tsx" &&
            !compilation.has(file)
          )
            this.error(`React Compiler did not visit UI module ${file}`);
        }
        const files = [...compilation.entries()]
          .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
          .map(([file, events]) => ({
            file,
            functions: events.filter((event) => event.kind === "CompileSuccess"),
            failures: events.filter((event) =>
              ["CompileError", "CompileSkip", "PipelineError"].includes(event.kind),
            ),
          }));
        const failures = files.flatMap((file) =>
          file.failures.map((event) => ({ file: file.file, event })),
        );
        if (failures.length)
          this.error(
            `React Compiler skipped application code:\n${JSON.stringify(failures, null, 2)}`,
          );
        if (!files.some((file) => file.functions.length))
          this.error("React Compiler did not optimize any application code");
        this.emitFile({
          type: "asset",
          fileName: "react-compiler-report.json",
          source: JSON.stringify(files, null, 2),
        });
        this.info(
          `React Compiler optimized ${files.reduce((count, file) => count + file.functions.length, 0)} functions across ${files.length} source files`,
        );
      },
    },
  ],
  base: "/renderer/",
  build: {
    manifest: true,
    outDir: "../renderer",
    emptyOutDir: true,
    sourcemap: true,
    rolldownOptions: {
      output: { codeSplitting: { groups: [{ name: "vendor", test: /node_modules/ }] } },
    },
  },
  server: {
    proxy: {
      "/api": "http://127.0.0.1:8766",
      "/cache": "http://127.0.0.1:8766",
      "/assets": "http://127.0.0.1:8766",
    },
  },
  test: { environment: "jsdom", globals: true, setupFiles: ["./src/test-setup.ts"] },
});
