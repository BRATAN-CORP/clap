import DefaultTheme from 'vitepress/theme'
import { onContentUpdated } from 'vitepress'
import './custom.css'

function resolveVideoSrc(src) {
  // data-src is a custom attribute, so unlike poster= the vitepress asset
  // pipeline does not rewrite it with the site base. Root-absolute paths
  // must pick up the base here or every video 404s on the deployed site.
  const base = import.meta.env.BASE_URL || '/'
  if (src.startsWith('/') && base !== '/') return base.replace(/\/$/, '') + src
  return src
}

function escapeHtml(t) {
  return t.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
}

// ---------- the hero shell: the product's own UI, actually live ----------
// The terminal on the landing is not a recording: after one autoplay pass
// it hands control to the visitor. Every command answers with output
// captured from real runs of the real tool. The script itself is data in
// the page (a hidden pre with JSON), so the EN and RU landings carry
// their own localized copy without touching this engine.
function setupShells() {
  document.querySelectorAll('[data-shell]').forEach((shell) => {
    if (shell.dataset.shellStarted) return
    shell.dataset.shellStarted = '1'
    const scriptEl = shell.querySelector('[data-shell-data]')
    const outEl = shell.querySelector('[data-shell-out]')
    const echoEl = shell.querySelector('[data-shell-echo]')
    if (!scriptEl || !outEl || !echoEl) return
    let data
    try {
      data = JSON.parse(scriptEl.textContent)
    } catch {
      return
    }
    const answers = data.answers || {}
    const autoplay = data.autoplay || []
    const hint = data.hint || "type 'help'"
    const localizedUnknown = data.unknown || 'command not found'

    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    let live = false // visitor control taken
    let buffer = ''
    let timers = []

    function paint() {
      outEl.innerHTML = buffer
      outEl.scrollTop = outEl.scrollHeight
    }
    function println(html) {
      buffer += html + '\n'
      paint()
    }
    function printOut(text, cls) {
      // multi-line output keeps its line structure inside one block
      const lines = String(text).split('\n')
      for (const line of lines) {
        println('<span class="' + (cls || '') + '">' + escapeHtml(line) + '</span>')
      }
    }
    function stopAutoplay() {
      timers.forEach((t) => clearTimeout(t))
      timers = []
    }
    function after(ms, fn) {
      timers.push(setTimeout(fn, ms))
    }

    function answer(raw) {
      const cmd = raw.trim()
      println('<span class="sh-p">$</span> ' + escapeHtml(cmd))
      if (!cmd) return
      if (cmd === 'clear') {
        buffer = ''
        paint()
        return
      }
      const key = cmd.replace(/\s+/g, ' ')
      const hit = answers[key]
      if (hit) {
        printOut(hit.out, hit.cls)
      } else if (key.startsWith('clap ') || key.startsWith('pip ') || key === 'clap' || key === 'pip') {
        printOut(key.split(' ')[0] + ': ' + localizedUnknown + " — try 'help'", 'sh-err')
      } else {
        printOut('sh: ' + key.split(' ')[0] + ': ' + localizedUnknown, 'sh-err')
      }
    }

    // ---------- input handling: the shell is genuinely typeable ----------
    // direct keydown capture on the focusable shell body — no hidden input,
    // no focus fights. printable characters append, Backspace deletes,
    // Enter submits. mobile visitors get the autoplay plus the hint line;
    // the shell is a desktop delight, not a mobile form.
    let typed = ''
    const typedEl = echoEl.querySelector('[data-shell-typed]')
    function takeControl() {
      if (live) return
      live = true
      stopAutoplay()
      echoEl.hidden = false
      paint()
    }
    const bodyEl = shell.querySelector('.tz-shell-body') || shell
    if (!bodyEl.hasAttribute('tabindex')) bodyEl.setAttribute('tabindex', '0')

    // touch devices: virtual keyboards only open for a real input element,
    // so coarse pointers get one — invisible but present, synced into the
    // same typed model. desktop keeps the direct keydown capture above it.
    const coarse = window.matchMedia && window.matchMedia('(pointer: coarse)').matches
    let mobileInput = null
    if (coarse) {
      mobileInput = document.createElement('input')
      mobileInput.className = 'tz-shell-mobile-input'
      mobileInput.type = 'text'
      mobileInput.setAttribute('autocapitalize', 'off')
      mobileInput.setAttribute('autocomplete', 'off')
      mobileInput.setAttribute('autocorrect', 'off')
      mobileInput.setAttribute('spellcheck', 'false')
      mobileInput.setAttribute('aria-label', bodyEl.getAttribute('aria-label') || 'terminal input')
      shell.appendChild(mobileInput)
      mobileInput.addEventListener('input', () => {
        takeControl()
        typed = mobileInput.value
        typedEl.textContent = typed
      })
      mobileInput.addEventListener('keydown', (e) => {
        if (e.key !== 'Enter') return
        e.preventDefault()
        takeControl()
        const value = typed
        typed = ''
        typedEl.textContent = ''
        mobileInput.value = ''
        answer(value)
      })
    }

    shell.addEventListener('pointerdown', (e) => {
      // focus the shell so keydown reaches it; prevent text-selection focus theft
      e.preventDefault()
      takeControl()
      if (mobileInput) mobileInput.focus({ preventScroll: true })
      else bodyEl.focus({ preventScroll: true })
    })
    bodyEl.addEventListener('keydown', (e) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return
      if (e.key === 'Enter') {
        e.preventDefault()
        takeControl()
        const value = typed
        typed = ''
        typedEl.textContent = ''
        answer(value)
        return
      }
      if (e.key === 'Backspace') {
        e.preventDefault()
        takeControl()
        typed = typed.slice(0, -1)
        typedEl.textContent = typed
        return
      }
      if (e.key.length === 1) {
        e.preventDefault()
        takeControl()
        typed += e.key
        typedEl.textContent = typed
      }
    })

    if (reduced) {
      // no autoplay, no typing theatre: print the session, hand over control
      for (const step of autoplay) {
        if (step.cmd) println('<span class="sh-p">$</span> ' + escapeHtml(step.cmd))
        else printOut(step.out, step.cls)
      }
      println('<span class="sh-hint">' + escapeHtml(hint) + '</span>')
      echoEl.hidden = false
      return
    }

    // ---------- autoplay: one pass of the first minute, then the hint ----------
    let stepIndex = 0
    let charIndex = 0
    let typingLine = ''
    function renderTyping() {
      paint()
      // transient typing line lives after the committed buffer
      outEl.innerHTML = buffer + '<span class="sh-p">$</span> ' + escapeHtml(typingLine) + '<span class="sh-caret"></span>'
      outEl.scrollTop = outEl.scrollHeight
    }
    function play() {
      if (live) {
        // visitor interrupted mid-typing: commit nothing, just stop
        paint()
        return
      }
      if (stepIndex >= autoplay.length) {
        typingLine = ''
        paint()
        println('<span class="sh-hint">' + escapeHtml(hint) + '</span>')
        echoEl.hidden = false
        return
      }
      const step = autoplay[stepIndex]
      if (step.out) {
        typingLine = ''
        printOut(step.out, step.cls)
        after(step.pause || 300, () => { stepIndex += 1; play() })
        return
      }
      const text = step.cmd
      if (charIndex <= text.length) {
        typingLine = text.slice(0, charIndex)
        renderTyping()
        const jitter = 24 + Math.random() * 40
        after(jitter, () => { charIndex += 1; play() })
      } else {
        println('<span class="sh-p">$</span> ' + escapeHtml(text))
        typingLine = ''
        charIndex = 0
        after(320, () => { stepIndex += 1; play() })
      }
    }

    if (!('IntersectionObserver' in window)) {
      play()
      return
    }
    const observer = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          observer.disconnect()
          play()
        }
      })
    }, { threshold: 0.25 })
    observer.observe(shell)
  })
}

