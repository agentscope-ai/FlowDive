import { defineConfig } from 'vitepress'
import type { DefaultTheme } from 'vitepress'

import { base, groups, project } from './routes.mjs'

function language(zh: boolean) {
  const root = zh ? '/zh/' : '/'
  const nav: DefaultTheme.NavItem[] = []
  const sidebar: DefaultTheme.SidebarMulti = {}
  for (const group of groups) {
    const text = zh ? group.zh : group.en
    const items = group.pages.map(([slug, en, cn]) => ({ text: zh ? cn : en, link: root + slug }))
    const activeMatch = '^(?:' + items.map(item => item.link).join('|') + ')$'
    nav.push({ text, link: items[0].link, activeMatch })
    for (const { link } of items) sidebar[link + '.md'] = [{ text, items }]
  }
  return {
    label: zh ? '简体中文' : 'English',
    lang: zh ? 'zh-CN' : 'en-US',
    description: zh ? '语音在 Mac 上识别，回复以文字显示。前台操作和后台任务共用 Responses API。' :
      'Control your Mac with local voice input or text. Desktop actions and background tasks share one Responses API configuration.',
    themeConfig: {
      sidebar, nav,
      outline: { level: [2, 3], label: zh ? '本页目录' : 'On this page' },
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
