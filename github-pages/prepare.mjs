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
for (const file of ['parallel.svg', 'desktop.svg', 'flowdive.svg']) {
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
  const headline = zh ? '用语音或文字操作 Mac，后台同时处理耗时的任务。' :
    'Control your Mac by voice or text while background agents work on longer tasks.'
  const movie = '<DemoPlayer />'
  // Keep guide links on the site. Resolve other repository paths against the source tree.
  const fromReadme = text => text.replace(/\]\(([^)\s]+)\)/g, (whole, path) => {
    if (/^(https?:|#)/.test(path)) return whole
    if (path.startsWith(guide)) return '](./' + path.slice(guide.length) + ')'
    if (path.startsWith('docs/demo/') && path.endsWith('.mp4')) return '](' + prefix + path.slice('docs/demo/'.length) + ')'
    return '](' + repo + path + ')'
  }).replaceAll('src="docs/figure/', 'src="/')
  const preview = /<!-- demo:preview -->[\s\S]*?<!-- \/demo:preview -->/
  const overview = fromReadme(sections.slice(1).join('').replace(preview, movie))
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
  const intro = section('💡')
  const quickStart = section('🚀')
  const diagram = intro.match(/<img [^>]*parallel\.svg[^>]*>/)?.[0]
  if (!diagram) throw Error('Missing overview diagram')
  const features = intro.split('\n').filter(line => line.startsWith('- ')).join('\n')
  const scenario = intro.match(/^### .+\n\n> .+/m)?.[0].replace(/^### /, '## ')
  if (!scenario || !features) throw Error('Missing README example in ' + lang)
  const install = quickStart.match(/```bash[\s\S]*?```/)?.[0]
  if (!install || !read('../' + guide + 'start.md').includes(install.slice(0, -3)))
    throw Error('README installation commands drifted from the guide')
  const variables = {
    title: zh ? 'Mac 桌面智能体' : 'Computer use for macOS',
    headline, links, project, movieTitle, demo: body.join('\n\n'), install, scenario,
    slogan: zh ? slogan.replace(/并行.*$/, '<span>$&</span>') : slogan,
    quick: zh ? '快速开始' : 'Quick start',
    watch: zh ? '看 95 秒演示' : 'Watch 95s demo',
    overview: zh ? '项目概览' : 'Overview',
    features: fromReadme(features),
    enlarge: zh ? '放大查看流程图 ↗' : 'Open full-size diagram ↗',
    diagramURL: prefix + 'parallel.svg',
    diagram: fromReadme(diagram),
    why: fromReadme(section('✨')),
    news: fromReadme(section('📰')),
    nextStep: zh ? '参照 [配置示例](' + repo + '.env.example) 创建 `.env` 并填写 `DASHSCOPE_API_KEY`，依次执行 `source .env` 和 `make app`。[第一次选屏和输入](./start.md) · [数据与权限](./privacy.md)' :
      'Copy [the example](' + repo + '.env.example) to `.env` and set `DASHSCOPE_API_KEY`. Run `source .env`, then `make app`. [Try your first action](./start.md) · [Data and permissions](./privacy.md)',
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
