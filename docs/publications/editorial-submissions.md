# CLAP Compiler outreach submissions

## ACCU Overload

Recipient `overload@accu.org`

Subject — Article proposal on making C and C++ compiler diagnostics clickable

Hello Overload editors,

I maintain CLAP, an open-source build frontend for C and C++. I’d like to propose an engineering article on converting GCC, Clang and MSVC output into editor diagnostics. It uses three concrete test fixtures to show path extraction, missing columns and diagnostic codes, then covers range conversion and how two workspace roots with the same relative paths can be tested in the VS Code extension host.

The article would use CLAP as a case study and include links to the relevant tests. The draft was prepared with AI assistance. Would this fit Overload?

## CODE Magazine

Recipient `editor@codemag.com`

Subject — Article proposal on C++ builds and IntelliSense in VS Code on Windows

Hello CODE Magazine editors,

I maintain CLAP, an open-source C/C++ build frontend. I’d like to write a practical Windows walkthrough for configuring VS Code from a build-generated compilation database. Readers would trace a project setting through `compile_commands.json` into Microsoft C/C++ IntelliSense, reproduce a compiler error in Problems and check which database the editor uses after changing a CMake preset. I can provide a small example project and screenshots of each step.

An earlier shorter walkthrough about clickable diagnostics is available on [DEV](https://dev.to/bratan-corp/from-a-c-build-in-the-terminal-to-clickable-errors-in-vs-code-7og). The proposed article focuses on the compiler flags that build and IntelliSense share. The draft was prepared with AI assistance.

Add the author’s real name and short bio before sending.

## VSCode.Email

Hello Louis, I help maintain CLAP Compiler, an open-source VS Code extension for C/C++ build and test tasks, cancellable runs and clickable compiler diagnostics. Users can try it with a small C++ project or use it alongside Microsoft’s C/C++ extension. Here is the [Marketplace listing](https://marketplace.visualstudio.com/items?itemName=bratan-corp.clap-compiler) and a [short walkthrough with a screenshot](https://dev.to/bratan-corp/from-a-c-build-in-the-terminal-to-clickable-errors-in-vs-code-7og). The walkthrough discloses AI assistance.

## Standard C++

Suggest the existing DEV article after logging in. Use its original title, *From a C++ build in the terminal to clickable errors in VS Code*. Disclose affiliation with CLAP and preserve the article’s disclosure. [Article](https://dev.to/bratan-corp/from-a-c-build-in-the-terminal-to-clickable-errors-in-vs-code-7og)

## C++Now 2027

Working title — Keeping the C++ compiler and the editor in sync

When a C++ source file looks valid in the editor but fails in the actual build, which configuration do you inspect first? This talk follows a project macro from the compiler arguments into `compile_commands.json` and from there into an editor. It uses a second workspace root with the same source filenames to reveal where diagnostics can land in the wrong folder. Attendees will leave with a repeatable procedure for finding stale compilation metadata, checking the active build directory and validating diagnostic paths and ranges.

Demo plan. Build a small CMake C++ project, switch between two build directories with different macro definitions, inspect the generated database, intentionally break a source file and compare the resulting Problems entry across two workspace roots. The demo needs a confirmed speaker, a fresh rehearsal and captured results before submission. [CFP](https://cppnow.org/announcements/2026/11/2027-call-for-submissions/)

## InfoQ and Linux Magazine

InfoQ topic for an original human-authored proposal. Investigate build/editor/CI configuration drift in real projects. Collect examples of stale databases after compiler, preset and generated-header changes and identify what each check catches. Review InfoQ’s policy before preparing its submission text. [InfoQ form](https://docs.google.com/forms/d/e/1FAIpQLSc2FVGgAh-_QTuXWLDolKfpRLr9nI5R80WtGIlntl-CMb9Dvg/viewform)

### Linux Magazine

Recipient `edit@linux-magazine.com`

Subject — Article proposal on measuring cold and warm CMake builds

Hello Linux Magazine editors,

I maintain CLAP, an open-source C/C++ build frontend. I’d like to propose a walkthrough that separates the cost of preparing a pinned toolchain from the first CMake build and an unchanged Ninja rebuild. Readers can repeat the experiment in an isolated Python environment and cache, then inspect `compile_commands.json` to compare their compiler settings with CI. The article will show the commands, describe which results depend on cache state and explain what the compilation database leaves out. The draft was prepared with AI assistance.

[Author contact](https://www.linux-magazine.com/Contact/Write-for-Us)
