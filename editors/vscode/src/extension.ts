import * as cp from "child_process";
import * as path from "path";
import * as vscode from "vscode";
import { commandArguments, commandKinds, CommandKind, displayCommand, inspectSummary, parseAddIncludeHint } from "./commands";

function configuredProfile(): string {
  return vscode.workspace.getConfiguration("clap").get<string>("profile", "");
}
import { parseCompilerDiagnostics, ParsedCompilerDiagnostic } from "./diagnostics";
import { terminateProcessTree } from "./processes";
import { registerTestController } from "./testing";

let output: vscode.OutputChannel;
let status: vscode.StatusBarItem;
let compilerDiagnostics: vscode.DiagnosticCollection;
let statusRefreshTimer: NodeJS.Timeout | undefined;
interface ActiveExecution {
  kind: CommandKind;
  child: cp.ChildProcess;
  cancellationRequested: boolean;
}

const activeExecutions = new Map<string, ActiveExecution>();

function workspaceFolder(): vscode.WorkspaceFolder {
  const folders = vscode.workspace.workspaceFolders;
  if (!folders?.length) {
    throw new Error("Open a workspace folder before running CLAP commands.");
  }
  const active = vscode.window.activeTextEditor?.document.uri;
  if (active) {
    const containing = vscode.workspace.getWorkspaceFolder(active);
    if (containing) {
      return containing;
    }
  }
  return folders[0];
}

function workspaceRoot(): string {
  return workspaceFolder().uri.fsPath;
}

function executablePath(): string {
  return vscode.workspace
    .getConfiguration("clap")
    .get<string>("executablePath", "clap");
}

function runInIntegratedTerminal(): boolean {
  return vscode.workspace
    .getConfiguration("clap")
    .get<boolean>("runInTerminal", true);
}

function terminalQuote(value: string): string {
  if (process.platform === "win32") {
    return `'${value.replace(/'/g, "''")}'`;
  }
  return `'${value.replace(/'/g, `'\''`)}'`;
}

function showStatus(visible: boolean): void {
  if (!vscode.workspace.getConfiguration("clap").get<boolean>("showStatusBar", true)) {
    visible = false;
  }
  if (visible) {
    status.show();
  } else {
    status.hide();
  }
}

function showRunningStatus(kind: CommandKind): void {
  let prefix = "";
  try {
    const folders = vscode.workspace.workspaceFolders ?? [];
    if (folders.length > 1) {
      prefix = `${workspaceFolder().name}: `;
    }
  } catch {
    prefix = "";
  }
  status.text = `$(sync~spin) ${prefix}CLAP ${kind}`;
  status.tooltip = `CLAP ${kind} is running. Click to cancel it.`;
  status.command = "clap.cancel";
  status.show();
}

function scheduleStatusRefresh(): void {
  if (statusRefreshTimer) {
    clearTimeout(statusRefreshTimer);
  }
  statusRefreshTimer = setTimeout(() => {
    statusRefreshTimer = undefined;
    void refreshStatus(false);
  }, 300);
}


function diagnosticSeverity(item: ParsedCompilerDiagnostic): vscode.DiagnosticSeverity {
  if (item.severity === "warning") {
    return vscode.DiagnosticSeverity.Warning;
  }
  if (item.severity === "note") {
    return vscode.DiagnosticSeverity.Information;
  }
  return vscode.DiagnosticSeverity.Error;
}

function publishCompilerDiagnostics(root: string, text: string): void {
  const grouped = new Map<string, vscode.Diagnostic[]>();
  for (const item of parseCompilerDiagnostics(text)) {
    const file = path.isAbsolute(item.file)
      ? item.file
      : path.resolve(root, item.file);
    const line = Math.max(0, item.line - 1);
    const column = Math.max(0, item.column - 1);
    const range = new vscode.Range(line, column, line, column + 1);
    const diagnostic = new vscode.Diagnostic(range, item.message, diagnosticSeverity(item));
    diagnostic.source = "clap";
    const key = vscode.Uri.file(file).toString();
    const existing = grouped.get(key) ?? [];
    existing.push(diagnostic);
    grouped.set(key, existing);
  }
  for (const [key, items] of grouped) {
    compilerDiagnostics.set(vscode.Uri.parse(key), items);
  }
}

function clearCompilerDiagnostics(root: string): void {
  const rootWithSeparator = root.endsWith(path.sep) ? root : root + path.sep;
  compilerDiagnostics.forEach((uri) => {
    if (uri.fsPath === root || uri.fsPath.startsWith(rootWithSeparator)) {
      compilerDiagnostics.delete(uri);
    }
  });
}

function cancelExecution(root: string, execution: ActiveExecution): boolean {
  execution.cancellationRequested = true;
  output.appendLine(`Cancellation requested for CLAP ${execution.kind} in ${root}.`);
  terminateProcessTree(execution.child);
  return true;
}

