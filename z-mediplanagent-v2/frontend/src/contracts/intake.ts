export const roleNames = { brief: '任务书', site: '场地图', reference: '参考' } as const
export type FileRole = keyof typeof roleNames
export type Source = { id: string; role: FileRole; file: File }
export type Submission = { text: string; sources: Source[] }

export type Reading = {
  state: 'read' | 'reference' | 'blocked'
  detail: string
  preview?: string
}
export type Check = {
  state: 'checked' | 'pending' | 'blocked'
  detail: string
  project?: string
  build?: string
  roles?: string[]
}
export type Inspection = { items: Reading[]; check: Check }
export type Receipt = {
  items: (Reading & { name: string; size: number; role: FileRole; sha256: string })[]
  check: Check
}
export type Inspect = (request: Submission, signal: AbortSignal) => Promise<Receipt>

export const maxFiles = 12
export const maxTotal = 64_000_000
export const maxText = 50_000
const mb = 1_000_000
export const limits = {
  pdf: 32 * mb, docx: 32 * mb, doc: 32 * mb, txt: 200_000, md: 200_000,
  json: 200_000, dxf: 16 * mb, xlsx: 16 * mb, pptx: 32 * mb,
  png: 16 * mb, jpg: 16 * mb, jpeg: 16 * mb, webp: 16 * mb, gif: 16 * mb, svg: 16 * mb,
}
export function extension(name: string) {
  return /\.([a-z0-9]+)$/i.exec(name)?.[1].toLowerCase() ?? ''
}

export function issueFor(file: Pick<File, 'name' | 'size'>) {
  const ext = extension(file.name)
  if (!Object.hasOwn(limits, ext)) return '暂不支持这种文件格式'
  const limit = limits[ext as keyof typeof limits]
  if (!file.size) return '文件为空'
  if (file.size > limit) return `文件超过 ${limit / mb} MB`
}

export function rolesFor(name: string): FileRole[] {
  switch (extension(name)) {
    case 'pdf': return ['brief', 'site', 'reference']
    case 'dxf': case 'json': return ['site', 'reference']
    case 'docx': case 'doc': case 'txt': case 'md': return ['brief', 'reference']
    default: return ['reference']
  }
}

// Defaults are suggestions. Never overwrite an earlier choice or collapse same-name files.
export function addSources(previous: Source[], files: File[], preferred?: FileRole) {
  const next = [...previous]
  const hasBrief = files.some(f => rolesFor(f.name)[0] === 'brief' && extension(f.name) !== 'pdf')
  const hasSite = files.some(f => rolesFor(f.name)[0] === 'site')
  for (const file of files) {
    const roles = rolesFor(file.name)
    let role = roles[0]
    if (preferred && roles.includes(preferred)) role = preferred
    else if (extension(file.name) === 'pdf') {
      if (/总平面|场地|条件图|site[ _-]?plan/i.test(file.name)) role = 'site'
      else if (hasBrief || next.some(s => s.role === 'brief')) {
        role = hasSite || next.some(s => s.role === 'site') ? 'reference' : 'site'
      }
    }
    next.push({ file, role, id: crypto.randomUUID() })
  }
  return next
}

export function validInspection(value: unknown, count: number): value is Inspection {
  if (!value || typeof value !== 'object') return false
  const { items, check } = value as Inspection
  return Array.isArray(items) && items.length === count && items.every(item =>
    item && ['read', 'reference', 'blocked'].includes(item.state) && typeof item.detail === 'string'
    && (item.preview === undefined || typeof item.preview === 'string'))
    && !!check && ['checked', 'pending', 'blocked'].includes(check.state) && typeof check.detail === 'string'
    && (check.project === undefined || typeof check.project === 'string')
    && (check.build === undefined || typeof check.build === 'string')
    && (check.roles === undefined || (Array.isArray(check.roles) && check.roles.every(r => typeof r === 'string')))
    && (check.state !== 'checked' || (!!check.project && !items.some(i => i.state === 'blocked')))
}
