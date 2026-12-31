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

// Quote only the opening paragraph. Readers can follow the source links for the full instructions.
function promptReader(lang) {
  const labels = lang === 'zh' ? ['Fast 前台', 'Slow 复核', '委派', '压缩'] : ['Fast', 'Slow', 'Delegate', 'Compact']
  const tabs = ['foreground', 'review', 'delegate', 'compact'].map((role, i) => {
    const prompt = read('../agent/src/flowdive/builtin/prompts/' + lang + '/' + role + '.md')
    return '```text [' + labels[i] + ']\n' + prompt.split('\n\n')[0] + '\n```'
  })
  const hint = lang === 'zh' ? '切换角色，查看内置提示词的开头。下表链接到各自的完整原文。' :
    'Switch roles to read the opening of each built-in prompt. The table links to the full text.'
  return [hint, '::: code-group', ...tabs, ':::'].join('\n\n')
}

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
  if (!zh && !read('../agent/pyproject.toml').includes('description = "' + slogan + '"'))
    throw Error('Keep the English README tagline and Python package description in sync')
  headings.push(icons.join(' '))
  const sections = readme.split(/(?=^## )/m)
  const section = icon => {
    const block = sections.find(text => text.startsWith('## ' + icon + ' '))
    if (!block) throw Error('Missing README section ' + icon)
    return block.trim()
  }
  const headline = zh ? '用语音或文字操作 Mac，把耗时的任务交给后台。你随时可以用键鼠接手。' :
    'Control your Mac by voice or text while agents work in the background. Take over at any time.'
  const movie = '<DemoPlayer />'
  // Keep guide links on the site. Resolve other repository paths against the source tree.
  const fromReadme = text => text.replace(/\]\(([^)\s]+)\)/g, (whole, path) => {
    if (/^(https?:|#)/.test(path)) return whole
    if (path.startsWith(guide)) return '](./' + path.slice(guide.length) + ')'
    return '](' + repo + path + ')'
  }).replaceAll('src="docs/figure/', 'src="/')
  const demo = fromReadme(section('🎬').replace('<!-- demo:player -->', movie))
    .split(/(?=^### )/m).find(block => block.includes(movie))
  if (!demo) throw Error('Missing ReMe demo on ' + lang + ' homepage')
  const [movieTitle, ...body] = demo.slice(4).trim().split('\n\n')
  const what = fromReadme(section('💡')).replace('## 💡 ', '## ')
  const why = fromReadme(section('✨')).replace('## ✨ ', '## ')
  const overview = what.replace(/^## /, '# ') + '\n\n' + why + '\n'
  for (const [slug, en, cn] of pages) {
    index.push('- [' + (zh ? cn : en) + '](' + website + (zh ? 'zh/' : '') + slug + '.html)')
    const source = slug === 'overview' ? overview : read('../' + guide + slug + '.md')
      .replace('<!-- prompt:reader -->', () => promptReader(lang))
      .replaceAll('](../../../', '](' + repo)
      .replaceAll('](../../figure/', '](/')
      .replaceAll('](../../demo/', '](' + prefix)
    const enlarge = zh ? '放大查看流程图 ↗' : 'Open full-size diagram ↗'
    const illustrated = source.replace(/^(?:!\[.*?\]\(|<img src=")\/(\w+\.svg).*$/gm,
      (image, file) => image + '\n\n[' + enlarge + '](' + prefix + file + ')')
    writeFileSync(join(dir, slug + '.md'), illustrated)
  }
  index.push('')
  const links = groups.map(group => {
    const items = group.pages.map(([slug, en, cn]) =>
      '<a href="./' + slug + '.html">' + (zh ? cn : en) + '</a>').join('')
    return '<section><h3>' + group[lang] + '</h3>' + items + '</section>'
  }).join('\n')
  const quickStart = section('🚀')
  const commands = quickStart.match(/```bash[\s\S]*?```/g) || []
  const start = read('../' + guide + 'start.md')
  if (commands.length !== 3 || !commands.every(block => start.includes(block)))
    throw Error('Keep install, configuration and launch commands in sync for ' + lang)
  const diagrams = Object.fromEntries([...readme.matchAll(/^<img src="docs\/figure\/(\w+)\.svg" [^>]*alt="([^"]+)"/gm)]
    .map(([, name, alt]) => [name, alt]))
  const variables = {
    title: zh ? 'Mac 桌面智能体' : 'Computer use for macOS',
    headline, links, project, what, why, movieTitle, demo: body.join('\n\n'),
    setup: fromReadme(quickStart.slice(quickStart.indexOf('\n')).trim()),
    slogan: slogan.replace(/([,，] ?)/g, '$1<br>').replace(/[^>]+$/, '<span>$&</span>'),
    quick: zh ? '快速开始' : 'Quick start',
    watch: zh ? '看 95 秒演示' : 'Watch 95s demo',
    overview: zh ? '项目概览' : 'Overview',
    design: fromReadme(section('🧠').split(/^### /m)[0].trim()).replace('## 🧠 ', '## '),
    diagrams: JSON.stringify(diagrams),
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