function cancelActiveCommand(): boolean {
  if (!activeExecutions.size) {
    void vscode.window.showInformationMessage("No CLAP command is currently running.");
    return false;
  }
  if (activeExecutions.size === 1) {
    const [root, execution] = activeExecutions.entries().next().value as [string, ActiveExecution];
    return cancelExecution(root, execution);
  }
  let root: string;
  try {
    root = workspaceRoot();
  } catch {
    root = "";
  }
  const execution = activeExecutions.get(root);
  if (!execution) {
    void vscode.window.showInformationMessage(
      "Several CLAP commands are running; activate an editor in the workspace to cancel.",
    );
    return false;
  }
  return cancelExecution(root, execution);
}


interface ProjectTemplateChoice extends vscode.QuickPickItem {
  template: string;
}

async function initProject(): Promise<boolean> {
  let root: string;
  try {
    root = workspaceRoot();
  } catch (error) {
    void vscode.window.showErrorMessage((error as Error).message);
    return false;
  }

  const choices: ProjectTemplateChoice[] = [
    { label: "C executable", description: "c", template: "c" },
    { label: "C++ executable", description: "cpp", template: "cpp" },
    { label: "Mixed C/C++ executable", description: "mixed", template: "mixed" },
    { label: "C library", description: "library", template: "library" },
    { label: "multi-target workspace", description: "multi — library plus executables linking it, the real-project layout", template: "multi" },
    { label: "CMake executable", description: "cmake", template: "cmake" },
    { label: "CMake library", description: "cmake-library", template: "cmake-library" },
    { label: "Direct test project", description: "test", template: "test" },
    { label: "doctest test project", description: "doctest", template: "doctest" },
    { label: "greatest test project", description: "greatest", template: "greatest" },
    { label: "sokol game", description: "game — windowed sokol graphics, cross-compiles to windows", template: "game" },
    { label: "raylib game", description: "raylib-game — playable paddle game, full library from source", template: "raylib-game" },
    { label: "Dear ImGui app", description: "imgui-app — canonical desktop UI stack", template: "imgui-app" },
    { label: "OpenGL app", description: "opengl-app — glfw + OpenGL 3.3 triangle", template: "opengl-app" },
    { label: "browser wasm game", description: "wasm-game — snake in the browser, all game logic in C", template: "wasm-game" },
    { label: "browser wasm pong", description: "wasm-pong — pong in the browser, continuous physics in fixed-point C", template: "wasm-pong" },
    { label: "browser wasm breakout", description: "wasm-breakout — breakout in the browser, the tile map as data in fixed-point C", template: "wasm-breakout" },
    { label: "browser wasm tetris", description: "wasm-tetris — tetris in the browser, pieces as rotation bitmaps in C", template: "wasm-tetris" },
    { label: "browser wasm invaders", description: "wasm-invaders — space invaders in the browser, destructible shields in C", template: "wasm-invaders" },
    { label: "browser wasm asteroids", description: "wasm-asteroids — vector asteroids in the browser, inertia and a torus world in C", template: "wasm-asteroids" },
    { label: "browser wasm synth", description: "wasm-synth — the keyboard is the instrument: a piano in C, tone() per key, pentatonic attract", template: "wasm-synth" },
    { label: "browser wasm simon", description: "wasm-simon — the memory machine: four pads, four tones, the sequence is the game", template: "wasm-simon" },
    { label: "browser wasm maze", description: "wasm-maze — the chase machine: four ghost personalities in forty lines, tile-constrained continuous movement", template: "wasm-maze" },
    { label: "browser wasm racer", description: "wasm-racer — the road machine: pseudo-3d scanline projection, curves as accumulated bending, traffic is not decoration", template: "wasm-racer" },
    { label: "browser wasm lander", description: "wasm-lander — the physics machine: gravity, thrust and fuel in fixed point, the oldest game in the arcade", template: "wasm-lander" },
    { label: "browser wasm dungeon", description: "wasm-dungeon — the memory machine: procgen rooms and corridors, the fog of war, depth as the score", template: "wasm-dungeon" },
    { label: "browser wasm crossing", description: "wasm-crossing — the timing machine: lanes as data-driven conveyors, the world moves without you", template: "wasm-crossing" },
    { label: "browser wasm platform", description: "wasm-platform — the jump machine: the arc is designed not derived, coyote time, input buffering, asymmetric gravity", template: "wasm-platform" },
    { label: "browser wasm shmup", description: "wasm-shmup — the scroll machine: the camera never waits, the hitbox is smaller than the sprite, bullets from a fixed pool", template: "wasm-shmup" },
    { label: "browser wasm plasma", description: "wasm-plasma — the demoscene machine: the framebuffer is the canvas, sines through lookup tables, interference as art", template: "wasm-plasma" },
    { label: "browser wasm missile", description: "wasm-missile — the prediction machine: aim at where it will be, the blast is the weapon, cannot be won only lasted", template: "wasm-missile" },
    { label: "browser wasm boulder", description: "wasm-boulder — the mountain is a cellular automaton: scan order is the physics, gravity the enemy, time the weapon", template: "wasm-boulder" },
    { label: "browser wasm lightcycle", description: "wasm-lightcycle — the arena is memory: the trail is the game state, the enemy a survival heuristic in forty lines", template: "wasm-lightcycle" },
    { label: "browser wasm sokoban", description: "wasm-sokoban — the machine with no clock: pure thought, edge-triggered verbs, deadlock grief, undo as memory", template: "wasm-sokoban" },
    { label: "browser wasm qix", description: "wasm-qix — you own what you enclose: territory as a flood fill, the drawn line as the vulnerability window", template: "wasm-qix" },
    { label: "browser wasm centipede", description: "wasm-centipede — the enemy is a data structure: a sequence cut in half is two sequences, the maze editable by both sides", template: "wasm-centipede" },
  ];
  const choice = await vscode.window.showQuickPick(choices, {
    title: "Create a CLAP project",
    placeHolder: "Select a project template",
  });
  if (!choice) {
    return false;
  }

  const defaultTarget = path.join(root, `clap-${choice.template}-project`);
  const enteredTarget = await vscode.window.showInputBox({
    title: `Create ${choice.label}`,
    prompt: "Project directory; relative paths are resolved inside the active workspace folder",
    value: defaultTarget,
  });
  if (!enteredTarget) {
    return false;
  }
  const target = path.isAbsolute(enteredTarget) ? enteredTarget : path.resolve(root, enteredTarget);
  const executable = executablePath();
  const args = ["init", "--template", choice.template, target];
  output.appendLine(`$ ${displayCommand(executable, args)}`);
  output.show(true);

  return new Promise<boolean>((resolve) => {
    const child = cp.spawn(executable, args, {
      cwd: root,
      env: process.env,
      shell: false,
      windowsHide: true,
    });
    child.stdout.on("data", (data: Buffer) => output.append(data.toString()));
    child.stderr.on("data", (data: Buffer) => output.append(data.toString()));
    child.on("error", (error: NodeJS.ErrnoException) => {
      const detail = error.code === "ENOENT"
        ? `CLAP executable not found: ${executable}. Install clap-compiler or set clap.executablePath.`
        : `Could not start CLAP: ${error.message}`;
      output.appendLine(detail);
      void vscode.window.showErrorMessage(detail);
      resolve(false);
    });
    child.on("close", (code) => {
      output.appendLine("");
      if (code !== 0) {
        void vscode.window.showErrorMessage(`CLAP init failed with exit code ${code}.`);
        resolve(false);
        return;
      }
      void refreshStatus(false);
      void vscode.window.showInformationMessage(`Created CLAP project in ${target}.`, "Open Folder").then((selection) => {
        if (selection) {
          void vscode.commands.executeCommand("vscode.openFolder", vscode.Uri.file(target), { forceNewWindow: true });
        }
      });
      resolve(true);
    });
  });
}

