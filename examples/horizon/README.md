# Horizon

A six-second sunrise in your terminal, drawn by a single C file. No assets, project file, or third-party libraries.

From the repository root, use a terminal at least 80 columns by 24 rows with
24-bit ANSI color and cursor movement (for example, Windows Terminal):

```sh
clap run examples/horizon/main.c -- --animate
```

The first `--` tells CLAP to pass the remaining arguments to the program.
Try a still image with `--color`, or leave off the arguments for plain ASCII
that works in a log:

```sh
clap run examples/horizon/main.c -- --color
clap run examples/horizon/main.c
```

To build a Windows executable from the same source, including on Linux:

```sh
clap build examples/horizon/main.c --profile windows-x86_64
```

Open [main.c](main.c) to change the scene. The `gradient` array sets the sky
and water colors, and `scene(x, y, t)` picks a color and a printable character
for each cell. The animation uses 96 frames, then leaves the last one on screen.
