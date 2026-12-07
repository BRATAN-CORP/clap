import * as path from "path";

function profileArguments(profile?: string): string[] {
  return profile ? ["--profile", profile] : [];
}

export type CommandKind =
  | "bootstrap"
  | "build"
  | "analyze"
  | "doctor"
  | "run"
  | "test"
  | "coverage"
  | "inspect"
  | "deps"
  | "toolchainInfo"
  | "configure"
  | "clean"
  | "watchRun"
  | "sync"
  | "dist"
  | "install"
  | "update";

export const commandKinds: CommandKind[] = [
  "bootstrap",
  "build",
  "analyze",
  "doctor",
  "run",
  "test",
  "coverage",
  "inspect",
  "deps",
  "sync",
  "toolchainInfo",
  "configure",
  "clean",
  "dist",
  "install",
  "update",
];

export function commandArguments(kind: CommandKind, workspaceRoot: string, profile?: string): string[] {
  switch (kind) {
    case "bootstrap":
      return ["bootstrap", "--warmup"];
    case "build":
      return [
        "build",
        "--compile-commands-output",
        path.join(workspaceRoot, "compile_commands.json"),
        ...profileArguments(profile),
      ];
    case "analyze":
      return ["build", "--analyze", ...profileArguments(profile)];
    case "doctor":
      return ["doctor"];
    case "run":
      return ["run", ...profileArguments(profile)];
    case "watchRun":
      return ["run", "--watch", ...profileArguments(profile)];
    case "test":
      return ["test", "--junit-xml", path.join(workspaceRoot, "test-results.xml"), ...profileArguments()];
    case "coverage":
      return [
        "test",
        "--coverage-report",
        path.join(workspaceRoot, "coverage"),
        "--junit-xml",
        path.join(workspaceRoot, "test-results.xml"),
        ...profileArguments(profile),
      ];
    case "inspect":
      return ["inspect"];
    case "deps":
      return ["deps"];
    case "sync":
      return ["sync"];
    case "toolchainInfo":
      return ["toolchain", "info"];
    case "configure":
      return ["vscode", workspaceRoot];
    case "clean":
      return ["clean"];
    case "dist":
      return ["dist", ...profileArguments(profile)];
    case "install":
      return ["install", ...profileArguments(profile)];
    case "update":
      return ["update"];
  }
}

export function displayCommand(executable: string, args: string[]): string {
  return [executable, ...args]
    .map((part) => (/^[A-Za-z0-9_@%+=:,./\\-]+$/.test(part) ? part : JSON.stringify(part)))
    .join(" ");
}

export interface InspectMetadata {
  project?: {
    sources?: unknown;
    output?: unknown;
  };
}

export function inspectSummary(metadata: InspectMetadata): { count: number; output?: string } {
  const project = metadata.project ?? {};
  const sources = Array.isArray(project.sources) ? project.sources : [];
  return {
    count: sources.length,
    output: typeof project.output === "string" ? project.output : undefined,
  };
}

export function parseAddIncludeHint(stdout: string): string | undefined {
  try {
    const parsed = JSON.parse(stdout);
    if (typeof parsed.include_hint === "string" && parsed.include_hint.length > 0) {
      return parsed.include_hint;
    }
  } catch {}
  return undefined;
}
