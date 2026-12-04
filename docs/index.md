---
sidebar: false
aside: false
outline: false
title: CLAP — zero-setup C/C++ compiler frontend
description: Compile C and C++ on a clean machine with nothing but pip. No MinGW, no Visual Studio, no Xcode.
---

<div class="hero wrap">
<h1>Write C. Run it.<br><em>Nothing to install.</em></h1>
<p>CLAP is a small tool that compiles and runs C and C++ on any machine — even one that has never seen a compiler. No Visual Studio, no MinGW, no Xcode, no afternoon of setup. You install one Python package; everything else arrives by itself, verified.</p>
<div class="install"><span class="p">$</span> pip install clap-compiler<br><span class="p">$</span> clap init hello && cd hello<br><span class="p">$</span> clap run<br><span class="c"># → Hello from CLAP</span></div>
<div><a class="btn primary" href="TUTORIAL.html">Get started — 10 minutes</a><a class="btn ghost" href="README.html">Documentation</a></div>
<p style="margin-top:22px"><a href="ru/" style="color:var(--dim);font-size:14px">Русская версия →</a></p>
</div>

<section class="wrap">
<h2>What problem does it solve?</h2>
<p style="max-width:760px">Ask anyone who has tried to compile C on a fresh Windows machine. There is no compiler. The official answers — a multi-gigabyte Visual Studio installer, MinGW mirrors, MSYS2 — turn the first hour of learning into an afternoon of setup that has nothing to do with programming. macOS nags you into Xcode tools; Linux is easier until you need the second file, the first test, the first library.</p>
<p style="max-width:760px">CLAP removes that wall entirely. On first use it downloads its own private compiler — one exact version, checksum-verified, living in its own folder, never touching your system — and builds your code with it. The same exact compiler on every machine: yours, your friend's, CI.</p>
</section>

<section class="wrap">
<h2>See it happen on an empty machine</h2>
<p style="max-width:760px">One real recording, no mockup: a machine with no compiler and an empty cache. CLAP fetches its toolchain once, then builds and runs a C program. This is the only video on this page — everything else you can try yourself in a minute.</p>
<video class="lazy-video" muted loop playsinline preload="metadata" poster="/assets/demo-coldstart-poster.jpg" aria-label="Cold start: clap downloads its own toolchain and runs a C program on an empty machine" data-src="/assets/demo-coldstart.mp4" style="max-width:820px;width:100%;border-radius:8px"></video>
<p class="dim" style="margin-top:10px">Skeptical? Every feature has its own unedited recording on the <a href="DEMOS.html">proof page</a>.</p>
</section>

<section class="wrap">
<h2>What you get</h2>
<div class="grid">
<div class="card"><h3>A compiler that just appears</h3><p>No admin rights needed, nothing system-wide. First run downloads and verifies the toolchain once; after that everything works offline.</p></div>
<div class="card"><h3>Libraries in one word</h3><p><code>clap add sqlite</code> — and it's yours, hash-verified, no flags to learn. Seventy-eight curated pins ship inside the tool: JSON, compression, audio, scripting languages, testing.</p></div>
<div class="card"><h3>Tests that run themselves</h3><p>Put a test file in <code>tests/</code> and <code>clap test</code> finds it. Real frameworks like doctest pin as dev-dependencies that never leak into production builds.</p></div>
<div class="card"><h3>Errors you can actually read</h3><p>When a build fails, the compiler error owns the screen — the line, the caret, the fix hint. No digging through logs on your first day.</p></div>
<div class="card"><h3>Windows exe from Linux, and back</h3><p>Cross-compilation is a flag, not a project. Static binaries for servers, WebAssembly, per-platform release archives in one command.</p></div>
<div class="card"><h3>Your editor, already wired</h3><p>The VS Code extension scaffolds projects, shows tests in the native Test Explorer, and drives the same <code>clap</code> binary — no parallel implementation to drift.</p></div>
</div>
</section>

<section class="wrap">
<h2>Try it in sixty seconds</h2>
<div class="install" style="max-width:720px"><span class="p">$</span> pip install clap-compiler<br><span class="p">$</span> clap init hello && cd hello<br><span class="p">$</span> clap run<br><span class="c"># Hello from CLAP — the first run fetches the toolchain, once</span><br><br><span class="p">$</span> clap add cjson<br><span class="c"># pinned cJSON v1.7.18 — use it: #include &lt;cjson/cJSON.h&gt;</span></div>
<p style="margin-top:14px">Then the <a href="TUTORIAL.html">tutorial</a> walks you from zero to a tested project in ten minutes — every command in it was executed before it was written down.</p>
</section>

