---
sidebar: false
pageClass: lx-landing
aside: false
outline: false
prev: false
next: false
title: CLAP — a C/C++ compiler that installs itself
description: Compile C and C++ on a clean machine with nothing but pip. No Visual Studio, no MinGW, no Xcode.
---

<div class="lx-hero">
<div class="lx-hero-copy" data-enter>
<h1>A C/C++ compiler that installs itself.</h1>
<p class="lx-sub">One pip package downloads a private, checksum-verified toolchain and builds your code with it — the exact same compiler on your machine, your friend's, and CI.</p>
<div class="lx-actions">
<a class="lx-btn lx-btn-primary" href="TUTORIAL.html">Start the tutorial</a>
<a class="lx-btn lx-btn-ghost" href="DEMOS.html">See the proof</a>
</div>
<p class="lx-lang"><a href="ru/">Русская версия →</a></p>
</div>
<div class="lx-term" data-term>
<div class="lx-term-bar"><i></i><i></i><i></i><span>clap — first minute</span></div>
<div class="lx-term-body"><pre class="lx-term-lines" data-term-lines></pre><pre class="lx-term-script" data-term-script hidden>[
  {"cmd":"pip install clap-compiler"},
  {"cmd":"clap init hello && cd hello"},
  {"out":"Created main.c, clap.toml","cls":"dim"},
  {"cmd":"clap run"},
  {"out":"Fetching the toolchain — once, checksum-verified","cls":"dim"},
  {"out":"Hello from CLAP","cls":"green"},
  {"cmd":"clap add cjson"},
  {"out":"pinned cjson — sha256 verified","cls":"dim"},
  {"cmd":"clap build --profile windows-x86_64"},
  {"out":"Built hello-windows-x86_64.exe","cls":"green"}
]</pre></div>
</div>
</div>

<section class="lx-moment">
<p class="lx-bigline">No Visual Studio.<br/>No MinGW.<br/>No Xcode.</p>
<p class="lx-moment-copy">The first hour of C on a fresh machine is an afternoon of installers that has nothing to do with programming. CLAP deletes that afternoon — nothing system-wide, nothing to configure, nothing to uninstall.</p>
</section>

<section class="lx-section lx-split">
<div class="lx-split-copy">
<h2>Eighty libraries, one command each</h2>
<p>sqlite, cJSON, quickjs, raylib, sokol, fmt — eighty curated pins ship inside the tool, hashes verified against the real downloads. <code>clap add</code> fetches one, verifies the bytes again, and wires it into your build. No flags to learn.</p>
<p><a class="lx-link" href="REGISTRY.html">Browse the registry →</a></p>
</div>
<div class="lx-frag">
<div class="lx-frag-bar"><span>clap search json</span></div>
<pre class="lx-frag-body"><span class="dim">4 curated pins matching 'json'</span>
<!-- -->
<b>cjson</b>         ultralightweight JSON parser in C
<b>nlohmann-json</b>  JSON for Modern C++, single header
<b>parson</b>       lightweight JSON parser, mutation API
<b>yyjson</b>       the fastest JSON library for C</pre>
</div>
</section>

<section class="lx-section">
<h2>Windows executables from a Linux shell</h2>
<p class="lx-lead">Cross-compilation is a flag, not a project. Foreign binaries run in place — qemu-user for other architectures, wasmtime for WebAssembly, wine for a Windows smoke test.</p>
<div class="lx-proofs">
<div class="lx-proof-line"><code>hello-windows-x86_64.exe</code><span class="lx-proof-out">PE32+ executable, for MS Windows</span></div>
<div class="lx-proof-line"><code>hello.wasm</code><span class="lx-proof-out">WebAssembly module — runs in wasmtime</span></div>
<div class="lx-proof-line"><code>hello-aarch64</code><span class="lx-proof-out">static musl binary — runs through qemu</span></div>
</div>
</section>

<section class="lx-section lx-split">
<div class="lx-split-copy">
<h2>Every claim is recorded</h2>
<p>Features ship with unedited terminal recordings, and the registry is verified by execution, not compilation — 79 of 79 contracts run green natively, 77 of 77 through wine. Where something does not work, the documentation says so plainly.</p>
<p><a class="lx-link" href="DEMOS.html">Watch the recordings →</a></p>
</div>
<div class="lx-video-wrap">
<video class="lazy-video" muted loop playsinline preload="metadata" poster="/assets/demo-coldstart-poster.jpg" aria-label="Cold start: clap downloads its own toolchain and runs a C program on an empty machine" data-src="/assets/demo-coldstart.mp4"></video>
</div>
</section>

<section class="lx-section lx-install">
<h2>Install</h2>
<div class="lx-channels">
<div class="lx-channel"><span class="lx-channel-name">pip</span><code>pip install clap-compiler</code></div>
<div class="lx-channel"><span class="lx-channel-name">uv / pipx</span><code>uv tool install clap-compiler</code></div>
<div class="lx-channel"><span class="lx-channel-name">portable zip</span><a href="https://github.com/BRATAN-CORP/clap/releases">clap-portable.zip</a><span class="dim"> — no Python needed</span></div>
<div class="lx-channel"><span class="lx-channel-name">Scoop</span><code>scoop bucket add clap https://github.com/BRATAN-CORP/scoop-clap</code></div>
<div class="lx-channel"><span class="lx-channel-name">VS Code</span><a href="https://marketplace.visualstudio.com/items?itemName=bratan-corp.clap-compiler">CLAP Compiler extension</a></div>
</div>
<div class="lx-actions lx-close-actions">
<a class="lx-btn lx-btn-primary" href="TUTORIAL.html">Start the tutorial</a>
</div>
</section>

<footer class="lx-footer">
<p>CLAP is open source under MIT — <a href="https://github.com/BRATAN-CORP/clap">github.com/BRATAN-CORP/clap</a>. The honest boundaries live in <a href="PLATFORM_VALIDATION.html">platform validation</a>; every recording on the proof page is unedited.</p>
</footer>
