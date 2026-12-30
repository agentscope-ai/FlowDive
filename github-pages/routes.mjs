// One inventory drives both languages, the sidebar, the build and the text index.
export const groups = [
  { en: 'Get started', zh: '快速上手', pages: [
    ['overview', 'Project overview', '项目概览'],
    ['start', 'Installation', '安装与排错'],
    ['examples', 'Recorded examples', '复现实测']
  ] },
  { en: 'Use FlowDive', zh: '使用指南', pages: [
    ['controls', 'Voice and controls', '语音与浮条'],
    ['privacy', 'Data and permissions', '数据与权限']
  ] },
  { en: 'How it works', zh: '工作原理', pages: [
    ['workflow', 'Shared control', '双控与打断'],
    ['tasks', 'Background tasks', '任务委派'],
    ['context', 'Context compaction', '上下文压缩']
  ] },
  { en: 'Build and evaluate', zh: '开发与评测', pages: [
    ['develop', 'Development', '开发指南'],
    ['prompts', 'Prompts and actions', '提示词与动作'],
    ['results', 'Evaluation and research', '评测与研究']
  ] }
]
export const pages = groups.flatMap(group => group.pages)
export const project = 'https://github.com/agentscope-ai/FlowDive'
export const base = '/FlowDive/'
export const website = 'https://agentscope-ai.github.io' + base
