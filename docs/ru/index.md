---
sidebar: false
aside: false
outline: false
title: CLAP — компиляция C/C++ без установки чего-либо
description: Компилируй C и C++ на чистой машине одним pip. Без MinGW, без Visual Studio, без Xcode.
---

<div class="hero wrap">
<h1>Пишешь C. Запускаешь.<br><em>Ничего не устанавливая.</em></h1>
<p>CLAP — небольшой инструмент, который компилирует и запускает C и C++ на любой машине — даже на той, где никогда не было компилятора. Без Visual Studio, без MinGW, без Xcode, без дня настройки. Ставится один Python-пакет; всё остальное приходит само, с проверкой.</p>
<div class="install"><span class="p">$</span> pip install clap-compiler<br><span class="p">$</span> clap init hello && cd hello<br><span class="p">$</span> clap run<br><span class="c"># → Hello from CLAP</span></div>
<div><a class="btn primary" href="TUTORIAL.html">Начать — 10 минут</a><a class="btn ghost" href="../README.html">Документация</a></div>
<p style="margin-top:22px"><a href="../" style="color:var(--dim);font-size:14px">English version →</a></p>
</div>

<section class="wrap">
<h2>Какую проблему решает?</h2>
<p style="max-width:760px">Спроси любого, кто пробовал скомпилировать C на чистой Windows-машине. Компилятора нет. Официальные ответы — многогигабайтный установщик Visual Studio, зеркала MinGW, MSYS2 — превращают первый час обучения в день настройки, не имеющей ничего общего с программированием. macOS заставляет ставить инструменты Xcode; на Linux проще, пока не понадобится второй файл, первый тест, первая библиотека.</p>
<p style="max-width:760px">CLAP убирает эту стену полностью. При первом запуске он скачивает собственный приватный компилятор — одну точную версию, с проверкой контрольной суммы, в свою папку, ничего не меняя в системе — и собирает твой код им. Один и тот же компилятор на каждой машине: твоей, друга, CI.</p>
</section>

<section class="wrap">
<h2>Посмотри, как это происходит на пустой машине</h2>
<p style="max-width:760px">Одна настоящая запись, без макетов: машина без компилятора и с пустым кэшем. CLAP один раз скачивает тулчейн, собирает и запускает программу на C. Это единственное видео на странице — всё остальное можешь попробовать сам за минуту.</p>
<video class="lazy-video" muted loop playsinline preload="metadata" poster="/assets/demo-coldstart-poster.jpg" aria-label="Холодный старт: clap скачивает свой тулчейн и запускает программу на пустой машине" data-src="/assets/demo-coldstart.mp4" style="max-width:820px;width:100%;border-radius:8px"></video>
<p class="dim" style="margin-top:10px">Не веришь? У каждой фичи есть своя необрезанная запись на <a href="../DEMOS.html">странице доказательств</a>.</p>
</section>

<section class="wrap">
<h2>Что ты получаешь</h2>
<div class="grid">
<div class="card"><h3>Компилятор, который просто появляется</h3><p>Без прав администратора, ничего общесистемного. Первый запуск один раз скачивает и проверяет тулчейн; дальше всё работает офлайн.</p></div>
<div class="card"><h3>Библиотеки одним словом</h3><p><code>clap add sqlite</code> — и она твоя, с проверкой хэша, без единого флага. Внутри инструмента встроено семьдесят девять кураторских пинов: JSON, сжатие, аудио, скриптовые языки, тестирование.</p></div>
<div class="card"><h3>Тесты, которые бегут сами</h3><p>Положи файл в <code>tests/</code> — <code>clap test</code> найдёт его. Настоящие фреймворки вроде doctest пинятся как dev-зависимости, которые никогда не попадают в боевые сборки.</p></div>
<div class="card"><h3>Ошибки, которые можно прочитать</h3><p>Когда сборка падает, ошибка компилятора владеет экраном — строка, каретка, подсказка исправления. Без археологии по логам в первый же день.</p></div>
<div class="card"><h3>Exe для Windows с Linux, и обратно</h3><p>Кросс-компиляция — флаг, а не проект. Статические бинарники для серверов, WebAssembly, релизные архивы под каждую платформу одной командой.</p></div>
<div class="card"><h3>Твой редактор уже подключён</h3><p>Расширение VS Code создаёт проекты, показывает тесты в нативном Test Explorer и гоняет тот же бинарь <code>clap</code> — без параллельной реализации, которая могла бы разъехаться.</p></div>
</div>
</section>