function setupLazyVideos() {
  const videos = document.querySelectorAll('video[data-src]')
  if (!videos.length) return
  if (!('IntersectionObserver' in window)) {
    videos.forEach((v) => { v.src = resolveVideoSrc(v.dataset.src); v.autoplay = true })
    return
  }
  const observer = new IntersectionObserver((entries) => {
    entries.forEach((entry) => {
      if (!entry.isIntersecting) return
      const v = entry.target
      if (v.src) return
      v.src = resolveVideoSrc(v.dataset.src)
      v.autoplay = true
      v.muted = true
      v.play().catch(() => {})
      observer.unobserve(v)
    })
  }, { rootMargin: '400px' })
  videos.forEach((v) => { if (!v.src) observer.observe(v) })
}

// ---------- playable arcade embed: snake or pong, loaded only when visible ----------
function setupSnakeEmbed() {
  const frames = document.querySelectorAll('iframe[data-snake-src]:not([data-arcade-ready])')
  if (!frames.length) return
  frames.forEach((frame) => { frame.dataset.arcadeReady = '1' })
  const load = (frame) => {
    const src = frame.dataset.snakeSrc
    if (frame.src && frame.src.endsWith(src)) return
    frame.src = resolveVideoSrc(src)
  }
  document.querySelectorAll('[data-arcade-pick]').forEach((btn) => {
    btn.setAttribute('aria-pressed', String(btn.classList.contains('tz-arcade-active')))
    btn.addEventListener('click', () => {
      const wrap = btn.closest('.tz-snake-wrap')
      if (!wrap) return
      const frame = wrap.querySelector('iframe[data-snake-src]')
      wrap.querySelectorAll('[data-arcade-pick]').forEach((b) => {
        b.classList.toggle('tz-arcade-active', b === btn)
        b.setAttribute('aria-pressed', String(b === btn))
      })
      frame.dataset.snakeSrc = btn.dataset.arcadePick
      frame.title = btn.textContent.trim() + ' · WebAssembly'
      // assigning src directly navigates the frame; removing the attribute
      // first and re-setting it in the same task is a no-op in chromium —
      // the cabinet went blank. the cabinet plays one machine at a time
      // because the new document replaces the old one, no unload dance needed
      frame.src = resolveVideoSrc(btn.dataset.arcadePick)
    })
  })
  // the cabinet goes fullscreen like a real machine: the wrap carries both
  // the switcher and the screen, so the whole cabinet expands — esc exits,
  // the browser chrome handles the rest
  document.querySelectorAll('[data-arcade-fullscreen]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const wrap = btn.closest('.tz-snake-wrap')
      if (!wrap) return
      if (document.fullscreenElement) {
        document.exitFullscreen()
      } else if (wrap.requestFullscreen) {
        wrap.requestFullscreen()
      }
    })
  })
  if (!('IntersectionObserver' in window)) {
    frames.forEach(load)
    return
  }
  const observer = new IntersectionObserver((entries) => {
    entries.forEach((entry) => {
      if (!entry.isIntersecting) return
      load(entry.target)
      observer.unobserve(entry.target)
    })
  }, { threshold: 0.2 })
  frames.forEach((f) => observer.observe(f))
}

// ---------- reveal-on-scroll: sections rise once, never again ----------
function setupReveals() {
  const items = document.querySelectorAll('[data-rise]')
  if (!items.length) return
  if (!('IntersectionObserver' in window)) {
    items.forEach((el) => el.classList.add('risen'))
    return
  }
  const observer = new IntersectionObserver((entries) => {
    entries.forEach((entry) => {
      if (entry.isIntersecting) {
        entry.target.classList.add('risen')
        observer.unobserve(entry.target)
      }
    })
  }, { threshold: 0.12 })
  items.forEach((el) => { el.classList.add('will-rise'); observer.observe(el) })
}

export default {
  extends: DefaultTheme,
  setup() {
    // Includes client-side navigation back from the tutorial or another locale.
    onContentUpdated(() => {
      setupLazyVideos()
      setupShells()
      setupReveals()
      setupSnakeEmbed()
    })
  },
}
