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

The first build takes a few minutes because it compiles all of raylib; the object cache makes every later build seconds. A window opens: a ball bouncing in a dark frame. Close it with Esc or the window button.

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

The scaffolded ball updates itself: `ball.x += speed.x` every frame, flipping direction at the walls. Drawing is three calls: `ClearBackground`, `DrawCircleV`, `EndDrawing`.

## 4. Make it yours: keyboard control (five minutes)

Replace the bouncing with input. Change the update part of the loop — delete the two speed lines and the wall checks, and write:

```c
    Vector2 ball = { 400.0f, 300.0f };
    const float radius = 24.0f;
    const float speed = 5.0f;

    while (!WindowShouldClose()) {
        if (IsKeyDown(KEY_RIGHT)) ball.x += speed;
        if (IsKeyDown(KEY_LEFT))  ball.x -= speed;
        if (IsKeyDown(KEY_DOWN))  ball.y += speed;
        if (IsKeyDown(KEY_UP))    ball.y -= speed;
```

And the text line, so it stops lying:

```c
        DrawText("move with arrow keys — esc to quit", 20, 20, 20, (Color){ 152, 162, 176, 255 });
```

```bash
clap run
```

Seconds this time — only `main.c` changed, raylib is already compiled in the cache. The ball now follows your arrow keys. This exact modification was compiled and run before this page was written.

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
