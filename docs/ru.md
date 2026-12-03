---
layout: landing-ru
title: CLAP — фронтенд компилятора C/C++ с нулевой установкой
description: Собирай C и C++ на чистой машине с одним лишь pip. Без MinGW, без Visual Studio, без Xcode.
permalink: /ru/
---

<div class="hero wrap">
<h1>Собирай C/C++ с <em>одним лишь pip</em></h1>
<p>Без MinGW. Без Visual Studio. Без Xcode. CLAP сам поднимает закреплённый, проверенный по хэшу приватный тулчейн и собирает твой код на совершенно чистой машине.</p>
<div class="install"><span class="p">$</span> pip install clap-compiler<br><span class="p">$</span> clap init hello && cd hello<br><span class="p">$</span> clap run<br><span class="c"># → Hello from CLAP</span></div>
<div><video class="demo" src="../assets/clap-demo.mp4" autoplay muted loop playsinline poster="../assets/clap-demo-poster.jpg"></video></div>
<div><a class="btn primary" href="https://github.com/BRATAN-CORP/clap#readme">Начать</a><a class="btn ghost" href="../README.html">Документация</a></div>
<p style="margin-top:22px"><a href="../index.html" style="color:var(--dim);font-size:14px">English version →</a></p>
</div>

<section class="wrap">
<h2>Всё, что нужно тулчейну в первый день</h2>
<div class="grid">
<div class="card"><h3>Нулевая установка</h3><p>Закреплённый zig-тулчейн с проверкой SHA-256 живёт в пользовательском кэше. Без прав администратора, без мусора в системе, воспроизводимо везде.</p></div>
<div class="card"><h3>Настоящие C и C++</h3><p>Не игрушечный язык и не подмножество — настоящий C/C++ через production-компилятор, включая смешанные проекты с корректной линковкой.</p></div>
<div class="card"><h3>Кросс-компиляция из коробки</h3><p>Собирай Windows .exe, Linux ARM64 или macOS-бинарники с любой машины одним флагом. Проверено инспекцией реальных артефактов.</p></div>
<div class="card"><h3>Тесты с настоящими ассертами</h3><p>doctest поднимается сам, закреплённый и проверенный — пиши TEST_CASE/CHECK без охоты за пакетами. Параллельный запуск, JUnit XML, fail-fast.</p></div>
<div class="card"><h3>Покрытие от компилятора</h3><p>gcov/llvm-cov с Cobertura XML, HTML и JSON-сводками и жёсткими порогами в CI — настоящая инструментация компилятора, один флаг, ноль плагинов.</p></div>
<div class="card"><h3>UBSan без установки</h3><p><code>--sanitize undefined</code> работает из коробки — undefined behaviour падает с точным диагнозом вместо тихой порчи результатов.</p></div>
<div class="card"><h3>Матричные сборки</h3><p>Одна команда — все таргеты: повтори <code>--profile</code> и собери бинарники для Windows, macOS и Linux за один вызов.</p></div>
<div class="card"><h3>Watch-режим</h3><p><code>clap run --watch</code> пересобирает и перезапускает при каждом сохранении — включая убийство дерева процессов зависшей программы.</p></div>
<div class="card"><h3>Интеграция с VS Code</h3><p>Опубликованное расширение: сборка/запуск/тесты в один клик, диагностика компилятора по мере набора, конфигурации отладчика, Test Explorer.</p></div>
<div class="card"><h3>CMake-проекты тоже</h3><p>Настоящий CMake/Ninja бэкенд, когда проект перерастает отдельные файлы — с тем же нулевым тулчейном под капотом.</p></div>
<div class="card"><h3>Дружественно к агентам</h3><p>Стабильный <code>--json</code> на каждой команде — для CI-пайплайнов и AI-агентов одинаково.</p></div>
<div class="card"><h3>Воспроизводимые зависимости</h3><p>Декларативные пины по URL и SHA-256 в clap.toml, кураторский реестр для типовых библиотек — сборка громко падает при дрейфе.</p></div>
</div>
</section>

