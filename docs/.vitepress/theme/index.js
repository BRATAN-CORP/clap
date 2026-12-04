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
    const kick = () => setTimeout(setupLazyVideos, 50)
    if (router.onAfterRouteChanged) {
      router.onAfterRouteChanged(kick)
    }
    if (typeof window !== 'undefined') {
      window.addEventListener('load', kick)
    }
  },
}
