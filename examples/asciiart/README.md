# asciiart — image-to-ASCII converter on one pin

Fifty lines of actual program on the stb-image pin: load any JPEG/PNG/BMP,
squish it to terminal proportions (characters are twice as tall as wide),
map luminance onto a ten-level ramp.

```bash
clap sync
clap build
./asciiart sample.png
```

The pin is the whole point: `clap add stb-image` writes a hash-verified,
commit-pinned declaration into `clap.toml` — anyone who clones this
reproduces bit-identical dependency code with `clap sync`. There is no
system package, no `-I` flag, no build orchestration: the include is plain
`#include <stb_image.h>` and the implementation define lives in the one
translation unit, exactly as the stb contract intends.
