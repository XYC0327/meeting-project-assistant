import ElementPlus from 'element-plus'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import { createApp } from 'vue'

import App from './Workbench.vue'

import 'element-plus/dist/index.css'
import './styles/main.css'
import './styles/workflow.css'
import './styles/themes.css'
import { initializeTheme } from './utils/theme'

initializeTheme()
createApp(App).use(ElementPlus, { locale: zhCn }).mount('#app')
