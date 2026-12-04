import DefaultTheme from 'vitepress/theme'
import './custom.css'

function setupLazyVideos() {
  const videos = document.querySelectorAll('video[data-src]')
  if (!videos.length) return
  if (!('IntersectionObserver' in window)) {
    videos.forEach((v) => { v.src = v.dataset.src; v.autoplay = true })
    return
  }
  const observer = new IntersectionObserver((entries) => {
    entries.forEach((entry) => {
      if (!entry.isIntersecting) return
      const v = entry.target
      if (v.src) return
      v.src = v.dataset.src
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
