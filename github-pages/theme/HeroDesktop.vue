<script setup>
import { computed, ref } from 'vue'
import { useData, withBase } from 'vitepress'

const { lang } = useData()
const zh = computed(() => lang.value === 'zh-CN')
const slide = ref(false)
const prompt = computed(() => {
  if (slide.value) return zh.value ? '把幻灯片的标题加粗。' : 'Make the full slide title bold.'
  return zh.value ? '网页做好了就用 Chrome 打开。' : 'Open it in Chrome when it’s ready.'
})
</script>

<template>
  <div class="desktop" role="group" :aria-label="zh ? '并行任务示意，点击窗口切换' : 'Parallel tasks preview. Select a window to bring it forward.'">
    <button class="window deck" :aria-pressed="slide" @click="slide = true"
      :aria-label="zh ? '查看幻灯片' : 'Show the slide'">
      <span class="chrome"><i></i><b>P</b> ReMe Parallel.pptx</span>
      <span class="paper" lang="en">
        <strong>ReMe — Memory for AI Agents</strong>
        <span class="columns">
          <span><b>File System</b>Markdown storage<br>Keyword and tag search<br>Shell and Python</span>
          <span><b>Context Layer</b>Session capture<br>Linked summaries<br>Cross-agent sharing</span>
        </span>
      </span>
    </button>
    <button class="window browser" :aria-pressed="!slide" @click="slide = false"
      :aria-label="zh ? '查看网页' : 'Show the web guide'">
      <span class="chrome"><i></i><span>ReMe-Guide.html</span></span>
      <span class="guide" lang="en">
        <span class="tabs"><b>Overview</b> How It Works &emsp; Quick Start</span>
        <strong>ReMe</strong>
        Memory for AI agents
        <svg viewBox="0 0 200 190" aria-hidden="true">
          <defs>
            <linearGradient id="glass" x2="1" y2=".7">
              <stop stop-color="#efffff"/><stop offset=".54" stop-color="#86edff"/><stop offset="1" stop-color="#327bff"/>
            </linearGradient>
            <linearGradient id="edge">
              <stop stop-color="#52e9fa"/><stop offset=".49" stop-color="#3356eb"/><stop offset=".51" stop-color="#82dcff"/><stop offset="1" stop-color="#7f3bff"/>
            </linearGradient>
            <g id="sheet" stroke="#cdfaff" stroke-width=".8">
              <path fill="url(#edge)" d="M11 50v7q0 5 8 9l72 38q9 5 18 0l72-38q8-4 8-9v-7Z"/>
              <path fill="url(#glass)" d="M19 43 91 5q9-5 18 0l72 38q16 8 0 16l-72 38q-9 5-18 0L19 59q-16-8 0-16Z"/>
            </g>
          </defs>
          <use href="#sheet" y="76" opacity=".72"/>
          <use href="#sheet" y="39" opacity=".86"/>
          <use href="#sheet" y="2"/>
        </svg>
      </span>
    </button>
    <div class="bar">
      <img :src="withBase('/bird.svg')" alt="FlowDive">
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2 10v4m5-9v14m5-17v20m5-15v10m5-7v4"/></svg>
      <span aria-live="polite">{{ prompt }}</span>
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m2 7 10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5"/></svg>
      <i></i>
    </div>
  </div>
</template>