async function adoptProject(): Promise<boolean> {
  let root: string;
  try {
    root = workspaceRoot();
  } catch (error) {
    void vscode.window.showErrorMessage((error as Error).message);
    return false;
  }
  const executable = executablePath();
  const args = ["init", "--adopt", "."];
  output.appendLine(`$ ${displayCommand(executable, args)}`);
  output.show(true);

  return new Promise<boolean>((resolve) => {
    const child = cp.spawn(executable, args, {
      cwd: root,
      env: process.env,
      shell: false,
      windowsHide: true,
    });
    child.stdout.on("data", (data: Buffer) => output.append(data.toString()));
    child.stderr.on("data", (data: Buffer) => output.append(data.toString()));
    child.on("error", (error: NodeJS.ErrnoException) => {
      const detail = error.code === "ENOENT"
        ? `CLAP executable not found: ${executable}. Install clap-compiler or set clap.executablePath.`
        : `Could not start CLAP: ${error.message}`;
      output.appendLine(detail);
      void vscode.window.showErrorMessage(detail);
      resolve(false);
    });
    child.on("close", (code) => {
      output.appendLine("");
      if (code !== 0) {
        void vscode.window.showErrorMessage(`CLAP adopt failed with exit code ${code} — the workspace may already have clap.toml or contain no C/C++ sources.`);
        resolve(false);
        return;
      }
      void refreshStatus(false);
      void vscode.window.showInformationMessage("Adopted the workspace sources into clap.toml — review the sources list.");
      resolve(true);
    });
  });
}

async function queryRegistry(
  executable: string,
  fallback: { label: string; description: string }[],
): Promise<{ label: string; description: string }[]> {
  return new Promise((resolve) => {
    const child = cp.spawn(executable, ["add", "--json"], { timeout: 15000 });
    let stdout = "";
    child.stdout.on("data", (chunk) => {
      stdout += chunk.toString();
    });
    const finish = () => {
      try {
        const parsed = JSON.parse(stdout);
        if (Array.isArray(parsed.curated) && parsed.curated.length > 0) {
          resolve(
            parsed.curated.map((item: { name: string; description: string }) => ({
              label: item.name,
              description: item.description,
            })),
          );
          return;
        }
      } catch {}
      resolve(fallback);
    };
    child.on("close", finish);
    child.on("error", () => resolve(fallback));
  });
}

