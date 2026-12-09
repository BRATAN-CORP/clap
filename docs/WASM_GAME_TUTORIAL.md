---
layout: doc
title: Your first browser game in ten minutes
---

# Your first browser game in ten minutes

From an empty folder to a playable browser game — written entirely in C, running as a ~10 KB WebAssembly module — and a zip you can upload to itch.io exactly as it is. No Node, no bundler, no JavaScript game logic, nothing to install but clap itself. Every command below was run exactly as written before this page was published.

## 1. Scaffold (thirty seconds)

```bash
clap init snake --template wasm-game
cd snake
```

You get `game.c` (the whole game — about 250 lines of dependency-free C), `index.html` (thirty lines of JavaScript glue), and `clap.toml` targeting `wasm32-freestanding`. The split is the point: input, rules and rendering all live in C; the page is only a blitter and a keyboard.

## 2. Play it (one minute)

```bash
clap run
```

No dev server to configure, no port to remember. The build produces a freestanding wasm module, clap serves the folder on localhost and opens your browser. Steer with the arrow keys or WASD; Space pauses, Enter restarts after death. On a phone the same page steers by swipes and a tap restarts — there is no enter key on a touchscreen. To try it on a real phone: `clap run --host lan` prints a lan url and a qr code — scan it with the phone camera and the game opens, no typing. A connected gamepad steers too — d-pad or left stick, no setup. Until you press a key the snake plays itself — arcade attract mode, a small autopilot written in C — and your first direction key takes over for good. Ctrl+C stops the server.

## 3. The contract, in one minute

Open `game.c` and `index.html` side by side. The entire interface between them is plain wasm imports and exports:

- the page provides `key_state(code)`, `beep(kind)`, `tone(freq, ms)`, `report_score(n)`, `random_seed()` and `print(ptr, len)` — input, sound, music, persistence, entropy and a console channel, the six shapes of the browser contract. `beep` is the fixed vocabulary of event sounds; `tone` is the open one — one oscillator of exactly the requested pitch and length, which is how wasm-tetris plays korobeiniki from a (frequency, duration) table in pure C
- the game exports `init`, `step`, and the `framebuffer` it renders into

The page knows nothing about snakes; the game knows nothing about the DOM. `beep` is the shape to copy when you want more: the game decides *when* (it calls `beep(0)` when eating), the page decides *how* (two oscillator blips, zero audio assets). `report_score` is why your best length survives a reload — the game reports the score, the page keeps it in `localStorage`. And `random_seed` exists because freestanding wasm has no clock and no randomness of its own: the page supplies one seed per round, the game stretches it into every random decision — without it every session would place food in the same order forever. And `print` is the debugging loop: the game writes bytes, the page relays them to the browser console — watch for `[game] snake ready` in devtools on your first load, then use the same `log()` helper anywhere you need to see what the game sees.

## 4. The edit-reload loop (the rest of the minutes)

```bash
clap run --watch
```

Leave the browser tab open. Now edit `game.c` — find the throttle and make the snake faster:

```c
// the browser calls step() once per animation frame; the game logic
// ticks every `throttle` frames — and the throttle tightens as you grow
int throttle = 7 - (len - 3) / 4;
```

Change the base `7` to `3` and save. The tab reloads itself in about a second — watch mode rebuilds, the dev server restarts with a fresh artifact token, and the page's polling script sees the change. No refresh key, no manual step. This is the loop web developers have with vite, except your game logic never leaves C.

Try these next, each a few lines:

- redraw the apple — it is a bit-packed 2-bits-per-pixel sprite in `APPLE`, sixteen bytes for the whole bitmap, decoded through the `APPLE_PAL` palette by `sprite2bpp`; the scaffold's own test suite verifies the decode pixel-count-exact, so your edits are testable graphics, not pixel-by-eye guessing
- invert the colors — the framebuffer is one byte per channel per cell (`fb[i] = r; fb[i+1] = g; fb[i+2] = b`) and the palette lives in the `cell_rect` calls and the `APPLE_PAL` table
- add a second food kind worth two lengths
- make the walls wrap instead of kill — the collision check is one `if`

## 5. Test it (one minute)

The scaffold ships `test_game.c` — real tests for the game logic, compiled into a test variant of the module and executed in a headless browser:

```bash
clap test
```

```
PASS test_apple_sprite_decodes
PASS test_food_is_placed
PASS test_snake_renders_after_init
3/3 browser tests passed
```

Every exported `int test_*()` function in a `test_*.c` file next to the game sources becomes a test — return zero to pass, nonzero to fail. Tests run against the same imports contract the game uses, with browser APIs stubbed, so they execute logic without opening windows. `--junit-xml results.xml` emits the standard report CI systems consume.

## 6. Ship it (one minute)

```bash
clap dist
```

Browser games do not ship as native executables, so `dist` does the honest thing for a freestanding project: it packs `index.html` flat at the zip root next to the `.wasm` — exactly the upload format itch.io and static hosts expect — plus a sha256 checksum line. Upload `snake-0.1.0-web.zip` to itch.io as an HTML project, or unpack it onto any static hosting. It plays as-is; this was verified by unzipping the archive and serving it untouched.

## Where next

The machines also teach juice — game feel as a first-class artifact, each in its own paradigm. The snake's apple breathes on a pulse and eating blooms white; on death the snake unravels cell by cell, grid erosion in a grid game. Pong renders with phosphor persistence, the framebuffer decaying instead of clearing so the ball leaves a fading trail. Breakout destruction bursts into sparks of the brick's own color raining toward you in fixed-point gravity. None of it is decoration: the pulse tells the player which object is interactive, the trail is speed you can see, the debris is impact you can feel.