<section class="wrap">
<div class="split">
<div>
<h3>Нулевая установка значит нулевая установка</h3>
<p>Ни компилятора, пустой кэш, чистая машина. Одна команда скачивает закреплённый, проверенный по SHA-256 тулчейн в пользовательский кэш — без прав администратора, без Visual Studio, без охоты за MinGW — затем собирает и запускает. Каждая машина, каждый раз, один и тот же компилятор.</p>
</div>
<video muted loop playsinline preload="metadata" poster="../assets/demo-coldstart-poster.jpg" aria-label="Холодный старт: clap скачивает собственный тулчейн и запускает C-программу на пустой машине" data-src="../assets/demo-coldstart.mp4"></video>
</div>
</section>

<section class="wrap">
<div class="split">
<div>
<h3>Библиотека в одно слово</h3>
<p>Подключаешь существующий код? <code>clap init --adopt</code> пишет только clap.toml вокруг твоих исходников — ничего не затирая. Затем одно слово добавляет библиотеку: в CLI встроено восемь кураторских пинов — <code>doctest</code>, <code>cjson</code>, <code>sqlite</code>, <code>nlohmann-json</code>, <code>argparse</code>, <code>stb-image</code>, <code>stb-image-write</code>, <code>miniaudio</code> (голый <code>clap add</code> их перечисляет), каждая загрузка перепроверяется по пину перед записью. Без поиска URL, без копирования хэшей, без флагов.</p>
<pre markdown="0">$ clap init --adopt .
$ clap add cjson
$ clap run
<span class="k">{"answer":42}</span></pre>
</div>
<video muted loop playsinline preload="metadata" poster="../assets/demo-lifecycle-poster.jpg" aria-label="clap init --adopt, затем clap add cjson, затем clap run с выводом JSON" data-src="../assets/demo-lifecycle.mp4"></video>
</div>
</section>

<section class="wrap">
<div class="split">
<div>
<h3>Компилируемые библиотеки с нулевой конфигурацией</h3>
<p>Некоторые библиотеки надо <em>компилировать</em>, а не просто включать — cJSON, SQLite, miniz. Объяви их исходники один раз, и они собираются как часть проекта: пин проверен по содержимому, include-путь автоматический, <code>sqlite3.c</code> компилируется в том же вызове zig, что и твои исходники. Без сабмодулей, без ExternalProject, без вложенных систем сборки.</p>
<pre markdown="0">[dependencies.cjson]
url = "https://…/v1.7.18.tar.gz"
sha256 = "3aa80684…"
sources = ["cJSON.c"]

$ clap sync && clap run
<span class="k">{"answer":42}</span></pre>
</div>
<video muted loop playsinline preload="metadata" poster="../assets/demo-compiled-deps-poster.jpg" aria-label="cJSON как декларативная зависимость, синхронизирована и запущена с нулём флагов" data-src="../assets/demo-compiled-deps.mp4"></video>
</div>
</section>

<section class="wrap">
<div class="split">
<div>
<h3>Кросс-компиляция становится кросс-запуском</h3>
<p>На Linux с qemu-user чужие архитектуры реально выполняются: собрал aarch64-бинарь на x86_64 — и сразу увидел его вывод. Без qemu честный отказ называет точную команду установки вместо молчаливого обмана.</p>
</div>
<video muted loop playsinline preload="metadata" poster="../assets/demo-crossrun-poster.jpg" aria-label="Запуск aarch64-бинаря на x86_64-машине" data-src="../assets/demo-crossrun.mp4"></video>
</div>
</section>