async function addDependency(): Promise<boolean> {
  let root: string;
  try {
    root = workspaceRoot();
  } catch (error) {
    void vscode.window.showErrorMessage((error as Error).message);
    return false;
  }
  const fallbackRegistry = [
    { label: "argparse", description: "modern C++ argument parser, single header" },
    { label: "argparse-c", description: "cofyc/argparse — command-line parsing for C, no getopt dependency" },
    { label: "cglm", description: "optimized math library for graphics, header-only" },
    { label: "cgltf", description: "glTF 2.0 loader, single-header" },
    { label: "base64", description: "small base64 encode/decode for C" },
    { label: "cjson", description: "ultralightweight JSON parser in C" },
    { label: "cwalk", description: "portable path manipulation for C" },
    { label: "cmp", description: "MessagePack in C" },
    { label: "cute-c2", description: "2D collision detection in one header" },
    { label: "cpp-httplib", description: "C++11 single-header HTTP server and client" },
    { label: "double-conversion", description: "exact binary-decimal floating-point conversion for C++" },
    { label: "doctest", description: "single-header C++ test framework" },
    { label: "dr-flac", description: "FLAC decoding, single header" },
    { label: "dr-mp3", description: "mp3 decoding, single header" },
    { label: "dr-wav", description: "wav loading and writing, single header" },
    { label: "flecs", description: "fast entity component system for C/C++" },
    { label: "fmt", description: "the standard modern C++ formatting library" },
    { label: "fastnoiselite", description: "procedural noise generation for C++, header-only" },
    { label: "greatest", description: "unit testing for C in a single header" },
    { label: "handmademath", description: "game-math for C++ in one header" },
    { label: "par-shapes", description: "procedural mesh generation in one header" },
    { label: "tomlplusplus", description: "the standard TOML parser for C++17" },
    { label: "fast-obj", description: "the fast Wavefront OBJ loader in one header" },
    { label: "inih", description: "simple .INI file parser for C (r63)" },
    { label: "khash", description: "type-generic hash tables for C" },
    { label: "linenoise", description: "minimal readline-style line editing for REPLs and CLIs" },
    { label: "logc", description: "minimal structured logging for C" },
    { label: "lz4", description: "LZ4 extremely fast compression — block format with high-compression variant" },
    { label: "mbedtls", description: "TLS 1.2/1.3 and the full PSA crypto library" },
    { label: "md4c", description: "fast CommonMark-compliant markdown parser" },
    { label: "miniaudio", description: "audio playback/capture in one header" },
    { label: "mongoose", description: "embedded HTTP/WebSocket server and client in two files" },
    { label: "monocypher", description: "NaCl-grade cryptography in two files" },
    { label: "nlohmann-json", description: "JSON for Modern C++, single header" },
    { label: "nuklear", description: "immediate-mode GUI in one header, backend-agnostic" },
    { label: "parson", description: "lightweight JSON parser in C with a mutation API (kgabis/parson)" },
    { label: "optparse", description: "getopt-style option parsing with long options in one header" },
    { label: "picohttpparser", description: "the HTTP parser behind h2o, in two files" },
    { label: "qoi", description: "the Quite OK Image format" },
    { label: "quickjs", description: "QuickJS-NG embeddable JavaScript engine — ES2023 in five translation units" },
    { label: "sds", description: "dynamic strings for C" },
    { label: "raylib", description: "raylib 5.5 — the beginner-friendly game library compiled from source by the pin" },
    { label: "glfw", description: "GLFW 3.4 — multi-platform window/input library compiled from source per platform" },
    { label: "volk", description: "Vulkan meta-loader — loads the driver at runtime, zero link-time setup" },
    { label: "vulkan-headers", description: "official Khronos Vulkan API headers, header-only" },
    { label: "imgui", description: "Dear ImGui 1.93.1 — immediate-mode UI core compiled from source by the pin" },
    { label: "sokol", description: "sokol headers — cross-platform graphics/windowing/audio in single-file C libraries" },
    { label: "sokol-time", description: "cross-platform monotonic timing in one header" },
    { label: "spdlog", description: "fast C++ logging — header-only by default, zero flags" },
    { label: "sqlite", description: "SQLite amalgamation, the whole database in one .c (3.51.1)" },
    { label: "stb-c-lexer", description: "a fast single-file C lexer/tokenizer" },
    { label: "stb-connected-components", description: "incremental grid connectivity for pathfinding" },
    { label: "stb-divide", description: "integer division with explicit rounding modes (floor/trunc/euclid)" },
    { label: "stb-ds", description: "dynamic arrays and hash maps for C" },
    { label: "stb-dxt", description: "DXT1/DXT5 texture compression" },
    { label: "stb-easy-font", description: "tiny bitmap-font text renderer producing quads" },
    { label: "stb-hexwave", description: "bandlimited anti-aliased audio oscillator" },
    { label: "stb-image", description: "image loading (jpeg/png/...)" },
    { label: "stb-image-write", description: "image writing (png/jpg/bmp)" },
    { label: "stb-leakcheck", description: "malloc/free leak reporter with file+line" },
    { label: "stb-perlin", description: "improved Perlin noise 1D/2D/3D + fractal" },
    { label: "stb-rect-pack", description: "rectangle packer for font atlases and sprite sheets" },
    { label: "stb-truetype", description: "font rasterization" },
    { label: "stb-vorbis", description: "ogg vorbis decoding" },
    { label: "termbox2", description: "terminal UI in one header — full-screen TUI; POSIX-only (linux, macos)" },
    { label: "tiny-regex", description: "small portable regex engine for C, ~500 lines" },
    { label: "tinydir", description: "portable directory reading in one header" },
    { label: "tinyexpr", description: "tiny math expression parser/evaluator for C" },
    { label: "tinyobjloader", description: "Wavefront OBJ loading in one .cc" },
    { label: "tinyxml2", description: "the standard small XML parser for C++" },
    { label: "tomlc99", description: "TOML parsing in C — the format clap itself is configured in" },
    { label: "utest", description: "googletest-style unit testing in one header" },
    { label: "utf8", description: "UTF-8 string handling in one header" },
    { label: "uthash", description: "hash tables and linked lists for C structs, header-only" },
    { label: "utf8proc", description: "Unicode normalization and case mapping (utf8proc_NFC family)" },
    { label: "vec", description: "type-generic dynamic arrays for C" },
    { label: "whereami", description: "locate the running executable path portably in two files" },
    { label: "xxhash", description: "xxHash extremely fast hash — XXH64/XXH3 in one translation unit" },
    { label: "wyhash", description: "wyhash — fastest non-cryptographic hash in one header, wyrand PRNG inside" },
    { label: "libyaml", description: "libyaml — the reference YAML parser in C, event-based" },
    { label: "lua", description: "lua 5.4.7 — the classic embeddable scripting runtime, full standard library" },
    { label: "yyjson", description: "the fastest JSON library for C" },
    { label: "zip", description: "zip archive reading and writing in one .c" },
    { label: "zlib", description: "the compression library" },
    { label: "zstd", description: "Zstandard compression — the one-shot API, portable across every target" },
  ];
  const curated = await queryRegistry(executablePath(), fallbackRegistry);
  const urlItem = { label: "$(link) Enter a URL or owner/repo…", description: "pin any archive, or a GitHub repository by shorthand" };
  const pick = await vscode.window.showQuickPick([...curated, urlItem], {
    title: "CLAP: Add Dependency",
    placeHolder: "curated libraries are pinned with a verified hash — or pin anything by URL",
  });
  if (!pick) {
    return false;
  }
  let url: string | undefined;
  if (pick === urlItem) {
    url = await vscode.window.showInputBox({
      title: "CLAP: Add Dependency",
      prompt: "https URL of the archive to pin — or a GitHub shorthand: owner/repo, optionally @tag",
      placeHolder: "cesanta/mongoose@7.9 or https://example.com/lib.tar.gz",
      validateInput: (value) => {
        if (value.startsWith("https://")) {
          return undefined;
        }
        if (/^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+(@[A-Za-z0-9_.-]+)?$/.test(value)) {
          return undefined;
        }
        return "use an https URL or a GitHub shorthand like owner/repo or owner/repo@v1.2";
      },
    });
  } else {
    url = pick.label;
  }
  if (!url) {
    return false;
  }
  const executable = executablePath();
  const args = ["add", url, "--json"];
  output.appendLine(`$ ${displayCommand(executable, args)}`);
  const result = await vscode.window.withProgress(
    { location: vscode.ProgressLocation.Notification, title: `CLAP: adding ${url}…`, cancellable: false },
    () => runAddCapture(executable, args, root),
  );
  if (!result.ok) {
    void vscode.window.showErrorMessage(`clap add ${url} failed — see the CLAP output channel.`);
    return false;
  }
  const hint = parseAddIncludeHint(result.stdout);
  const inserted = await insertIncludeAtCursor(hint);
  if (inserted) {
    void vscode.window.showInformationMessage(`added ${url} — inserted #include <${hint}> at the cursor.`);
  } else if (hint) {
    void vscode.window.showInformationMessage(`added ${url} — use it with #include <${hint}>`);
  } else {
    void vscode.window.showInformationMessage(`added ${url}.`);
  }
  return true;
}