<section class="wrap">
<h2>Попробуй за шестьдесят секунд</h2>
<div class="install" style="max-width:720px"><span class="p">$</span> pip install clap-compiler<br><span class="p">$</span> clap init hello && cd hello<br><span class="p">$</span> clap run<br><span class="c"># Hello from CLAP — первый запуск один раз скачивает тулчейн</span><br><br><span class="p">$</span> clap add cjson<br><span class="c"># запинен cJSON — используй: #include &lt;cjson/cJSON.h&gt;</span></div>
<p style="margin-top:14px">Дальше <a href="TUTORIAL.html">туториал</a> ведёт от нуля до протестированного проекта за десять минут — каждая команда в нём выполнена до того, как была записана.</p>
</section>

<section class="wrap">
<h2>Честные ответы на честные вопросы</h2>
<details class="faq"><summary>CLAP — это компилятор?</summary><p>Нет — это <em>фронтенд</em> компилятора. Он скачивает, проверяет и гоняет приватный тулчейн (внутри настоящий clang), чтобы ты ничего не устанавливал и не настраивал. Компиляция — настоящий clang; ноль настройки — это CLAP.</p></details>
<details class="faq"><summary>Чем плох просто <code>gcc main.c</code>?</summary><p>Ничем — если gcc уже стоит на машине, один файл правда настолько прост. Два честных «но»: на чистой машине gcc нет (на Windows его не было никогда), и один файл — это где начинаются настоящие вопросы, а не где они кончаются: второй файл, первый тест, первая библиотека. CLAP существует для всего, что после <code>gcc main.c</code>.</p></details>
<details class="faq"><summary>Я уже использую CMake. Мне это надо?</summary><p>Оставляй свой CMake-проект — <code>clap cmake .</code> гоняет его приватным тулчейном, без установки cmake и ninja в систему. CLAP заменяет день настройки, а не твои билд-файлы.</p></details>
<details class="faq"><summary>Работает ли офлайн?</summary><p>После первой загрузки тулчейна — да: сборки, тесты, watch-режим, кросс-компиляция идут офлайн. <code>--offline</code> запрещает даже обращаться в сеть.</p></details>
<details class="faq"><summary>Не хочу ставить Python ради C-инструмента.</summary><p>Справедливо — бери <a href="https://github.com/BRATAN-CORP/clap/releases">портативный zip</a>: полностью самодостаточный, Python внутри, ничего в систему не ставится, удалил папку — удалил всё. Сам компилятор Python при работе вообще не касается.</p></details>
<details class="faq"><summary>Кто проверяет все эти обещания?</summary><p>У каждой фичи есть эвиденс: необрезанные записи на <a href="../DEMOS.html">странице доказательств</a>, нативная валидация Windows/macOS/Linux в <a href="../PLATFORM_VALIDATION.html">platform validation</a> и тестовый сьют, гоняющийся в CI на всех трёх системах. Где что-то не работает — доки говорят прямо.</p></details>
</section>

<section class="wrap">
<h2>Сравнение</h2>
<div class="tablewrap"><table>
<tr><th></th><th>CLAP</th><th>голый CMake</th><th>Meson / xmake</th></tr>
<tr><td>Компилятор на Windows</td><td>скачивается и проверяется автоматически</td><td>ставишь MSVC/MinGW сам</td><td>ставишь компилятор сам</td></tr>
<tr><td>Язык сборки для изучения</td><td>никакой — или гоняет существующий CMake</td><td>язык CMake</td><td>свои DSL</td></tr>
<tr><td>Первый <code>hello</code></td><td><code>clap init hello && clap run</code></td><td>пиши CMakeLists, configure, build</td><td>пиши build-файл, setup, compile</td></tr>
<tr><td>Одинаковый компилятор везде</td><td>запиненная версия + проверка SHA-256</td><td>зависит от системы</td><td>зависит от системы</td></tr>
</table></div>
</section>

