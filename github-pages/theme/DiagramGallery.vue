<script setup>
import { computed, ref } from 'vue'
import { useData, withBase } from 'vitepress'

const { frontmatter, lang } = useData()
const zh = computed(() => lang.value === 'zh-CN')
const draft = computed(() => zh.value ? '#在本地采购表里保存草稿' : '#save-a-draft-in-the-local-form')
const topics = [
  ['parallel', 'examples', 'Example', '采购示例'],
  ['desktop', 'workflow', 'Shared control', '人机双控'],
  ['delegate', 'tasks', 'Delegation', '异步委派'],
  ['compaction', 'context', 'Compaction', '上下文压缩']
]
const selected = ref('parallel')
</script>

<template>
  <div class="gallery">
    <div class="topics" role="group" :aria-label="zh ? '工作原理图' : 'How FlowDive works'">
      <button v-for="[key, , en, cn] in topics" :key="key" :aria-pressed="selected === key"
        @click="selected = key">{{ zh ? cn : en }}</button>
    </div>
    <figure v-for="[key, page, en, cn] in topics" v-show="selected === key" :key="key">
      <a class="zoom" :href="withBase('/' + key + '.svg')" target="_blank" rel="noopener"
        :aria-label="zh ? '放大查看' + cn : 'Enlarge diagram for ' + en">
        <img :src="withBase('/' + key + '.svg')" :alt="frontmatter.diagrams[key]" loading="lazy">
      </a>
      <figcaption>
        {{ frontmatter.diagrams[key] }}
        <a :href="withBase((zh ? '/zh/' : '/') + page + '.html' + (key === 'parallel' ? draft : ''))">{{ zh ? '查看' + cn : en }} →</a>
      </figcaption>
    </figure>
  </div>
</template>

<style scoped>
.topics { display: flex; flex-wrap: wrap; gap: 4px; margin: 22px 0 16px }
button { padding: 7px 15px; font-size: 15px; font-weight: 550; border-radius: 24px }
button:hover, button[aria-pressed="true"] { color: var(--vp-c-brand-1); background: var(--vp-c-brand-soft) }
figure { margin: 0 }
.zoom { display: block; cursor: zoom-in }
img { width: 100%; border-radius: 12px }
figcaption { margin-top: 12px; color: var(--vp-c-text-2); font-size: 15px; line-height: 1.6 }
figcaption a { white-space: nowrap }
@media (max-width: 600px) {
  .topics { display: grid; grid-template-columns: repeat(2, 1fr) }
  button { font-size: 14px; padding-inline: 3px }
}
</style>