const C_FAMILY_LANGUAGES = new Set(["c", "cpp", "objective-c", "objective-cpp"]);

async function insertIncludeAtCursor(hint: string | undefined): Promise<boolean> {
  if (!hint) {
    return false;
  }
  const editor = vscode.window.activeTextEditor;
  if (!editor || !C_FAMILY_LANGUAGES.has(editor.document.languageId)) {
    return false;
  }
  const line = `#include <${hint}>\n`;
  return editor.edit((edit) => {
    for (const selection of editor.selections) {
      edit.insert(selection.active, line);
    }
  });
}

function runAddCapture(
  executable: string,
  args: string[],
  cwd: string,
): Promise<{ ok: boolean; stdout: string }> {
  return new Promise((resolve) => {
    const child = cp.spawn(executable, args, { cwd, timeout: 300000 });
    let stdout = "";
    let stderr = "";
    child.stdout.on("data", (chunk) => {
      const text = chunk.toString();
      stdout += text;
      output.append(text);
    });
    child.stderr.on("data", (chunk) => {
      const text = chunk.toString();
      stderr += text;
      output.append(text);
    });
    child.on("close", (code) => resolve({ ok: code === 0, stdout: stdout || stderr }));
    child.on("error", (error) => {
      output.appendLine(String(error));
      resolve({ ok: false, stdout: "" });
    });
  });
}

