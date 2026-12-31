import DefaultTheme from 'vitepress/theme'
import DemoPlayer from './DemoPlayer.vue'
import DiagramGallery from './DiagramGallery.vue'
import HeroDesktop from './HeroDesktop.vue'
import './style.css'
import './home.css'

export default {
  extends: DefaultTheme,
  enhanceApp({ app }) {
    app.component('DemoPlayer', DemoPlayer)
    app.component('DiagramGallery', DiagramGallery)
    app.component('HeroDesktop', HeroDesktop)
  }
}
