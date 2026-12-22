import { createApp } from 'vue'
import 'element-plus/dist/index.css'
import App from './App.vue'
import './styles.css'
const loopback = ['127.0.0.1', 'localhost', '[::1]'].includes(location.hostname)
if (__CONNECTED__ && location.protocol !== 'https:' && !(location.protocol === 'http:' && loopback)) {
  document.querySelector('#app')!.textContent = '请通过 HTTPS 打开管理控制台。'
} else {
  createApp(App).mount('#app')
}