async function runClap(kind: CommandKind, explicitRoot?: string): Promise<boolean> {
  let root: string;
  try {
    root = explicitRoot ?? workspaceRoot();
  } catch (error) {
    void vscode.window.showErrorMessage((error as Error).message);
    return false;
  }

  const running = activeExecutions.get(root);
  if (running) {
    void vscode.window.showInformationMessage(
      `CLAP ${running.kind} is already running in this workspace; wait for it before starting ${kind}.`,
    );
    return false;
  }

  const executable = executablePath();
  const args = commandArguments(kind, root, configuredProfile());
  output.appendLine(`$ ${displayCommand(executable, args)}`);

  if ((kind === "run" && runInIntegratedTerminal()) || kind === "watchRun") {
    const terminalName = kind === "watchRun" ? "CLAP Watch" : "CLAP Run";
    const existing = vscode.window.terminals.find((terminal) => terminal.name === terminalName);
    const terminal = existing ?? vscode.window.createTerminal({ name: terminalName, cwd: root });
    terminal.show(false);
    const commandLine = [executable, ...args].map(terminalQuote).join(" ");
    const invocation = process.platform === "win32" ? `& ${commandLine}` : commandLine;
    terminal.sendText(invocation, true);
    return true;
  }

  output.show(true);

  return vscode.window.withProgress(
    {
      location: vscode.ProgressLocation.Notification,
      title: `CLAP ${kind}`,
      cancellable: true,
    },
    (_progress, token) => new Promise<boolean>((resolve) => {
      clearCompilerDiagnostics(root);
      const captured: Buffer[] = [];
      const child = cp.spawn(executable, args, {
        cwd: root,
        env: process.env,
        shell: false,
        detached: process.platform !== "win32",
        windowsHide: true,
      });
      let startupError = false;
      const execution: ActiveExecution = {
        kind,
        child,
        cancellationRequested: false,
      };
      activeExecutions.set(root, execution);
      showRunningStatus(kind);
      const cancellationSubscription = token.onCancellationRequested(() => {
        cancelExecution(root, execution);
      });
      child.stdout.on("data", (data: Buffer) => {
        captured.push(data);
        output.append(data.toString());
      });
      child.stderr.on("data", (data: Buffer) => {
        captured.push(data);
        output.append(data.toString());
      });
      child.on("error", (error: NodeJS.ErrnoException) => {
        startupError = true;
        const missingExecutable = error.code === "ENOENT";
        const detail = missingExecutable
          ? `CLAP executable not found: ${executable}. Install clap-compiler or set clap.executablePath.`
          : `Could not start CLAP: ${error.message}`;
        output.appendLine(detail);
        if (missingExecutable) {
          void vscode.window.showErrorMessage(detail, "Open CLAP Settings").then((selection) => {
            if (selection) {
              void vscode.commands.executeCommand("workbench.action.openSettings", "clap.executablePath");
            }
          });
        } else {
          void vscode.window.showErrorMessage(detail);
        }
        cancellationSubscription.dispose();
        if (activeExecutions.get(root) === execution) {
          activeExecutions.delete(root);
        }
        void refreshStatus(false);
        resolve(false);
      });
      child.on("close", (code) => {
        publishCompilerDiagnostics(root, Buffer.concat(captured).toString());
        output.appendLine("");
        cancellationSubscription.dispose();
        const wasCancellation = execution.cancellationRequested;
        if (activeExecutions.get(root) === execution) {
          activeExecutions.delete(root);
        }
        if (code === 0) {
          if (kind === "configure") {
            void vscode.window.showInformationMessage(
              "CLAP workspace configuration written.",
              "Build Now",
              "Open tasks.json",
            ).then((selection) => {
              if (selection === "Build Now") {
                void runClap("build", root);
              } else if (selection === "Open tasks.json") {
                const tasksPath = path.join(root, ".vscode", "tasks.json");
                void vscode.workspace.openTextDocument(tasksPath).then((document) => {
                  void vscode.window.showTextDocument(document);
                });
              }
            });
          } else if (kind === "build") {
            void vscode.window.showInformationMessage(
              "CLAP build completed.",
              "Run",
              "Run Tests",
            ).then((selection) => {
              if (selection === "Run") {
                void runClap("run", root);
              } else if (selection === "Run Tests") {
                void runClap("test", root);
              }
            });
          }
        } else if (wasCancellation) {
          void vscode.window.showInformationMessage(`CLAP ${kind} cancelled.`);
        } else if (!startupError) {
          void vscode.window.showErrorMessage(`CLAP ${kind} failed with exit code ${code}.`);
        }
        void refreshStatus(false);
        resolve(code === 0);
      });
    }),
  );
}