<section class="wrap">
<div class="split">
<div>
<h3>C в WebAssembly — та же одна команда</h3>
<p><code>--target wasm32-wasi</code> собирает твой C в настоящий WebAssembly, исполняемый в Node.js WASI — без emscripten и многогигабайтных SDK. Произвольные таргеты zig работают как есть.</p>
</div>
<video muted loop playsinline preload="metadata" poster="../assets/demo-wasm-poster.jpg" aria-label="C собирается в wasm и исполняется в Node.js" data-src="../assets/demo-wasm.mp4"></video>
</div>
</section>

<section class="wrap">
<div class="split">
<div>
<h3>Твой CMake-проект без хостового тулинга</h3>
<p><code>clap cmake .</code> гоняет существующий CMakeLists с приватным тулчейном — без установленных cmake/ninja в системе. Проверено на реальных проектах.</p>
</div>
<video muted loop playsinline preload="metadata" poster="../assets/demo-cmake-poster.jpg" aria-label="Существующий CMake-проект собирается через clap" data-src="../assets/demo-cmake.mp4"></video>
</div>
</section>

<section class="wrap">
<div class="split">
<div>
<h3>Твой редактор уже умеет</h3>
<p>Расширение для VS Code кладёт весь workflow тебе под руку: создание проекта из палитры команд, doctest-кейсы сами находятся в нативном Test Explorer — жми на стрелку, смотри как зеленеют. Таски, диагностика, IntelliSense и F5-дебаг в комплекте; расширение драйвит тот же бинарь <code>clap</code>, никакой параллельной реализации.</p>
<pre markdown="0"><span class="c"># внутри редактора</span>
CLAP: New Project from Template
CLAP: Watch Run
<span class="k">test_math — 3 passed, 0 failed</span></pre>
<p class="dim"><a href="https://marketplace.visualstudio.com/items?itemName=bratan-corp.clap-compiler">VS Code Marketplace →</a>&nbsp;&nbsp;·&nbsp;&nbsp;<a href="../IDE_INTEGRATION.html">другие редакторы: clangd, neovim, CLion →</a></p>
</div>
<video class="lazy-video" muted loop playsinline preload="metadata" poster="../assets/demo-vscode-poster.png" aria-label="расширение VS Code: создание проекта из палитры, doctest-кейсы в нативном Test Explorer, всё зелёное" data-src="../assets/demo-vscode.mp4"></video>
</div>
</section>

<section class="wrap">
<div class="split">
<div>
<h3>Когда первая сборка падает</h3>
<p>Момент, решающий, продолжит ли новичок: строки прогресса говорят, <em>что</em> происходит, словами, а не шелл-шумом — и ошибка компилятора владеет экраном: с кареткой, строкой и подсказкой фикса. Поправил, перезапустил, поехал дальше. Без археологии логов.</p>
<pre markdown="0">$ clap build main.c
<span class="k">[1/2] compiling main.c
main.c:3:26: error: expected ';' after expression
    printf("hello world")
                          ^
                          ;</span></pre>
</div>
<video class="lazy-video" muted loop playsinline preload="metadata" poster="../assets/demo-firstfail-poster.jpg" aria-label="первая ошибка сборки: чистый вывод, потом исправлено и работает" data-src="../assets/demo-firstfail.mp4"></video>
</div>
</section>

<section class="wrap">
<div class="split">
<div>
<h3>Windows — первоклассный гражданин</h3>
<p>Настоящий PowerShell на Windows Server: init, run, watch-пересборка. Без Visual Studio, без MinGW — только Python и pip.</p>
</div>
<video muted loop playsinline preload="metadata" poster="../assets/clap-windows-demo-poster.jpg" aria-label="Живой PowerShell на Windows Server" data-src="../assets/clap-windows-demo.mp4"></video>
</div>
</section>

