<script setup>
import { computed, ref } from 'vue'
import { useData } from 'vitepress'

const { lang } = useData()
const ru = computed(() => lang.value === 'ru')
const recipes = {
  pip: ['pip install clap-compiler', 'clap init hello', 'clap run hello'],
  Windows: ['py -m pip install clap-compiler', 'py -m clap_compiler init hello', 'py -m clap_compiler run hello'],
  'macOS / Linux': [
    'python3 -m venv .venv',
    '. .venv/bin/activate',
    'python -m pip install clap-compiler',
    'clap init hello',
    'clap run hello',
  ],
}
const active = ref('pip')
const text = computed(() => recipes[active.value].join('\n'))
const code = ref(null)
const status = ref('')
let request = 0

function choose(name) {
  request++
  active.value = name
  status.value = ''
}

async function copy() {
  const id = ++request
  status.value = ''
  try {
    await navigator.clipboard.writeText(text.value)
    if (id === request) status.value = ru.value ? 'Скопировано' : 'Copied'
  } catch {
    // When clipboard access is unavailable, leave just the commands selected.
    if (id !== request || !code.value) return
    window.getSelection()?.selectAllChildren(code.value)
    status.value = ru.value ? 'Скопируйте выделенный код' : 'Copy the selected code'
  }
}
</script>

<template>
  <div class="tz-start">
    <div class="tz-start-modes" role="group" :aria-label="ru ? 'Способ установки' : 'Install method'">
      <button v-for="(_, name) in recipes" :key="name" type="button"
              :aria-pressed="active === name" @click="choose(name)">{{ name }}</button>
    </div>
    <pre><code ref="code">{{ text }}</code></pre>
    <div class="tz-start-note">
      <span>{{ ru ? 'Python 3.10+ · Запустите в пустой папке.' : 'Python 3.10+ · Run in an empty folder.' }}</span>
      <a v-if="active === 'Windows'" href="https://github.com/BRATAN-CORP/clap/releases">
        {{ ru ? 'Без Python? Скачайте ZIP.' : 'No Python? Get the portable ZIP.' }}
      </a>
    </div>
    <div class="tz-hero-actions">
      <button type="button" class="tz-btn tz-btn-primary" data-copy @click="copy">
        <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" aria-hidden="true">
          <rect x="5.5" y="5.5" width="9" height="9" rx="1.6"/>
          <path d="M10.5 3.5V3a1.5 1.5 0 0 0-1.5-1.5H3A1.5 1.5 0 0 0 1.5 3v6A1.5 1.5 0 0 0 3 10.5h.5"/>
        </svg>
        {{ ru ? 'Скопировать' : 'Copy commands' }}
      </button>
      <a class="tz-btn tz-btn-ghost" href="TUTORIAL.html">{{ ru ? 'Первые шаги' : 'Tutorial' }}</a>
      <a class="tz-hero-lang" href="DEMOS.html">{{ ru ? 'Демо' : 'Demos' }} ↗</a>
    </div>
    <div role="status" class="tz-start-status">{{ status }}</div>
  </div>
</template>
