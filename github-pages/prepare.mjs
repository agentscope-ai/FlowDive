// Only the files listed below can reach the Pages artifact.
import { cpSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, join } from 'node:path'
import { groups, pages, project, website } from './routes.mjs'

process.chdir(dirname(fileURLToPath(import.meta.url)))
const read = path => readFileSync(path, 'utf8')
const repo = project + '/blob/main/'
const site = 'site'
rmSync(site, { recursive: true, force: true })
for (const path of ['.vitepress', 'zh', 'public']) mkdirSync(join(site, path), { recursive: true })
for (const path of ['config.mts', 'routes.mjs', 'theme']) cpSync(path, join(site, '.vitepress', path), { recursive: true })
for (const file of ['flowdive.svg', 'parallel.svg', 'desktop.svg', 'compaction.svg', 'delegate.svg']) {
  cpSync('../docs/figure/' + file, 'site/public/' + file)
}
for (const file of ['reme-flowdive.mp4', 'reme-flowdive.jpg']) {
  cpSync('../docs/demo/' + file, 'site/public/' + file)
}
const logo = read('site/public/flowdive.svg')
const cut = logo.indexOf('<path fill="none" stroke="url(#ink)"')
if (cut < 0) throw Error('Missing wordmark path')
const mark = logo.slice(0, cut)
writeFileSync('site/public/bird.svg', mark.replace('width="606" height="122" viewBox="0 0 606 122"',
  'width="144" height="144" viewBox="0 -12 144 144"') + '</svg>')

const index = ['# FlowDive', '', '> An open-source computer use agent for macOS.', '']
const headings = []
for (const lang of ['en', 'zh']) {
  const zh = lang === 'zh'
  const dir = zh ? 'site/zh' : 'site'
  index.push(zh ? '## 简体中文' : '## English', '')
  const prefix = zh ? '../' : './'
  const guide = 'docs/guide/' + lang + '/'
  const readme = read(zh ? '../README_ZH.md' : '../README.md')
  const slogan = readme.match(/<strong>([^<]+)<\/strong>/)?.[1]
  const icons = [...readme.matchAll(/^## (\S+) /gm)].map(match => match[1])
  if (!slogan || !icons.length) throw Error('Missing README header in ' + lang)
  headings.push(icons.join(' '))
  const sections = readme.split(/(?=^## )/m)
  const section = icon => {
    const block = sections.find(text => text.startsWith('## ' + icon + ' '))
    if (!block) throw Error('Missing README section ' + icon)
    return block.trim()
  }
  const headline = zh ? '说一句，或打几个字。前台操作 Mac，后台并行工作，你可以随时接手。' :
    'Use voice or text to control your Mac, delegate work in parallel and take over at any time.'
  const movie = '<DemoPlayer />'
  // Keep guide links on the site. Resolve other repository paths against the source tree.
  const fromReadme = text => text.replace(/\]\(([^)\s]+)\)/g, (whole, path) => {
    if (/^(https?:|#)/.test(path)) return whole
    if (path.startsWith(guide)) return '](./' + path.slice(guide.length) + ')'
    if (path.startsWith('docs/demo/') && path.endsWith('.mp4')) return '](' + prefix + path.slice('docs/demo/'.length) + ')'
    return '](' + repo + path + ')'
  }).replaceAll('src="docs/figure/', 'src="/')
  const overview = fromReadme(sections.slice(1).join('').replace('<!-- demo:player -->', movie))
  const demo = overview.split(/^#{2,3} /m).find(block => block.includes(movie))
  if (!demo) throw Error('Missing ReMe demo on ' + lang + ' overview')
  const [movieTitle, ...body] = demo.trim().split('\n\n')
  writeFileSync(join(dir, 'overview.md'), '# ' + (zh ? 'FlowDive 项目概览' : 'FlowDive overview') + '\n\n' + overview)
  for (const [slug, en, cn] of pages) {
    index.push('- [' + (zh ? cn : en) + '](' + website + (zh ? 'zh/' : '') + slug + '.html)')
    if (slug === 'overview') continue
    const source = read('../' + guide + slug + '.md')
      .replaceAll('](../../../', '](' + repo)
      .replaceAll('](../../figure/', '](/')
      .replaceAll('](../../demo/', '](' + prefix)
    writeFileSync(join(dir, slug + '.md'), source)
  }
  index.push('')
  const links = groups.map(group => {
    const items = group.pages.map(([slug, en, cn]) =>
      '<a href="./' + slug + '.html">' + (zh ? cn : en) + '</a>').join('')
    return '<section><h3>' + group[lang] + '</h3>' + items + '</section>'
  }).join('\n')
  // The player already has a place above the introduction on the homepage.
  const intro = section('💡').split(/(?=^### )/m).filter(part => !part.includes('<!-- demo:player -->')).join('')
  const enlarge = zh ? '放大查看流程图 ↗' : 'Open full-size diagram ↗'
  const illustrated = markdown => fromReadme(markdown).replace(
    /^<img src="\/([\w-]+\.svg)" [^>]*>/gm,
    (image, file) => '<a class="zoom" href="' + prefix + file + '" target="_blank" rel="noopener">' +
      image + '<span>' + enlarge + '</span></a>'
  )
  const quickStart = section('🚀')
  const commands = quickStart.match(/```bash[\s\S]*?```/g) || []
  const start = read('../' + guide + 'start.md')
  if (commands.length !== 3 || !commands.every(block => start.includes(block)))
    throw Error('Keep install, configuration and launch commands in sync for ' + lang)
  const variables = {
    title: zh ? 'Mac 桌面智能体' : 'Computer use for macOS',
    headline, links, project, movieTitle, demo: body.join('\n\n'),
    setup: fromReadme(quickStart.slice(quickStart.indexOf('\n')).trim()),
    slogan: zh ? slogan.replace(/并行.*$/, '<span>$&</span>') : slogan,
    quick: zh ? '快速开始' : 'Quick start',
    watch: zh ? '看 95 秒演示' : 'Watch 95s demo',
    overview: zh ? '项目概览' : 'Overview',
    intro: illustrated(intro.trim()),
    optional: fromReadme(section('🔌')),
    design: illustrated(section('🧠')),
    why: fromReadme(section('✨')),
    news: fromReadme(section('📰')),
    docs: zh ? '文档' : 'Documentation',
    contribute: zh ? '参与贡献' : 'Contribute',
    guideURL: repo + (zh ? 'CONTRIBUTING_ZH.md' : 'CONTRIBUTING.md'),
    license: repo + 'LICENSE'
  }
  const home = read('home.md.tpl').replace(/\{\{(\w+)\}\}/g, (_, key) => {
    if (!Object.hasOwn(variables, key) || !variables[key]) throw Error('Unknown homepage value ' + key)
    return variables[key]
  })
  writeFileSync(join(dir, 'index.md'), home)
}
if (headings[0] !== headings[1]) throw Error('README section order differs between languages')
writeFileSync('site/public/llms.txt', index.join('\n'))