interface InspectMetadataShape {
  project?: {
    sources?: unknown;
    output?: unknown;
    name?: string;
  };
}

function inspect(root: string): Promise<InspectMetadataShape | null> {
  return new Promise((resolve) => {
    cp.execFile(
      executablePath(),
      ["inspect", root],
      { cwd: root, timeout: 5000, windowsHide: true },
      (error, stdout) => {
        if (error) {
          resolve(null);
          return;
        }
        try {
          resolve(JSON.parse(stdout) as InspectMetadataShape);
        } catch {
          resolve(null);
        }
      },
    );
  });
}

async function refreshStatus(reportMissing: boolean): Promise<void> {
  const folders = vscode.workspace.workspaceFolders;
  if (!folders?.length) {
    showStatus(false);
    return;
  }
  const activeRoot = workspaceFolder().uri.fsPath;
  const running = activeExecutions.get(activeRoot);
  if (running) {
    showRunningStatus(running.kind);
    return;
  }
  const summary = await inspect(activeRoot);
  if (!summary) {
    status.text = "$(warning) CLAP";
    status.tooltip = "CLAP project metadata is unavailable. Click to try a build and see the actual error.";
    status.command = "clap.build";
    showStatus(reportMissing);
    return;
  }
  const details = inspectSummary(summary);
  const folder = workspaceFolder();
  const prefix = folders.length > 1 ? `${folder.name}: ` : "";
  status.text = `$(tools) ${prefix}CLAP ${details.count} src`;
  const rootDetail = folders.length > 1 ? ` in ${folder.name}` : "";
  status.tooltip = details.output
    ? `CLAP project${rootDetail}: ${details.count} source file(s), output ${details.output}. Click to build.`
    : `CLAP project${rootDetail}: ${details.count} source file(s). Click to build.`;
  status.command = "clap.build";
  showStatus(true);
}


function taskLabel(kind: CommandKind): string {
  switch (kind) {
    case "bootstrap":
      return "CLAP: Bootstrap";
    case "build":
      return "CLAP: Build";
    case "analyze":
      return "CLAP: Analyze";
    case "run":
      return "CLAP: Run";
    case "watchRun":
      return "CLAP: Watch Run";
    case "test":
      return "CLAP: Test";
    case "coverage":
      return "CLAP: Test Coverage Report";
    case "doctor":
      return "CLAP: Doctor";
    case "inspect":
      return "CLAP: Inspect";
    case "deps":
      return "CLAP: Dependencies";
    case "sync":
      return "CLAP: Sync Dependencies";
    case "toolchainInfo":
      return "CLAP: Toolchain Info";
    case "configure":
      return "CLAP: Configure";
    case "clean":
      return "CLAP: Clean";
    case "dist":
      return "CLAP: Dist Release";
    case "install":
      return "CLAP: Install";
    case "update":
      return "CLAP: Update Dependencies";
  }
}

function createClapTask(kind: CommandKind, folder: vscode.WorkspaceFolder, disambiguate = false): vscode.Task {
  const root = folder.uri.fsPath;
  const definition: vscode.TaskDefinition = { type: "clap", command: kind, folder: root };
  const execution = new vscode.ProcessExecution(executablePath(), commandArguments(kind, root, configuredProfile()), {
    cwd: root,
  });
  const compilerOutput = kind === "build" || kind === "analyze" || kind === "run" || kind === "test" || kind === "coverage" || kind === "dist";
  const label = disambiguate ? `${taskLabel(kind)} (${folder.name})` : taskLabel(kind);
  const task = new vscode.Task(
    definition,
    folder,
    label,
    "clap",
    execution,
    compilerOutput ? "$gcc" : [],
  );
  if (kind === "build") {
    task.group = vscode.TaskGroup.Build;
  } else if (kind === "test" || kind === "coverage") {
    task.group = vscode.TaskGroup.Test;
  }
  task.presentationOptions = {
    reveal: vscode.TaskRevealKind.Always,
    panel: vscode.TaskPanelKind.Shared,
    clear: false,
  };
  task.detail = `Run ${displayCommand(executablePath(), commandArguments(kind, root))}`;
  return task;
}

