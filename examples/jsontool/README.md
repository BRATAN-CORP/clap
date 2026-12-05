# jsontool

A small real CLI utility composing three curated pins: `argparse-c` parses the command line (no getopt, so it works on Windows too), `cjson` parses the document, and the test binary links both dependency sources — exercising the workflow exactly as a user project would.

```
clap sync      # vendor the pinned dependencies
clap test      # unit tests for the extraction logic
clap run -- -f sample.json -k answer
```