<section class="wrap" id="benchmarks">
<h2 style="margin-bottom:8px">Измерено, а не обещано</h2>
<p class="lede" style="margin-bottom:18px">Цифры с обычной Linux-машины. Каждая воспроизводится командами с этой страницы.</p>
<div class="grid" style="margin-bottom:42px">
<div class="card"><h3>0.22с — hello world</h3><p>Холодная компиляция+линковка свежего <code>clap init</code> скелета, тулчейн уже в кэше. Проверка без изменений — 0.11с; пересборка с object-cache — 0.14с.</p></div>
<div class="card"><h3>~40с — первый запуск</h3><p>Самый первый запуск на чистой машине: тулчейн скачивается, проверяется по хэшу и распаковывается один раз. Всё после этого работает офлайн — смотри в видео cold-start выше.</p></div>
<div class="card"><h3>18с — SQLite, 4.1с — Lua</h3><p>Настоящий амальгамированный C: sqlite3.c — ~250 тысяч строк за 18с вхолодную; весь интерпретатор Lua — 4.1с. Объектники зависимостей кэшируются как всё остальное.</p></div>
<div class="card"><h3>Честные накладные расходы: ~120мс</h3><p>CLAP написан на Python, поэтому тривиальная сборка платит ~120мс фиксированного старта сверх прямого вызова компилятора (60мс напрямую против 180мс тёплой сборки игрушечного файла). На чём-то реальном это шум — 0.7% от сборки SQLite. Мы измерили это, потому что вы бы измерили.</p></div>
<div class="card"><h3>Та же скорость для любого таргета</h3><p>Кросс-компиляция — это кодогенерация, а не эмуляция: сборка под windows-x86_64 или aarch64-linux-musl стоит столько же, сколько нативная. Чужие бинарники стоят дороже только когда их <em>запускают</em> под qemu.</p></div>
</div>
</section>

<section class="wrap" id="faq">
<h2 style="margin-bottom:18px">Честные ответы</h2>
<details class="faq"><summary>CLAP — это компилятор?</summary><p>Нет — CLAP это <em>фронтенд</em> компилятора. Он скачивает, проверяет и драйвит приватный zig-тулчейн (zig cc/c++ — под капотом clang), чтобы ты ничего не ставил и не настраивал. Компилятор — настоящий clang; нулевая установка — заслуга CLAP.</p></details>
<details class="faq"><summary>Что буквально значит «нулевая установка»?</summary><p>Машина, на которой есть только Python: <code>pip install clap-compiler</code>, пишешь hello.c, <code>clap run hello.c</code>. При первом запуске CLAP скачивает закреплённый тулчейн в свой кэш с проверкой хэша. Без Visual Studio, без MinGW, без предложений Xcode, без редактирования PATH.</p></details>
<details class="faq"><summary>Работает ли офлайн?</summary><p>После первого скачивания тулчейна — да: сборки, тесты, watch-режим, кросс-компиляция работают офлайн. Скачивание зависимостей, понятно, требует сети один раз; дальше завендоренное дерево локально и закреплено.</p></details>
<details class="faq"><summary>Это пакетный менеджер?</summary><p>Нет, и не притворяется. Библиотеки, распространяемые архивами исходников (single-header, амальгамы, малые библиотеки типа cJSON), вендорятся с хэш-пинами и нулевой конфигурацией. Библиотеки с собственными системами сборки — curl, openssl — подключаются честным путём: pkg-config с <code>clap lock</code>/<code>clap deps</code> или их собственный CMake. Граница задокументирована, а не замята.</p></details>
<details class="faq"><summary>Чем не устраивает CMake + системный компилятор?</summary><p>Тем, что «установи системный компилятор» — это и есть шаг, съедающий вечер, особенно на Windows. Ставка CLAP: тулчейн должен быть деталью, а не квестом. Если у тебя уже всё настроено, CLAP всё равно даёт кросс-компиляцию одной командой, хэш-пины зависимостей и одинаковую сборку на каждой машине, включая CI.</p></details>
<details class="faq"><summary>А чем плох <code>gcc main.c -o hello</code>?</summary><p>Ничем — если gcc уже стоит, один файл действительно так прост, и CLAP для этого не нужен. Два честных «но». Первое: на чистой машине gcc нет — на Windows его не было никогда, и стандартные ответы (инсталлер MSVC, зеркала MinGW, MSYS2) — это вечер, а не минута. Второе: один файл — это где начинаются вопросы, а не где они кончаются: второй файл, первый тест, первая библиотека, статический бинарь для сервера. CLAP существует для всего, что идёт после того, как <code>gcc main.c</code> перестаёт быть всей историей — и для первого часа, когда gcc ещё просто не существует.</p></details>
<details class="faq"><summary>Я не хочу ставить Python ради C-инструмента.</summary><p>Понятно — бери <a href="https://github.com/BRATAN-CORP/clap/releases">portable zip</a> из релизов: самодостаточный, Python внутри, ничего не ставится в систему, удаляется стиранием папки. Python — это транспорт и клей CLAP, а не зависимость, о которой надо думать; сам компилятор — настоящий clang и в рантайме Python не касается.</p></details>
<details class="faq"><summary>Разве <code>clap</code> — не Rust-крейт?</summary><p>Да — Rust-крейт был первым, коллизия настоящая. Здесь CLAP — это «C Like A Python», пакет и бинарь называются <code>clap-compiler</code>/<code>clap</code> в другой экосистеме. Если проект перерастёт шутку, переименование обсуждается — трекается в <a href="https://github.com/BRATAN-CORP/clap/issues/414">issue #414</a>.</p></details>
<details class="faq"><summary>Кто проверяет все эти заявления?</summary><p>Каждая фича поставляется с её проверкой: живые записи на этой странице (последние кадры инспектированы), нативная валидация на Windows/macOS/Linux и тест-сьют в CI на всех трёх ОС. Там, где что-то не работает — например, запуск Windows-бинаря на Linux — в документации сказано прямо.</p></details>
</section>