<style scoped>
.desktop {
  position: relative;
  container-type: inline-size;
  aspect-ratio: 1.15;
  isolation: isolate;
  color: #10192d;
}
.desktop::before {
  content: "";
  position: absolute;
  inset: -20% -24%;
  background: radial-gradient(ellipse at 30% 40%, #5dece950, transparent 44%),
    radial-gradient(ellipse at 66% 39%, #74afff77, transparent 43%),
    radial-gradient(ellipse at 68% 68%, #a98bff65, transparent 39%);
  filter: blur(22px);
}
.window, .bar {
  position: absolute;
  border: 1px solid #fff;
  box-shadow: 0 0 0 1px #14294f0d, 0 3cqw 6cqw -2cqw #192f6333, 0 .6cqw 1.6cqw #1e426c12;
  overflow: hidden;
}
.window {
  width: 72%;
  border-radius: 2.3cqw;
  background: #f4f6fa;
  text-align: left;
  transition: transform .25s;
}
.window[aria-pressed="true"] { z-index: 1 }
.window:hover, .window:focus-visible { transform: translateY(-.65cqw) }
.window:focus-visible { outline: 3px solid var(--accent); outline-offset: 3px }
.chrome {
  height: 5.8cqw;
  display: flex;
  align-items: center;
  justify-content: center;
  background: #fafbfc;
  font-size: 1.86cqw;
  font-weight: 500;
  color: #515762;
}
.chrome i { position: absolute; left: 2.3cqw; width: 1.5cqw; height: 1.5cqw; border-radius: 50%; background: #ff6059; box-shadow: 2.5cqw 0 #ffbd44, 5cqw 0 #28c840 }
.chrome b { color: white; background: #dd502d; border-radius: .42cqw; padding: 0 .5cqw; margin-right: 1cqw; line-height: 2.4cqw }
.deck { top: 1%; left: 1% }
.paper { display: block; margin: 1.7cqw; height: 36cqw; padding: 3cqw 4cqw; background: white; box-shadow: 0 .2cqw .8cqw #23345016 }
.paper strong { display: block; font-size: 3.55cqw; letter-spacing: -.03em; line-height: 1.2 }
.columns { display: grid; grid-template-columns: 1fr 1fr; gap: 3cqw; font-size: 2.03cqw; line-height: 1.78; margin-top: 2cqw }
.columns b { display: block; color: #6651b6; font-size: 2.7cqw; margin-bottom: .6cqw }
.browser { right: 0; top: 41%; width: 65% }
.chrome span { background: #e9ecf0; border-radius: .9cqw; width: 56%; text-align: center; line-height: 3.5cqw; font-size: 1.7cqw }
.guide {
  display: block;
  height: 30.5cqw;
  padding: 3cqw 4.4cqw;
  color: #dae7ff;
  font-size: 2.25cqw;
  background: radial-gradient(ellipse at 95% 80%, #554cd2, transparent 55%), linear-gradient(118deg, #0b1428, #15295a);
}
.tabs { display: block; font-size: 1.8cqw; line-height: 1.7; color: #b6c8eb }
.tabs b { display: inline-block; border-bottom: .28cqw solid #6ee3ff; color: white; margin-right: 2.5cqw }
.guide strong { display: block; margin: 4.5cqw 0 .7cqw; font-size: 7cqw; line-height: 1.1; letter-spacing: -.055em; color: white }
.guide svg { position: absolute; width: 26cqw; bottom: 1.6cqw; right: 2.3cqw; filter: drop-shadow(0 0 2.4cqw #4eabff75) }
.bar {
  z-index: 3;
  bottom: 1%;
  left: 10%;
  width: 80%;
  height: 10cqw;
  display: flex;
  align-items: center;
  gap: 1.7cqw;
  border-radius: 6cqw;
  padding: 0 2.3cqw;
  background: #ffffffec;
  backdrop-filter: blur(20px);
  font-size: 2.55cqw;
  line-height: 1;
  font-weight: 500;
  letter-spacing: -.015em;
}
.bar img { width: 6cqw }
.bar svg { width: 3.5cqw; fill: none; stroke: currentColor; stroke-width: 2; stroke-linecap: round; stroke-linejoin: round }
.bar svg:first-of-type { color: #087ec5 }
.bar span { flex: 1 }
.bar i { width: 5.8cqw; height: 5.8cqw; background: #ebeff5; border-radius: 50%; display: grid; place-items: center }
.bar i::before { content: ""; width: 2cqw; height: 2cqw; border-radius: .4cqw; background: currentColor }
@media (prefers-reduced-motion: reduce) {
  .window { transition: none }
  .window:hover, .window:focus-visible { transform: none }
}
</style>
