---
sidebar: false
pageClass: lx-landing
aside: false
outline: false
prev: false
next: false
title: CLAP — компилятор C/C++, который устанавливается сам
description: Компилируйте C и C++ на чистой машине одним pip. Без Visual Studio, без MinGW, без Xcode.
---

<div class="lx-hero">
<div class="lx-hero-copy" data-enter>
<h1>Компилятор C/C++, который устанавливается сам.</h1>
<p class="lx-sub">Один pip-пакет скачивает собственный тулчейн с проверкой контрольных сумм и собирает ваш код им — один и тот же компилятор на вашей машине, у коллеги и в CI.</p>
<div class="lx-actions">
<a class="lx-btn lx-btn-primary" href="TUTORIAL.html">Пройти туториал</a>
<a class="lx-btn lx-btn-ghost" href="DEMOS.html">Смотреть доказательства</a>
</div>
<p class="lx-lang"><a href="../">English version →</a></p>
</div>
<div class="lx-term" data-term>
<div class="lx-term-bar"><i></i><i></i><i></i><span>clap — первая минута</span></div>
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
<p class="lx-bigline">Без Visual Studio.<br/>Без MinGW.<br/>Без Xcode.</p>
<p class="lx-moment-copy">Первый час знакомства с C на чистой машине — это день установщиков, не имеющий отношения к программированию. CLAP стирает этот день — ничего системного, ничего настраивать, нечего удалять потом.</p>
</section>

<section class="lx-section lx-split">
<div class="lx-split-copy">
<h2>Восемьдесят библиотек, одна команда на каждую</h2>
<p>sqlite, cJSON, quickjs, raylib, sokol, fmt — восемьдесят кураторских пинов встроены в инструмент, хэши сверены с реальными загрузками. <code>clap add</code> скачивает нужную, проверяет байты заново и подключает к сборке. Ни одного флага учить не надо.</p>
<p><a class="lx-link" href="../REGISTRY.html">Открыть реестр →</a></p>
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
<h2>Windows-исполняемые файлы из Linux-шелла</h2>
<p class="lx-lead">Кросс-компиляция — это флаг, а не проект. Чужие бинарники исполняются на месте — qemu-user для других архитектур, wasmtime для WebAssembly, wine для smoke-теста Windows.</p>
<div class="lx-proofs">
<div class="lx-proof-line"><code>hello-windows-x86_64.exe</code><span class="lx-proof-out">PE32+ executable, for MS Windows</span></div>
<div class="lx-proof-line"><code>hello.wasm</code><span class="lx-proof-out">модуль WebAssembly — исполняется в wasmtime</span></div>
<div class="lx-proof-line"><code>hello-aarch64</code><span class="lx-proof-out">статический musl-бинарь — исполняется через qemu</span></div>
</div>
</section>

<section class="lx-section lx-split">
<div class="lx-split-copy">
<h2>Каждое утверждение записано на видео</h2>
<p>Фичи выходят с немонтированными записями терминала, а реестр проверяется исполнением, а не компиляцией — 79 из 79 контрактов зелёные нативно, 77 из 77 через wine. Где что-то не работает, документация говорит об этом прямо.</p>
<p><a class="lx-link" href="DEMOS.html">Смотреть записи →</a></p>
</div>
<div class="lx-video-wrap">
<video class="lazy-video" muted loop playsinline preload="metadata" poster="/assets/demo-coldstart-poster.jpg" aria-label="Холодный старт: clap скачивает собственный тулчейн и запускает программу на пустой машине" data-src="/assets/demo-coldstart.mp4"></video>
</div>
</section>

<section class="lx-section lx-install">
<h2>Установка</h2>
<div class="lx-channels">
<div class="lx-channel"><span class="lx-channel-name">pip</span><code>pip install clap-compiler</code></div>
<div class="lx-channel"><span class="lx-channel-name">uv / pipx</span><code>uv tool install clap-compiler</code></div>
<div class="lx-channel"><span class="lx-channel-name">portable zip</span><a href="https://github.com/BRATAN-CORP/clap/releases">clap-portable.zip</a><span class="dim"> — Python не нужен</span></div>
<div class="lx-channel"><span class="lx-channel-name">Scoop</span><code>scoop bucket add clap https://github.com/BRATAN-CORP/scoop-clap</code></div>
<div class="lx-channel"><span class="lx-channel-name">VS Code</span><a href="https://marketplace.visualstudio.com/items?itemName=bratan-corp.clap-compiler">расширение CLAP Compiler</a></div>
</div>
<div class="lx-actions lx-close-actions">
<a class="lx-btn lx-btn-primary" href="TUTORIAL.html">Пройти туториал</a>
</div>
</section>

<footer class="lx-footer">
<p>CLAP — открытый код под MIT: <a href="https://github.com/BRATAN-CORP/clap">github.com/BRATAN-CORP/clap</a>. Честные границы задокументированы в <a href="../PLATFORM_VALIDATION.html">platform validation</a>; каждая запись на странице доказательств немонтированная.</p>
</footer>
