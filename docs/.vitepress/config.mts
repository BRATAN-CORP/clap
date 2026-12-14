import { defineConfig } from 'vitepress'

const enSidebar = [
  {
    text: 'Getting started',
    items: [
      { text: 'Tutorial', link: '/TUTORIAL' },
      { text: 'Game tutorial', link: '/GAME_TUTORIAL' },
      { text: 'Browser game tutorial', link: '/WASM_GAME_TUTORIAL' },
      { text: 'Video gallery', link: '/DEMOS' },
      { text: 'Overview', link: '/README' },
      { text: 'Comparison', link: '/COMPARISON' },
    ],
  },
  {
    text: 'Guides',
    items: [
      { text: 'Commands', link: '/COMMANDS' },
      { text: 'Configuration', link: '/CONFIGURATION' },
      { text: 'Cross-compilation', link: '/CROSS_COMPILATION' },
      { text: 'Coverage', link: '/COVERAGE' },
      { text: 'Library recipes', link: '/LIBRARY_RECIPES' },
      { text: 'Pin registry', link: '/REGISTRY' },
      { text: 'IDE integration', link: '/IDE_INTEGRATION' },
      { text: 'Editors', link: '/EDITORS' },
      { text: 'Real-world builds', link: '/REAL_WORLD_BUILDS' },
    ],
  },
  {
    text: 'Reference',
    items: [
      { text: 'Troubleshooting', link: '/TROUBLESHOOTING' },
      { text: 'Performance', link: '/PERFORMANCE' },
      { text: 'Platform validation', link: '/PLATFORM_VALIDATION' },
      { text: 'Compile commands', link: '/COMPILE_COMMANDS' },
      { text: 'Publishing', link: '/PUBLISHING' },
      { text: 'Roadmap', link: '/ROADMAP' },
    ],
  },
]

export default defineConfig({
  title: 'CLAP',
  description: 'Zero-setup C/C++ compiler frontend — compile with nothing but pip',
  base: '/clap/',
  cleanUrls: false,
  appearance: 'force-dark',
  ignoreDeadLinks: false,
  srcExclude: ['publications/**', 'README.md.publications'],
  head: [
    ['link', { rel: 'icon', type: 'image/png', href: '/clap/assets/clap-icon-512.png' }],
  ],
  locales: {
    root: {
      label: 'English',
      lang: 'en',
      themeConfig: {
        nav: [
          { text: 'Get started', link: '/TUTORIAL' },
          { text: 'Commands', link: '/COMMANDS' },
          { text: 'Configuration', link: '/CONFIGURATION' },
        ],
        sidebar: enSidebar,
      },
    },
    ru: {
      label: 'Русский',
      lang: 'ru',
      link: '/ru/',
      themeConfig: {
        nav: [
          { text: 'Начать', link: '/ru/TUTORIAL' },
          { text: 'Команды', link: '/ru/COMMANDS' },
          { text: 'Конфигурация', link: '/ru/CONFIGURATION' },
        ],
        sidebar: [
          {
            text: 'Начало работы',
            items: [
              { text: 'Туториал', link: '/ru/TUTORIAL' },
              { text: 'Игровой туториал', link: '/ru/GAME_TUTORIAL' },
              { text: 'Браузерная игра', link: '/ru/WASM_GAME_TUTORIAL' },
              { text: 'Видеогалерея', link: '/ru/DEMOS' },
              { text: 'Обзор (EN)', link: '/README' },
              { text: 'Сравнение', link: '/ru/COMPARISON' },
            ],
          },
          {
            text: 'Руководства',
            items: [
              { text: 'Команды', link: '/ru/COMMANDS' },
              { text: 'Реестр пинов', link: '/ru/REGISTRY' },
              { text: 'Конфигурация', link: '/ru/CONFIGURATION' },
              { text: 'Кросс-компиляция', link: '/ru/CROSS_COMPILATION' },
              { text: 'Покрытие в CI', link: '/ru/COVERAGE' },
              { text: 'Редакторы', link: '/ru/EDITORS' },
              { text: 'Сборки реального мира', link: '/ru/REAL_WORLD_BUILDS' },
              { text: 'Интеграция с IDE', link: '/ru/IDE_INTEGRATION' },
              { text: 'Производительность', link: '/ru/PERFORMANCE' },
              { text: 'База команд компиляции', link: '/ru/COMPILE_COMMANDS' },
              { text: 'Диагностика проблем', link: '/ru/TROUBLESHOOTING' },
              { text: 'Рецепты библиотек', link: '/ru/LIBRARY_RECIPES' },
            ],
          },
        ] as never,
        outline: { label: 'На этой странице' },
        docFooter: { prev: 'Назад', next: 'Вперёд' },
        darkModeSwitchLabel: 'Тема',
        sidebarMenuLabel: 'Меню',
        returnToTopLabel: 'Наверх',
        langMenuLabel: 'Язык',
      },
    },
  },
  themeConfig: {
    logo: '/assets/clap-icon-512.png',
    search: { provider: 'local' },
    socialLinks: [{ icon: 'github', link: 'https://github.com/BRATAN-CORP/clap' }],
  },
})
