import { validInspection } from '../contracts/intake.ts'
import type { Inspect, Receipt } from '../contracts/intake.ts'

export const inspectLocal: Inspect = async ({ text, sources }, signal) => {
  const form = new FormData()
  form.append('text', text)
  for (const { role, file } of sources) form.append(role, file)
  const response = await fetch('./api/mediplan/inspect', {
    method: 'POST', body: form, signal, credentials: 'omit', redirect: 'error',
    headers: { 'X-MediPlan': 'inspect' },
  })
  if (!response.headers.get('content-type')?.includes('application/json')) {
    throw new Error('本地预检服务未连接，请通过 V2 调试入口启动。')
  }
  const result = await response.json()
  if (!response.ok) throw new Error(typeof result?.error === 'string' ? result.error : '本地预检失败。')
  if (!validInspection(result, sources.length) || !(result as Receipt).items.every((item, i) =>
    item.role === sources[i].role && item.name === sources[i].file.name && item.size === sources[i].file.size
    && /^[0-9a-f]{64}$/.test(item.sha256))) {
    throw new Error('预检回执与本次提交不一致。')
  }
  return result as Receipt
}
