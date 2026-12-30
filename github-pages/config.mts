import { defineConfig } from 'vitepress'

import { base, groups, project } from './routes.mjs'

function language(zh: boolean) {
  const root = zh ? '/zh/' : '/'
  const sidebar = groups.map(group => ({
    text: zh ? group.zh : group.en,
    items: group.pages.map(([slug, en, cn]) => ({ text: zh ? cn : en, link: root + slug }))
  }))
  return {
    label: zh ? '简体中文' : 'English',
    lang: zh ? 'zh-CN' : 'en-US',
    description: zh ? '使用语音和文字操作 Mac，后台异步处理任务和整理长对话。' :
      'Control a Mac by voice or text, delegate work and summarize long sessions in the background.',
    themeConfig: {
      sidebar,
      nav: [
        { text: zh ? '快速开始' : 'Quick start', link: root + 'start' },
        { text: zh ? '使用指南' : 'Guides', items: sidebar.slice(0, 2) },
        { text: zh ? '工作原理' : 'How it works', items: sidebar[2].items },
        { text: zh ? '开发与评测' : 'Developers', items: sidebar[3].items }
      ],
      outline: { label: zh ? '本页目录' : 'On this page' },
      docFooter: { prev: zh ? '上一页' : 'Previous', next: zh ? '下一页' : 'Next' },
      sidebarMenuLabel: zh ? '目录' : 'Menu',
      returnToTopLabel: zh ? '返回顶部' : 'Return to top',
      langMenuLabel: zh ? '切换语言' : 'Change language'
    }
  }
}

export default defineConfig({
  title: 'FlowDive',
  base,
  head: [['link', { rel: 'icon', type: 'image/svg+xml', href: base + 'bird.svg' }]],
  locales: { root: language(false), zh: language(true) },
  themeConfig: {
    logo: '/bird.svg',
    socialLinks: [{ icon: 'github', link: project }],
    search: {
      provider: 'local',
      options: {
        locales: {
          zh: { translations: {
            button: { buttonText: '搜索', buttonAriaLabel: '搜索文档' },
            modal: { noResultsText: '未找到结果', resetButtonTitle: '清除搜索', footer: {
              selectText: '选择', navigateText: '切换', closeText: '关闭'
            } }
          } }
        }
      }
    }
  }
})
