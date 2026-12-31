<script setup>
import { computed, ref } from 'vue'
import { useData, withBase } from 'vitepress'
import { project } from '../routes.mjs'

const { lang } = useData()
const zh = computed(() => lang.value === 'zh-CN')
const video = ref()
const time = ref(0)
const chapters = [
  [0, 'Explore ReMe', '了解 ReMe'],
  [15, 'Delegate', '委派网页'],
  [20.25, 'Make the slide', '制作幻灯片'],
  [63.917, 'Save and wait', '保存并等待'],
  [76.25, 'Open the guide', '自动打开网页']
]

async function playAt(start) {
  video.value.currentTime = start
  try {
    await video.value.play()
  } catch (error) {
    // Pausing while the selected chapter buffers cancels play().
    if (error.name !== 'AbortError') throw error
  }
}
</script>

<template>
  <div class="demo">
    <video ref="video" controls playsinline preload="metadata"
      :aria-label="zh ? 'FlowDive 并行制作幻灯片和网页，95 秒无声演示' : 'FlowDive makes a slide and a website in parallel, 95 seconds, silent'"
      :src="withBase('/reme-flowdive.mp4')" :poster="withBase('/reme-flowdive.jpg')"
      @timeupdate="time = $event.target.currentTime" />
    <div class="chapters" role="group" :aria-label="zh ? '视频章节' : 'Video chapters'">
      <button v-for="([start, en, cn], index) in chapters" :key="start"
        :aria-current="time >= start && time < (chapters[index + 1]?.[0] ?? Infinity) ? 'step' : undefined"
        @click="playAt(start)">
        <span>{{ new Date(Math.round(start) * 1000).toISOString().slice(14, 19) }}</span>
        {{ zh ? cn : en }}
      </button>
    </div>
    <a :href="project + '/blob/main/docs/demo/recording.md'">{{ zh ? '查看 15 条提示词与 81 条动作记录' : 'Read all 15 prompts and 81 commands' }}</a>
    · <a :href="withBase('/reme-flowdive.mp4')" download>{{ zh ? '下载' : 'Download' }} MP4</a>
  </div>
</template>

<style scoped>
.demo { font-size: 14px; margin: 20px 0; text-align: center }
video { display: block; width: 100%; aspect-ratio: 16/9; border-radius: 14px; background: #0a1027 }
.chapters { display: grid; grid-template-columns: repeat(5, 1fr); gap: 6px; margin: 14px 0 }
button { text-align: left; padding: 7px 4px; border-top: 2px solid var(--vp-c-divider); font-weight: 550 }
button span { display: block; color: var(--vp-c-text-2); font-size: 12px; font-variant-numeric: tabular-nums }
button:hover, button[aria-current] { color: var(--vp-c-brand-1); border-color: currentColor }
@media (max-width: 640px) {
  .chapters { grid-template-columns: repeat(2, 1fr) }
  button:last-child { grid-column: 1 / -1 }
  button span { display: inline; margin-right: 5px }
}
</style>
