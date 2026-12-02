export type DiagnosticSeverityName = "error" | "warning" | "note";

export interface ParsedCompilerDiagnostic {
  file: string;
  line: number;
  column: number;
  severity: DiagnosticSeverityName;
  message: string;
}

const ANSI_PATTERN = /[\u001b\u009b][[\]()#;?]*(?:(?:(?:[a-zA-Z\d]*(?:;[a-zA-Z\d]*)*)?\u0007)|(?:(?:\d{1,4}(?:;\d{0,4})*)?[\dA-PR-TZcf-nq-uy=><~]))/g;
const DIAGNOSTIC_PATTERN = /^(.+?):(\d+)(?::(\d+))?:\s*(fatal error|error|warning|note):\s*(.*)$/;

export function stripAnsi(text: string): string {
  return text.replace(ANSI_PATTERN, "");
}

export function parseCompilerDiagnostics(text: string): ParsedCompilerDiagnostic[] {
  const diagnostics: ParsedCompilerDiagnostic[] = [];
  for (const rawLine of stripAnsi(text).split(/\r?\n/)) {
    const match = DIAGNOSTIC_PATTERN.exec(rawLine.trim());
    if (!match) {
      continue;
    }
    const line = Number.parseInt(match[2], 10);
    const column = match[3] ? Number.parseInt(match[3], 10) : 1;
    if (!Number.isFinite(line) || line < 1 || !Number.isFinite(column) || column < 1) {
      continue;
    }
    diagnostics.push({
      file: match[1],
      line,
      column,
      severity: match[4] === "warning" ? "warning" : match[4] === "note" ? "note" : "error",
      message: match[5],
    });
  }
  return diagnostics;
}