The arcade has eleven more machines, and each teaches a different lesson. `clap init pong --template wasm-pong` is continuous physics where snake was grid logic: fixed-point positions, paddle english, a beatable AI in six lines, and symmetric hot-join — arrows grab the right paddle, WASD the left, two players on one keyboard or two thumbs on one touchscreen. `clap init breakout --template wasm-breakout` is the tile map as data: a wall of bricks the ball destroys piece by piece, lives as visible pips. `clap init tetris --template wasm-tetris` is rotation as precomputed bitmap transforms and the seven-bag as fair randomness. `clap init invaders --template wasm-invaders` is the moving armada as one organism — destructible shields as data, one bullet at a time as the entire economy. `clap init asteroids --template wasm-asteroids` is the vector machine: bresenham lines instead of tiles, inertia that never forgives, a torus world, rocks that split exactly like 1979. `clap init synth --template wasm-synth` is the proof the tone contract is open: the keyboard row is a piano, every press a `tone()` of exactly that pitch, equal temperament as twelve integer ratios and a shift, attract mode a pentatonic random walk that cannot hit a wrong note. `clap init simon --template wasm-simon` is the game the contract was always heading for: four pads, four pitches, the machine plays a growing sequence and you repeat it — the sequence is data and memory is the game, the show phase quickening as your own memory deepens. `clap init maze --template wasm-maze` is the chase machine: the enemy is not a system but four personalities in forty lines — red chases, pink ambushes, blue flanks, orange loses his nerve — and movement is tile-constrained continuous, micro-steps deciding exactly at tile centers. `clap init racer --template wasm-racer` is the third dimension the arcade was missing: pseudo-3d the way 1986 did it, scanlines and one pinhole, curves as accumulated bending, an engine note that tracks your speed. `clap init lander --template wasm-lander` is physics as gameplay: gravity that never stops, thrust that costs fuel, fixed-point integration like the guidance computer, and a score that is literally the fuel you did not burn. `clap init dungeon --template wasm-dungeon` is the memory machine: the dungeon is not drawn but generated — rooms and corridors grown from the seed, integer bresenham line-of-sight — and the fog of war means sight is bright, memory dim, and the rest does not exist; monsters are not one brain but a switch statement, and depth is the score. `clap init crossing --template wasm-crossing` is the timing machine: every machine before it waits for you, the crossing never waits — lanes are data-driven conveyors, the road kills, the river drowns, the logs carry without asking, and timing is not a reflex but reading a system that does not care about you. `clap init platform --template wasm-platform` is the jump machine: the arc is designed, not derived — gravity is weaker while you hold the button, coyote time forgives the late press, the input buffer remembers the early one — and the moving platform carries you because standing on it means inheriting its velocity. `clap init plasma --template wasm-plasma` is not a game at all — the demoscene machine: every pixel a sum of sines through a lookup table, the palette rotated by addition, interference as the whole visual, and the frequencies are the piece you steer. `clap init shmup --template wasm-shmup` is the scroll machine: the camera moves not you — terrain as a pure function of scroll-x regenerated forever, the hitbox smaller than the sprite, bullets from a fixed pool whose capacity is the fire rate, waves as timing data. `clap init missile --template wasm-missile` is the prediction machine: you do not aim at the target but at where it will be — the interceptor flies to a point and the explosion waits there, the blast is the weapon and the missile only the trigger, chains of area denial, trajectories as parametric lerp walked by t, the terrain remembers every impact, and the machine cannot be won — only lasted. `clap init boulder --template wasm-boulder` is the mountain machine: the world is a cellular automaton — no physics engine, a grid of cells and three rules, rocks fall into empty, roll off each other, crush what stands beneath — scan order IS the physics, the automaton conserves its memory, gravity is the enemy and time the weapon, and the pilot pathfinds by flood because greedy manhattan is a statue factory. `clap init lightcycle --template wasm-lightcycle` is the memory machine: every machine before it forgets the previous frame — the lightcycle is played entirely in what you leave behind, the trail IS the game state and the wall is the past. the enemy is a survival heuristic in forty lines — count the open run, turn toward the most of it — and the coiling emerges, never programmed. `clap init sokoban --template wasm-sokoban` is the machine with no clock: every other machine is a race, sokoban is pure thought — nothing moves unless you do, the enemy is not time but the irreversible. deadlock detection is the machine respecting your time — it grieves in red the moment you kill a crate — undo is just memory, and the attract pilot solves because it never sabotages: walking into a crate IS a push, so monotonic progress is a solve. `clap init qix --template wasm-qix` is the territory machine: every other machine is about position, qix is about ownership — the field is owned or unowned and you change it by drawing, the drawn line the only time you are mortal. scoring is a flood fill — close the line, flood from the qix, every cell it cannot reach is yours — risk is not a stat but a duration, and the rule of 1981 holds in one byte per cell: never cross your own line. `clap init centipede --template wasm-centipede` is the organism machine: the enemy is a data structure — a sequence of segments sharing one direction, and cutting the middle does not kill it, it makes two organisms, because a sequence cut in half is two sequences. the mushroom field is a read-write medium both sides edit, descent is the level clock — time is not a timer, it is geometry — and splitting is the difficulty curve. All twenty-two play themselves in attract mode until you grab the machine, and all twelve pass their own browser tests out of the box.

The cross-compilation guide covers the other targets — the same project shape compiles for Windows, Linux and macOS desktops with the native game templates. The game tutorial walks the raylib template if you want a windowed game with sprites and real-time input. And the pin registry has everything a growing game reaches for — audio, images, serialization — each one word away.