class ClapTaskProvider implements vscode.TaskProvider {
  provideTasks(): vscode.Task[] {
    const folders = vscode.workspace.workspaceFolders ?? [];
    const disambiguate = folders.length > 1;
    return folders.flatMap((folder) =>
      commandKinds.map((kind) => createClapTask(kind, folder, disambiguate)),
    );
  }

  resolveTask(task: vscode.Task): vscode.Task | undefined {
    const kind = task.definition.command;
    if (!commandKinds.includes(kind)) {
      return undefined;
    }
    try {
      const folders = vscode.workspace.workspaceFolders ?? [];
      const configuredRoot = typeof task.definition.folder === "string" ? task.definition.folder : undefined;
      const folder = folders.find((candidate) => candidate.uri.fsPath === configuredRoot) ?? workspaceFolder();
      return createClapTask(kind, folder, folders.length > 1);
    } catch {
      return undefined;
    }
  }
}

export function activate(context: vscode.ExtensionContext): void {
  output = vscode.window.createOutputChannel("CLAP Compiler");
  status = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Left, 90);
  compilerDiagnostics = vscode.languages.createDiagnosticCollection("clap");
  context.subscriptions.push(output, status, compilerDiagnostics);
  context.subscriptions.push(vscode.tasks.registerTaskProvider("clap", new ClapTaskProvider()));

  const registrations: Array<[string, CommandKind | "refresh" | "cancel" | "init" | "add" | "initAdopt"]> = [
    ["clap.init", "init"],
    ["clap.initAdopt", "initAdopt"],
    ["clap.bootstrap", "bootstrap"],
    ["clap.build", "build"],
    ["clap.analyze", "analyze"],
    ["clap.run", "run"],
    ["clap.watchRun", "watchRun"],
    ["clap.test", "test"],
    ["clap.coverage", "coverage"],
    ["clap.doctor", "doctor"],
    ["clap.inspect", "inspect"],
    ["clap.deps", "deps"],
    ["clap.sync", "sync"],
    ["clap.add", "add"],
    ["clap.toolchainInfo", "toolchainInfo"],
    ["clap.configure", "configure"],
    ["clap.clean", "clean"],
    ["clap.dist", "dist"],
    ["clap.install", "install"],
    ["clap.updateDependencies", "update"],
    ["clap.refresh", "refresh"],
    ["clap.cancel", "cancel"],
  ];
  for (const [id, kind] of registrations) {
    context.subscriptions.push(
      vscode.commands.registerCommand(id, async () => {
        if (kind === "refresh") {
          await refreshStatus(true);
          return true;
        }
        if (kind === "cancel") {
          return cancelActiveCommand();
        }
        if (kind === "init") {
          return initProject();
        }
        if (kind === "add") {
          return addDependency();
        }
        if (kind === "initAdopt") {
          return adoptProject();
        }
        return runClap(kind);
      }),
    );
  }

  const updateProjectContext = async (): Promise<void> => {
    const found = await vscode.workspace.findFiles("**/clap.toml", "**/build*/**", 1);
    void vscode.commands.executeCommand("setContext", "clap.hasProject", found.length > 0);
  };
  void updateProjectContext();

  const configurationWatchPatterns = ["**/clap.toml", "**/CMakeLists.txt"];
  for (const pattern of configurationWatchPatterns) {
    const watcher = vscode.workspace.createFileSystemWatcher(pattern);
    const onConfigurationEvent = (): void => {
      scheduleStatusRefresh();
      void updateProjectContext();
    };
    watcher.onDidCreate(onConfigurationEvent, undefined, context.subscriptions);
    watcher.onDidChange(onConfigurationEvent, undefined, context.subscriptions);
    watcher.onDidDelete(onConfigurationEvent, undefined, context.subscriptions);
    context.subscriptions.push(watcher);
  }

  const sourceWatcher = vscode.workspace.createFileSystemWatcher("**/*.{c,cc,cpp,cxx,h,hpp}");
  sourceWatcher.onDidCreate(scheduleStatusRefresh, undefined, context.subscriptions);
  sourceWatcher.onDidDelete(scheduleStatusRefresh, undefined, context.subscriptions);
  context.subscriptions.push(sourceWatcher);

  context.subscriptions.push(
    vscode.workspace.onDidChangeConfiguration((event) => {
      if (event.affectsConfiguration("clap")) {
        void refreshStatus(false);
      }
    }),
  );
  registerTestController(context, output, executablePath, workspaceRoot);
  void refreshStatus(false);
}

export function deactivate(): void {
  if (statusRefreshTimer) {
    clearTimeout(statusRefreshTimer);
    statusRefreshTimer = undefined;
  }
  status?.dispose();
  compilerDiagnostics?.dispose();
  output?.dispose();
}
