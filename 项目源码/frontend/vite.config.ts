import vue from '@vitejs/plugin-vue'
import { defineConfig, loadEnv } from 'vite'
export default defineConfig(() => {
 const env = loadEnv('development', '.', '')
 return {plugins:[vue()],server:{host:'127.0.0.1',port:5178,strictPort:true,proxy:{'/api':{target:`http://127.0.0.1:${env.BACKEND_PORT || 8018}`,changeOrigin:true,ws:true}}}}
})
