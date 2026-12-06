import DefaultTheme from 'vitepress/theme'
import './custom.css'

function resolveVideoSrc(src) {
  // data-src is a custom attribute, so unlike poster= the vitepress asset
  // pipeline does not rewrite it with the site base. Root-absolute paths
  // must pick up the base here or every video 404s on the deployed site.
  const base = import.meta.env.BASE_URL || '/'
  if (src.startsWith('/') && base !== '/') return base.replace(/\/$/, '') + src
  return src
}


// ---------- the hero terminal: the product's own UI, live ----------
// The script is data in the page (a hidden pre), the engine types commands
// character by character with human jitter and prints output lines after.
// It loops because the first minute of the product IS the pitch.
function setupTerminals() {
  document.querySelectorAll('[data-term]').forEach((term) => {
    if (term.dataset.termStarted) return
    term.dataset.termStarted = '1'
    const scriptEl = term.querySelector('[data-term-script]')
    const linesEl = term.querySelector('[data-term-lines]')
    if (!scriptEl || !linesEl) return
    let steps
    try {
      steps = JSON.parse(scriptEl.textContent)
    } catch {
      return
    }
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    if (reduced) {
      linesEl.innerHTML = steps.map((s) => s.cmd
        ? '<span class="prompt">$</span> ' + escapeHtml(s.cmd)
        : '<span class="' + (s.cls || '') + '">' + escapeHtml(s.out) + '</span>'
      ).join('\n')
      return
    }
    let timer = null
    const caret = document.createElement('span')
    caret.className = 'lx-term-caret'

    function escapeHtml(t) {
      return t.replace(/&/g, '&amp;').replace(/</g, '&lt;')
    }

    let buffer = ''
    function render(typingText) {
      linesEl.innerHTML = buffer + (typingText !== null
        ? '<span class="prompt">$</span> ' + escapeHtml(typingText)
        : '')
      linesEl.appendChild(caret)
    }

    function play(stepIndex, charIndex) {
      if (stepIndex >= steps.length) {
        // hold the finished frame, then clear and loop
        timer = setTimeout(() => { buffer = ''; play(0, 0) }, 5200)
        return
      }
      const step = steps[stepIndex]
      if (step.out) {
        buffer += '<span class="' + (step.cls || '') + '">' + escapeHtml(step.out) + '</span>\n'
        render(null)
        timer = setTimeout(() => play(stepIndex + 1, 0), 340)
        return
      }
      // typing a command
      const text = step.cmd
      if (charIndex === 0 && stepIndex === 0 && buffer === '') {
        render('')
      }
      if (charIndex <= text.length) {
        render(text.slice(0, charIndex))
        const jitter = 26 + Math.random() * 46
        timer = setTimeout(() => play(stepIndex, charIndex + 1), jitter)
      } else {
        buffer += '<span class="prompt">$</span> ' + escapeHtml(text) + '\n'
        render(null)
        timer = setTimeout(() => play(stepIndex + 1, 0), 420)
      }
    }

    // start only when visible — typing offscreen wastes the entrance
    if (!('IntersectionObserver' in window)) {
      play(0, 0)
      return
    }
    const observer = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          observer.disconnect()
          play(0, 0)
        }
      })
    }, { threshold: 0.25 })
    observer.observe(term)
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

export default {
  extends: DefaultTheme,
  enhanceApp({ router }) {
    if (typeof window === 'undefined') return
    const kick = () => setTimeout(() => { setupLazyVideos(); setupTerminals() }, 50)
    if (router.onAfterRouteChanged) {
      router.onAfterRouteChanged(kick)
    }
    if (typeof window !== 'undefined') {
      window.addEventListener('load', kick)
    }
  },
}
