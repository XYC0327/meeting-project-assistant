import axios from 'axios'
import {userMessage} from '../utils/userMessage'
interface Envelope<T> { code: number; message: string; data: T; trace_id: string | null }
const http = axios.create({ baseURL: '/api', timeout: 10_000 })
http.interceptors.response.use(response => {
  if (response.config.responseType === 'blob') return response
  const body = response.data as Envelope<unknown>
  if (!body || typeof body.code !== 'number') throw new Error('服务器响应格式错误')
  if (body.code !== 0) throw new Error(userMessage(body.message))
  return body.data as never
}, async error => {
  let body = error.response?.data
  if (body instanceof Blob) { try { body = JSON.parse(await body.text()) } catch { body = null } }
  throw new Error(userMessage(body?.message || (error.code === 'ECONNABORTED' ? '操作等待超时，请先刷新当前页面确认处理结果，再决定是否重试。' : '连接暂时不可用，请检查网络后重试。')))
})
export function get<T>(url: string): Promise<T> { return http.get(url) as unknown as Promise<T> }
export function post<T>(url: string, data = {}, timeout?: number): Promise<T> { return http.post(url, data, {timeout}) as unknown as Promise<T> }
export function put<T>(url: string, data: unknown): Promise<T> { return http.put(url, data) as unknown as Promise<T> }
export async function download(url: string, filename: string) {
  const response = await http.get(url, {responseType:'blob'})
  const href = URL.createObjectURL(response.data)
  const a = document.createElement('a'); a.href = href; a.download = filename; a.click()
  setTimeout(() => URL.revokeObjectURL(href), 1000)
}