<section class="wrap">
<h2>Установка</h2>
<div class="tablewrap"><table>
<tr><th>Канал</th><th>Команда</th></tr>
<tr><td><strong>Одной строкой</strong></td><td><code>irm https://bratan-corp.github.io/clap/install.ps1 | iex</code> (Windows) · <code>curl -fsSL https://bratan-corp.github.io/clap/install.sh | sh</code> (Linux/macOS)</td></tr>
<tr><td>PyPI</td><td><code>pip install clap-compiler</code></td></tr>
<tr><td>uv / pipx</td><td><code>uv tool install clap-compiler</code></td></tr>
<tr><td>Портативный zip</td><td><code>clap-portable.zip</code> из <a href="https://github.com/BRATAN-CORP/clap/releases">релизов</a> — Python не нужен</td></tr>
<tr><td>Scoop</td><td><code>scoop bucket add clap https://github.com/BRATAN-CORP/scoop-clap</code></td></tr>
<tr><td>VS Code</td><td><a href="https://marketplace.visualstudio.com/items?itemName=bratan-corp.clap-compiler">расширение CLAP Compiler</a></td></tr>
</table></div>
<p class="dim" style="margin-top:8px">Каждый канал проверен end-to-end — эвиденс в <a href="../PLATFORM_VALIDATION.html">platform validation</a>.</p>
</section>

<section class="wrap">
<h2>Документация</h2>
<div class="grid">
<div class="card"><h3><a style="color:var(--text);text-decoration:none" href="TUTORIAL.html">Туториал</a></h3><p>Первые десять минут: от нуля до протестированного проекта.</p></div>
<div class="card"><h3><a style="color:var(--text);text-decoration:none" href="../DEMOS.html">Страница доказательств</a></h3><p>Каждая фича как необрезанная запись настоящего запуска.</p></div>
<div class="card"><h3><a style="color:var(--text);text-decoration:none" href="../COMMANDS.html">Справочник команд</a></h3><p>Каждая команда, флаг, шаблон, профиль и фича зависимостей.</p></div>
<div class="card"><h3><a style="color:var(--text);text-decoration:none" href="../REGISTRY.html">Реестр библиотек</a></h3><p>Все семьдесят восемь кураторских пинов по категориям с честными пометками о платформах.</p></div>
<div class="card"><h3><a style="color:var(--text);text-decoration:none" href="../CONFIGURATION.html">Конфигурация</a></h3><p>Каждый ключ clap.toml — неизвестные ключи падают явно, а не игнорируются молча.</p></div>
<div class="card"><h3><a style="color:var(--text);text-decoration:none" href="../CROSS_COMPILATION.html">Кросс-компиляция</a></h3><p>Каждая цель из одной установки — проверенные формы артефактов, честные оговорки.</p></div>
<div class="card"><h3><a style="color:var(--text);text-decoration:none" href="../TROUBLESHOOTING.html">Решение проблем</a></h3><p>Настоящие проблемы с настоящими решениями — каждая воспроизведена до записи.</p></div>
<div class="card"><h3><a style="color:var(--text);text-decoration:none" href="../PERFORMANCE.html">Производительность</a></h3><p>Измеренные цифры холодных/no-op/инкрементальных сборок, включая честные накладные расходы.</p></div>
<div class="card"><h3><a style="color:var(--text);text-decoration:none" href="../IDE_INTEGRATION.html">Интеграция с IDE</a></h3><p>VS Code, clangd, neovim, CLion — настоящий IntelliSense из настоящих флагов сборки.</p></div>
<div class="card"><h3><a style="color:var(--text);text-decoration:none" href="../ROADMAP.html">Дорожная карта</a></h3><p>Куда движется проект, с видимыми завершёнными вехами.</p></div>
</div>
</section>
