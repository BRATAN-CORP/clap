---
layout: doc
title: Your first game in fifteen minutes
---

# Your first game in fifteen minutes

From an empty folder to a windowed game you control with the keyboard — and a Windows .exe of it — without installing anything but clap itself. Every command below was run exactly as written before this page was published.

## 1. Scaffold (one minute)

```bash
clap init mygame --template raylib-game
cd mygame
```

You get three files: `main.c` (the game), `clap.toml` (the build, with the raylib pin already wired in), and a README. The pin is the interesting part: raylib is not a single header but the full game library — eight translation units including the bundled glfw — and all of it compiles from source as part of your project. No system raylib to install, no version to drift.

## 2. First window (three minutes, once)

```bash
clap sync   # fetches the pinned raylib source, hash-verified — about 40 MB, it is the whole library
clap run    # compiles nine translation units, opens the window
```

The first build takes a few minutes because it compiles all of raylib; the object cache makes every later build seconds. A window opens: a playable paddle game — move with the arrow keys or A/D, keep the ball in play, score for every return. Close it with Esc or the window button.

## 3. Read the loop (two minutes)

Open `main.c`. The whole game is twenty lines of structure every raylib program shares:

```c
InitWindow(800, 600, "CLAP raylib game");
SetTargetFPS(60);

while (!WindowShouldClose()) {   // until Esc or the close button
    // 1. update the world
    // 2. draw the world
}

CloseWindow();
```

The scaffolded game is one loop: input moves the paddle (`IsKeyDown` with arrows or A/D), the ball integrates its speed and flips direction at the walls, a paddle hit reverses the ball and steers the bounce by hit position. Drawing is immediate-mode: `ClearBackground`, `DrawRectangleRec`, `DrawCircleV`, `EndDrawing`.

## 4. Make it yours: tune the game (five minutes)

The scaffold already reads input — the paddle is yours to reshape. Try speeding the ball up on every return, so the game tightens as you score. Find the paddle-hit block and add one line after `score += 1;`:

```c
                speed.y *= 1.06f;
```

Then:

```bash
clap run
```

Seconds this time — only `main.c` changed, raylib is already compiled in the cache. The game now punishes long rallies. This exact modification was compiled and run before this page was written.

## 5. Ship it to a Windows friend (two minutes)

```bash
clap build --profile windows-x86_64
file mygame-windows-x86_64.exe   # PE32+ executable, for MS Windows
```

A real Windows executable, built on your Linux or Mac machine with zero additional setup — the mingw headers and import libraries ride inside the toolchain. The same `.exe` ran its windowed render loop in verification before release.

## Where to go from here

- raylib is famously documented by examples: [raylib.com/examples](https://www.raylib.com/examples.html) — every example compiles inside this project shape.
- Cheatsheet of every function: [raylib.com/cheatsheet](https://www.raylib.com/cheatsheet/cheatsheet.html).
- Honest platform notes are in the scaffolded README: Linux needs the X11/GL dev packages, macOS is not covered by the pin (its frameworks are Apple SDK territory).
- The browser is a target too: `clap init web --template wasm-game` scaffolds a playable snake whose input, rules and rendering are all C compiled to freestanding WebAssembly — no JavaScript game logic, no engine, a few kilobytes total. The cross-compilation guide explains the contract.
