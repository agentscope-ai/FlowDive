import DefaultTheme from 'vitepress/theme'
import DemoPlayer from './DemoPlayer.vue'
import './style.css'

export default {
  extends: DefaultTheme,
  enhanceApp({ app }) {
    app.component('DemoPlayer', DemoPlayer)
  }
}