<section class="wrap">
<h2>Установка</h2>
<div class="install" style="margin-top:0"><span class="p">$</span> pip install clap-compiler<br><span class="c"># Windows/macOS/Linux — нужен только Python 3.10+</span></div>
<p style="margin-top:20px;color:var(--dim)">Полная документация — в <a href="https://github.com/BRATAN-CORP/clap/blob/main/README.ru.md">README на русском</a> и <a href="../README.html">английской документации</a>.</p>
</section>

<script>
// Progressive enhancement: below-fold demo videos only download when near the viewport.
// Without JS the posters still render and the page is fully readable.
(function () {
  var videos = document.querySelectorAll("video[data-src]");
  if (!videos.length || !("IntersectionObserver" in window)) {
    videos.forEach(function (v) { v.src = v.dataset.src; v.autoplay = true; });
    return;
  }
  var observer = new IntersectionObserver(function (entries) {
    entries.forEach(function (entry) {
      if (!entry.isIntersecting) return;
      var v = entry.target;
      v.src = v.dataset.src;
      v.autoplay = true;
      v.muted = true;
      v.play().catch(function () {});
      observer.unobserve(v);
    });
  }, { rootMargin: "400px" });
  videos.forEach(function (v) { observer.observe(v); });
})();

// Click-to-copy on every pre block — install commands should be one click.
document.querySelectorAll("pre").forEach(function (pre) {
  if (pre.querySelector(".copy-btn")) return;
  var btn = document.createElement("button");
  btn.className = "copy-btn";
  btn.type = "button";
  btn.textContent = "copy";
  btn.addEventListener("click", function () {
    var clone = pre.cloneNode(true); var b = clone.querySelector(".copy-btn"); if (b) b.remove(); var text = clone.innerText;
    var done = function () {
      btn.textContent = "copied";
      btn.classList.add("copied");
      setTimeout(function () { btn.textContent = "copy"; btn.classList.remove("copied"); }, 1400);
    };
    var legacy = function () {
      var ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      try { document.execCommand("copy"); done(); } catch (e) {}
      ta.remove();
    };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(done, legacy);
    } else {
      legacy();
    }
  });
  pre.appendChild(btn);
});
</script>
