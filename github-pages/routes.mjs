// Each tab opens its first page. The same order drives the sidebar and page footer.
export const groups = [
  { en: 'Quick start', zh: '快速开始', pages: [
    ['start', 'Run your first task', '运行第一个任务'],
    ['settings', 'Models and features', '模型与可选功能']
  ] },
  { en: 'Guides', zh: '使用指南', pages: [
    ['overview', 'FlowDive overview', '项目概览'],
    ['controls', 'Voice and controls', '语音与浮条'],
    ['privacy', 'Data and permissions', '数据与权限'],
    ['examples', 'Recorded examples', '复现实测']
  ] },
  { en: 'How it works', zh: '工作原理', pages: [
    ['workflow', 'Shared control', '双控与打断'],
    ['tasks', 'Background tasks', '任务委派'],
    ['context', 'Context compaction', '上下文压缩']
  ] },
  { en: 'Developers', zh: '开发者', pages: [
    ['develop', 'Development setup', '开发与测试'],
    ['harness', 'Background Harness', '接入后台框架'],
    ['protocol', 'Desktop protocol', '桌面通信协议']
  ] },
  { en: 'Prompts', zh: '提示词', pages: [
    ['prompts', 'Model roles', '模型角色'],
    ['actions', 'Action reference', '动作速查']
  ] },
  { en: 'Research', zh: '评测与研究', pages: [
    ['results', 'Desktop evaluation', '桌面端评测'],
    ['experiments', 'H20 experiments', 'H20 前缀复用实验']
  ] }
]
export const pages = groups.flatMap(group => group.pages)
export const project = 'https://github.com/agentscope-ai/FlowDive'
export const base = '/FlowDive/'
export const website = 'https://agentscope-ai.github.io' + base
