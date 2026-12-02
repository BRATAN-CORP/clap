# Outreach materials review

Reviewed 2026-12-02 against the live project state. These drafts are not
submitted anywhere yet; every item below lists what was verified and what
still requires a human before sending.

## Verified claims

- The DEV walkthrough linked from `editorial-submissions.md`
  (`dev.to/bratan-corp/from-a-c-build-in-the-terminal-to-clickable-errors-in-vs-code-7og`)
  returns HTTP 200, so the "earlier walkthrough is available" claim in the
  CODE Magazine and VSCode.Email pitches is accurate as of this review.
- The VS Code Marketplace listing referenced in the VSCode.Email pitch is
  public: `bratan-corp.clap-compiler`, published through Trusted Publishing.
- Parser-fixture claims in the ACCU draft match real test fixtures in
  `editors/vscode/test` (ANSI stripping, missing columns defaulting to
  column one, MSVC `C2065` codes, linker lines producing no file
  diagnostic, one-based to zero-based conversion, per-root diagnostic
  state). Re-verify against the current fixtures before submission.
- The compilation-database walkthrough in the Linux Magazine and CODE
  Magazine drafts matches documented behavior in
  `docs/COMPILE_COMMANDS.md` and the Windows validation evidence in
  `docs/PLATFORM_VALIDATION.md`.
- Install instructions now pin `clap-compiler==0.44.0`, the current PyPI
  release.

## Claims requiring human verification before sending

- The Linux Magazine draft says it "was exercised on Ubuntu 26.04 under
  WSL" with specific timings (bootstrap 19.84s, first build 38.52s,
  unchanged rebuild 0.35s). These numbers came from a single agent-run
  experiment and the draft itself notes the bootstrap measurement is not
  an independent cold download. A human should re-run the walkthrough on
  real hardware and replace the numbers, or cut them.
- The C++Now 2027 talk proposal needs a confirmed speaker, rehearsal, and
  captured demo results; the draft says so itself. Do not submit without
  a named human speaker.
- InfoQ requires an original human-authored proposal per its policy; the
  current note is only a topic sketch. Review InfoQ's AI policy before
  writing anything.
- Every publication requires the author's real name and bio; none of the
  drafts should be sent with placeholders.

## Process rules for outreach

1. No draft is sent without explicit human review of the final text.
2. The AI-assistance disclosure stays in every submission that carries it.
3. Version pins in walkthroughs must be re-synced with the current PyPI
   release at submission time, not just at review time.
4. Screenshots for the CODE Magazine walkthrough must be freshly captured
   on Windows; none exist yet.
