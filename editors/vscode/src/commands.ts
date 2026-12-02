import * as path from "path";

export type CommandKind =
  | "bootstrap"
  | "build"
  | "run"
  | "test"
  | "coverage"
  | "inspect"
  | "deps"
  | "toolchainInfo"
  | "configure"
  | "clean";

export const commandKinds: CommandKind[] = [
  "bootstrap",
  "build",
  "run",
  "test",
  "coverage",
  "inspect",
  "deps",
  "toolchainInfo",
  "configure",
  "clean",
];

export function commandArguments(kind: CommandKind, workspaceRoot: string): string[] {
  switch (kind) {
    case "bootstrap":
      return ["bootstrap", "--warmup"];
    case "build":
      return [
        "build",
        "--compile-commands-output",
        path.join(workspaceRoot, "compile_commands.json"),
      ];
    case "run":
      return ["run"];
    case "test":
      return ["test", "--junit-xml", path.join(workspaceRoot, "test-results.xml")];
    case "coverage":
      return [
        "test",
        "--coverage-report",
        path.join(workspaceRoot, "coverage"),
        "--junit-xml",
        path.join(workspaceRoot, "test-results.xml"),
      ];
    case "inspect":
      return ["inspect"];
    case "deps":
      return ["deps"];
    case "toolchainInfo":
      return ["toolchain", "info"];
    case "configure":
      return ["vscode", workspaceRoot];
    case "clean":
      return ["clean"];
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
