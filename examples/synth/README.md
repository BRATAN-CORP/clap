# synth — two pins composing into a tiny synthesizer

A proof-by-execution that curated dependencies compose: `stb-hexwave` (a
bandlimited oscillator) generates the waveform and `dr-wav` renders it to a
standard WAV file — an A-major triad, two seconds, 44.1 kHz.

```bash
clap sync examples/synth   # fetch + verify the two pins
clap run examples/synth    # build and render
```

writes `chord.wav` next to the binary. The entire dependency setup is the two
`[dependencies]` entries in `clap.toml` — exactly what `clap add stb-hexwave`
and `clap add dr-wav` write. No makefiles, no include flags, no vendoring
steps: the pins download, verify against their hashes, and compile in.

One real-world gotcha this example encodes: `hexwave_generate_samples` takes
the frequency normalized as cycles per sample (`hz / sample_rate`), not Hz —
passing Hz directly makes the oscillator integrate hundreds of zero crossings
per sample and the program effectively never finishes.
