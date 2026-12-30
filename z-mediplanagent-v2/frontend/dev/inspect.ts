import { execFile } from 'node:child_process'
import { createHash } from 'node:crypto'
import { existsSync } from 'node:fs'
import { mkdtemp, realpath, rm, writeFile } from 'node:fs/promises'
import type { IncomingMessage, ServerResponse } from 'node:http'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import type { Plugin } from 'vite'
import {
  extension, issueFor, maxFiles, maxText, maxTotal, roleNames, rolesFor, validInspection,
} from '../src/contracts/intake.ts'
import type { FileRole, Inspection, Receipt } from '../src/contracts/intake.ts'

const action = '/api/mediplan/inspect'
const envelopeLimit = maxTotal + 512_000
class InputError extends Error {}

function sameMachine(req: IncomingMessage) {
  const { host, origin } = req.headers
  return ['127.0.0.1', '::1', '::ffff:127.0.0.1'].includes(req.socket.remoteAddress ?? '')
    && /^(?:127\.0\.0\.1|localhost|\[::1\])(?::\d+)?$/.test(host ?? '')
    && origin === `http://${host}` && req.headers['x-mediplan'] === 'inspect'
}

async function formData(req: IncomingMessage) {
  const type = req.headers['content-type']
  if (!type?.startsWith('multipart/form-data;')) throw new InputError('请使用附件表单提交。')
  const chunks: Buffer[] = []
  let bytes = 0
  for await (const chunk of req) {
    bytes += chunk.length
    if (bytes > envelopeLimit) throw new InputError('本次资料超过 64 MB。')
    chunks.push(chunk)
  }
  try {
    return await new Response(new Uint8Array(Buffer.concat(chunks)), { headers: { 'Content-Type': type } }).formData()
  } catch {
    throw new InputError('无法读取附件表单，请重新选择文件。')
  }
}

function runOffline(root: string, manifest: string, count: number, signal: AbortSignal) {
  const local = join(root, 'workspace/temp/frontend-venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python')
  const python = process.env.MEDIPLAN_PYTHON || (existsSync(local) ? local : process.platform === 'win32' ? 'python' : 'python3')
  return new Promise<Inspection>((resolve, reject) => {
    const worker = execFile(python, ['-I', '-B', '-X', 'utf8', 'frontend/dev/inspect_sources.py'],
      { cwd: root, timeout: 45000, signal, windowsHide: true, encoding: 'utf8' }, (error, stdout) => {
        if (error) return reject(error)
        try {
          const report = JSON.parse(stdout)
          if (!validInspection(report, count)) throw new Error('Invalid response')
          resolve(report)
        } catch (e) { reject(e) }
      })
    worker.stdin?.on('error', reject)
    worker.stdin?.end(manifest)
  })
}

async function inspect(root: string, body: FormData, signal: AbortSignal): Promise<Receipt> {
  const text = body.get('text')
  if (typeof text !== 'string' || text.length > maxText || body.getAll('text').length !== 1) {
    throw new InputError('请检查委托正文，最多 5 万字符。')
  }
  const entries: { role: FileRole; file: File }[] = []
  let size = 0
  for (const [name, file] of body.entries()) {
    if (name === 'text') continue
    const role = name as FileRole
    if (typeof file === 'string' || !Object.hasOwn(roleNames, role) || !rolesFor(file.name).includes(role)) {
      throw new InputError('附件用途与格式不匹配。')
    }
    const issue = issueFor(file)
    if (issue) throw new InputError(issue)
    size += file.size
    if (entries.length >= maxFiles || size > maxTotal) throw new InputError('每次最多 12 份资料，合计 64 MB。')
    entries.push({ role, file })
  }
  if (!text.trim() && !entries.length) throw new InputError('请填写委托或添加资料。')

  // Only generated paths cross the Python boundary. Uploaded names are display metadata.
  const dir = await mkdtemp(join(await realpath(tmpdir()), 'mediplan-web-'))
  try {
    const files = []
    const meta = []
    for (const { role, file } of entries) {
      signal.throwIfAborted()
      const path = join(dir, `${files.length}.${extension(file.name)}`)
      const bytes = Buffer.from(await file.arrayBuffer())
      await writeFile(path, bytes, { flag: 'wx', mode: 0o600 })
      files.push({ role, path })
      meta.push({ role, name: file.name, size: file.size, sha256: createHash('sha256').update(bytes).digest('hex') })
    }
    const { items, check } = await runOffline(root, JSON.stringify({ text, files }), files.length, signal)
    return { check, items: meta.map((file, i) => ({ ...items[i], ...file })) }
  } finally {
    await rm(dir, { recursive: true, force: true, maxRetries: 3 })
  }
}

export function localInspection(root: string): Plugin {
  async function handle(req: IncomingMessage, res: ServerResponse, next: () => void) {
    if (req.url !== action) return next()
    const reply = (code: number, result: unknown) => {
      if (res.destroyed) return
      res.writeHead(code, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' })
      res.end(JSON.stringify(result))
    }
    if (!sameMachine(req) || req.method !== 'POST') return reply(403, { error: '仅支持本机同源调试。' })
    if (Number(req.headers['content-length']) > envelopeLimit) return reply(413, { error: '本次资料超过 64 MB。' })
    const controller = new AbortController()
    res.on('close', () => controller.abort())
    try {
      reply(200, await inspect(root, await formData(req), controller.signal))
    } catch (error) {
      if (error instanceof InputError) return reply(400, { error: error.message })
      reply(503, { error: '本机预检未能完成，请检查 V2 的 Python 环境与前端调试依赖。' })
    }
  }
  return {
    name: 'mediplan-offline-inspection',
    configureServer(server) { server.middlewares.use(handle) },
    configurePreviewServer(server) { server.middlewares.use(handle) },
  }
}
