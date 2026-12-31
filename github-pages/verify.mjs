import { existsSync, readFileSync, readdirSync } from 'node:fs'
import { join, relative } from 'node:path'
import { parse } from 'parse5'

import { website, project, groups, pages as routes } from './routes.mjs'

const base = new URL(website)
const repo = project + '/blob/main/'
const dist = 'site/.vitepress/dist'
const pages = new Map()
const errors = []
for (const path of readdirSync(dist, { recursive: true })) {
  if (!path.endsWith('.html')) continue
  const page = { ids: new Set(), links: [], lang: '', tabs: [], active: [], sidebar: [] }
  function visit(node, inSidebar = false) {
    const attrs = Object.fromEntries((node.attrs || []).map(attr => [attr.name, attr.value]))
    const classes = attrs.class?.split(' ') || []
    if (classes.includes('VPSidebar')) inSidebar = true
    if (inSidebar && attrs.href) page.sidebar.push(attrs.href)
    if (classes.includes('VPNavBarMenuLink')) {
      page.tabs.push(attrs.href)
      if (classes.includes('active')) page.active.push(attrs.href)
    }
    if (node.tagName === 'html') page.lang = attrs.lang
    if (attrs.id) page.ids.add(attrs.id)
    if (node.tagName === 'img' && !classes.includes('logo') && !attrs.alt?.trim())
      errors.push('Missing alt text for ' + attrs.src + ' on ' + path)
    if (attrs.href) page.links.push(attrs.href)
    if (attrs.src) page.links.push(attrs.src)
    if (attrs.poster) page.links.push(attrs.poster)
    for (const child of node.childNodes || []) visit(child, inSidebar)
  }
  visit(parse(readFileSync(join(dist, path), 'utf8')))
  pages.set(path, page)
}
for (const prefix of ['', 'zh/']) {
  const href = ([slug]) => base.pathname + prefix + slug + '.html'
  const tabs = groups.map(group => href(group.pages[0]))
  for (const name of ['index', ...routes.map(([slug]) => slug)]) {
    const file = prefix + name + '.html'
    const page = pages.get(file)
    if (!page) {
      errors.push('Missing ' + file)
      continue
    }
    if (page.lang !== (prefix ? 'zh-CN' : 'en-US')) errors.push('Wrong language on ' + file)
    const group = groups.find(group => group.pages.some(([slug]) => slug === name))
    if (page.tabs.join() !== tabs.join()) errors.push('Wrong navigation on ' + file)
    if (page.active.join() !== (group ? href(group.pages[0]) : '')) errors.push('Wrong active tab on ' + file)
    if (page.sidebar.join() !== (group ? group.pages.map(href).join() : '')) errors.push('Wrong sidebar on ' + file)
    if (name === 'index') {
      for (const id of ['demo', 'install', 'docs']) {
        if (!page.ids.has(id)) errors.push('Missing #' + id + ' on ' + file)
      }
      for (const asset of ['flowdive.svg', 'reme-flowdive.mp4', 'reme-flowdive.jpg', 'parallel.svg', 'desktop.svg', 'delegate.svg', 'compaction.svg']) {
        const expected = new URL(asset, base).pathname
        if (!page.links.includes(expected)) errors.push('Missing ' + expected + ' on ' + file)
      }
    }
  }
}
for (const [page, doc] of pages) {
  for (const ref of doc.links) {
    const url = new URL(ref, new URL(page, base))
    if (url.href.startsWith(repo)) {
      const file = decodeURIComponent(url.href.slice(repo.length).split('#')[0])
      if (!existsSync(join('..', file))) errors.push(page + ' → ' + file)
    }
    if (url.origin !== base.origin) continue
    const path = decodeURIComponent(url.pathname.slice(base.pathname.length))
    const file = path.endsWith('/') || !path ? path + 'index.html' : path
    const target = join(dist, file)
    if (!url.pathname.startsWith(base.pathname) || relative(dist, target).startsWith('..') || !existsSync(target)) {
      errors.push(page + ' → ' + ref)
    } else if (url.hash && !pages.get(file)?.ids.has(decodeURIComponent(url.hash.slice(1)))) {
      errors.push(page + ' → ' + ref)
    }
  }
}
const index = readFileSync(join(dist, 'llms.txt'), 'utf8')
for (const [slug] of routes) {
  for (const prefix of ['', 'zh/']) {
    if (!index.includes(website + prefix + slug + '.html)')) errors.push('Missing text index entry ' + prefix + slug)
  }
}
if (errors.length) throw Error([...new Set(errors)].join('\n'))
console.log('Verified both languages, local links and assets across ' + pages.size + ' pages.')