<section class="wrap">
<h2>Honest answers to fair questions</h2>
<details class="faq"><summary>Is CLAP a compiler?</summary><p>No — it's a compiler <em>frontend</em>. It downloads, verifies, and drives a private toolchain (real clang underneath) so you never install or configure anything. The compilation is real clang; the zero-setup part is CLAP.</p></details>
<details class="faq"><summary>What is wrong with just <code>gcc main.c</code>?</summary><p>Nothing — if gcc is already on your machine, one file really is that simple. Two honest buts: a fresh machine has no gcc (on Windows there never was one), and one file is where the real questions start, not end — the second file, the first test, the first library. CLAP exists for everything after <code>gcc main.c</code> stops being the whole story.</p></details>
<details class="faq"><summary>I already use CMake. Is this for me?</summary><p>Keep your CMake project — <code>clap cmake .</code> drives it with the private toolchain, no host cmake or ninja installation needed. CLAP replaces the setup afternoon, not your build files.</p></details>
<details class="faq"><summary>Does it work offline?</summary><p>After the first toolchain download, yes — builds, tests, watch mode, cross-compilation all run offline. <code>--offline</code> makes it fail closed instead of ever fetching.</p></details>
<details class="faq"><summary>I refuse to install Python for a C tool.</summary><p>Fair — use the <a href="https://github.com/BRATAN-CORP/clap/releases">portable zip</a>: fully self-contained, Python inside, nothing installed system-wide, delete the folder to uninstall. The compiler itself never touches Python at runtime.</p></details>
<details class="faq"><summary>Who verifies all these claims?</summary><p>Every feature ships with evidence: unedited recordings on the <a href="DEMOS.html">proof page</a>, native Windows/macOS/Linux validation in <a href="PLATFORM_VALIDATION.html">platform validation</a>, and a test suite that runs in CI on all three operating systems. Where something doesn't work, the docs say so plainly.</p></details>
</section>

<section class="wrap">
<h2>How it compares</h2>
<div class="tablewrap"><table>
<tr><th></th><th>CLAP</th><th>raw CMake</th><th>Meson / xmake</th></tr>
<tr><td>Windows compiler setup</td><td>downloaded and checksum-verified automatically</td><td>install MSVC/MinGW yourself</td><td>install a compiler yourself</td></tr>
<tr><td>Build language to learn</td><td>none — or drive existing CMake</td><td>CMake language</td><td>their own DSLs</td></tr>
<tr><td>First <code>hello</code> build</td><td><code>clap init hello && clap run</code></td><td>write CMakeLists, configure, build</td><td>write build file, setup, compile</td></tr>
<tr><td>Same compiler everywhere</td><td>pinned version plus SHA-256 verification</td><td>system-dependent</td><td>system-dependent</td></tr>
</table></div>
</section>

<section class="wrap">
<h2>Install</h2>
<div class="tablewrap"><table>
<tr><th>Channel</th><th>Command</th></tr>
<tr><td><strong>One-liner</strong></td><td><code>irm https://bratan-corp.github.io/clap/install.ps1 | iex</code> (Windows) · <code>curl -fsSL https://bratan-corp.github.io/clap/install.sh | sh</code> (Linux/macOS)</td></tr>
<tr><td>PyPI</td><td><code>pip install clap-compiler</code></td></tr>
<tr><td>uv / pipx</td><td><code>uv tool install clap-compiler</code></td></tr>
<tr><td>Portable zip</td><td><code>clap-portable.zip</code> from <a href="https://github.com/BRATAN-CORP/clap/releases">releases</a> — no Python needed</td></tr>
<tr><td>Scoop</td><td><code>scoop bucket add clap https://github.com/BRATAN-CORP/scoop-clap</code></td></tr>
<tr><td>VS Code</td><td><a href="https://marketplace.visualstudio.com/items?itemName=bratan-corp.clap-compiler">CLAP Compiler extension</a></td></tr>
</table></div>
<p class="dim" style="margin-top:8px">Every channel validated end-to-end — evidence in <a href="PLATFORM_VALIDATION.html">platform validation</a>.</p>
</section>

<section class="wrap">
<h2>Documentation</h2>
<div class="grid">
<div class="card"><h3><a style="color:var(--text);text-decoration:none" href="TUTORIAL.html">Tutorial</a></h3><p>Your first ten minutes: zero to a tested project.</p></div>
<div class="card"><h3><a style="color:var(--text);text-decoration:none" href="DEMOS.html">Proof page</a></h3><p>Every feature as an unedited recording of a real run — inspect the final frames.</p></div>
<div class="card"><h3><a style="color:var(--text);text-decoration:none" href="COMMANDS.html">Command reference</a></h3><p>Every command, flag, template, profile, and dependency feature.</p></div>
<div class="card"><h3><a style="color:var(--text);text-decoration:none" href="REGISTRY.html">Library registry</a></h3><p>All seventy-eight curated pins by category, with honest platform notes.</p></div>
<div class="card"><h3><a style="color:var(--text);text-decoration:none" href="CONFIGURATION.html">Configuration</a></h3><p>Every clap.toml key — unknown keys fail fast instead of being ignored.</p></div>
<div class="card"><h3><a style="color:var(--text);text-decoration:none" href="CROSS_COMPILATION.html">Cross-compilation</a></h3><p>Every target from one install — verified artifact shapes, honest caveats.</p></div>
<div class="card"><h3><a style="color:var(--text);text-decoration:none" href="TROUBLESHOOTING.html">Troubleshooting</a></h3><p>Real problems with real fixes — every entry reproduced first.</p></div>
<div class="card"><h3><a style="color:var(--text);text-decoration:none" href="PERFORMANCE.html">Performance</a></h3><p>Measured cold/no-op/incremental numbers, including the honest overhead.</p></div>
<div class="card"><h3><a style="color:var(--text);text-decoration:none" href="IDE_INTEGRATION.html">IDE integration</a></h3><p>VS Code, clangd, neovim, CLion — real IntelliSense from real build flags.</p></div>
<div class="card"><h3><a style="color:var(--text);text-decoration:none" href="ROADMAP.html">Roadmap</a></h3><p>Where the project is heading, with completed milestones visible.</p></div>
</div>
</section>
