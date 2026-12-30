import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import type { FormEvent, KeyboardEvent, RefObject } from 'react'
import { Icon } from './ComposerIcon'
import { shortcuts } from '../features/welcome/shortcuts'
import { addSources, issueFor, limits, maxFiles, maxText, maxTotal, roleNames, rolesFor } from '../contracts/intake'
import type { FileRole, Source, Submission } from '../contracts/intake'

const fileOptions = [
  { kind: 'brief', label: '上传任务书', accept: '.docx,.doc,.pdf,.txt,.md,.dxf,.json,.pptx,.xlsx' },
  { kind: 'redline', label: '上传场地图', accept: '.dxf,.pdf,.json' },
  { kind: 'image', label: '上传参考图片', accept: '.jpg,.jpeg,.png,.gif,.webp,.svg' },
] as const

type FileOption = (typeof fileOptions)[number]

function ImagePreview({ file }: { file: File }) {
  const image = useRef<HTMLImageElement>(null)
  useEffect(() => {
    const element = image.current
    const url = URL.createObjectURL(file)
    if (element) element.src = url
    return () => URL.revokeObjectURL(url)
  }, [file])
  return <img ref={image} className="composer-thumbnail" alt="" />
}

export type ComposerPrompt = { prompt: string; mode: 'shortcut' | 'append' }

export function Composer({ draftPrompt, busy, docked, inputRef: input, onSend, onStop, demo = false }: {
  demo?: boolean
  draftPrompt: ComposerPrompt | null
  busy: boolean
  docked: boolean
  inputRef: RefObject<HTMLTextAreaElement | null>
  onSend: (message: Submission) => Promise<boolean> | boolean
  onStop: () => void
}) {
  const [draft, setDraft] = useState('')
  const [sources, setSources] = useState<Source[]>([])
  const [error, setError] = useState('')
  const [dragging, setDragging] = useState(false)
  const sending = useRef(false)
  const [expanded, setExpanded] = useState(false)
  const [wrapped, setWrapped] = useState(false)
  const form = useRef<HTMLFormElement>(null)
  const measure = useRef<HTMLTextAreaElement>(null)
  const picker = useRef<HTMLInputElement>(null)
  const preferred = useRef<FileRole | undefined>(undefined)
  const menu = useRef<HTMLDivElement>(null)
  const hasAttachments = sources.length > 0
  const canSend = Boolean(draft.trim() || hasAttachments) && !busy
  const stacked = expanded || wrapped || hasAttachments

  useLayoutEffect(() => {
    const container = form.current
    const editor = input.current
    const probe = measure.current
    if (!container || !editor || !probe) return
    const fit = () => {
      probe.value = editor.value
      const line = Number.parseFloat(getComputedStyle(editor).lineHeight)
      const multiline = probe.scrollHeight > Math.ceil(line) + 1
      setWrapped(multiline)
      if (!multiline) setExpanded(false)
      probe.style.width = `${editor.clientWidth}px`
      editor.style.height = `${probe.scrollHeight}px`
      probe.style.width = ''
    }
    fit()
    let width = container.clientWidth
    const observer = new ResizeObserver(() => {
      if (width === container.clientWidth) return
      width = container.clientWidth
      fit()
    })
    observer.observe(container)
    return () => observer.disconnect()
  }, [draft, expanded, hasAttachments, input, stacked, wrapped])

  useEffect(() => {
    if (!draftPrompt) return
    setDraft(current => {
      if (draftPrompt.mode === 'append') return current ? `${current}\n\n${draftPrompt.prompt}` : draftPrompt.prompt
      const [first, ...rest] = current.split('\n')
      const notes = shortcuts.some(task => task.prompt === first) ? rest.join('\n') : current
      return notes.trim() ? `${draftPrompt.prompt}\n${notes}` : draftPrompt.prompt
    })
    input.current?.focus()
  }, [draftPrompt, input])

  function chooseFile(option: FileOption) {
    const control = picker.current
    if (!control) return
    menu.current?.hidePopover()
    preferred.current = option.kind === 'redline' ? 'site' : option.kind === 'image' ? 'reference' : undefined
    control.accept = option.accept
    control.click()
  }

  function add(files: FileList, role?: FileRole) {
    if (demo || busy || sending.current) return
    const incoming = Array.from(files)
    for (const file of incoming) {
      const issue = issueFor(file)
      if (issue) return setError(`${file.name} · ${issue}，本批附件未加入`)
    }
    const bytes = [...sources.map(s => s.file), ...incoming].reduce((n, f) => n + f.size, 0)
    if (sources.length + incoming.length > maxFiles || bytes > maxTotal) {
      return setError('每次最多 12 份资料，合计 64 MB。本批附件未加入。')
    }
    setError('')
    setSources(addSources(sources, incoming, role))
  }

  useEffect(() => {
    const over = (e: DragEvent) => {
      if (!e.dataTransfer?.types.includes('Files')) return
      e.preventDefault()
      e.dataTransfer.dropEffect = demo || busy ? 'none' : 'copy'
      setDragging(!demo && !busy)
    }
    const leave = (e: DragEvent) => {
      if (!e.relatedTarget) setDragging(false)
    }
    const drop = (e: DragEvent) => {
      if (!e.dataTransfer?.types.includes('Files')) return
      e.preventDefault()
      setDragging(false)
      add(e.dataTransfer.files)
    }
    window.addEventListener('dragover', over)
    window.addEventListener('dragleave', leave)
    window.addEventListener('drop', drop)
    return () => {
      window.removeEventListener('dragover', over)
      window.removeEventListener('dragleave', leave)
      window.removeEventListener('drop', drop)
    }
  }, [sources, busy, demo])

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!canSend || sending.current) return
    sending.current = true
    setError('')
    menu.current?.hidePopover()
    try {
      if (await onSend({ text: draft.trim(), sources })) {
        setDraft('')
        setSources([])
        setExpanded(false)
      }
    } finally {
      sending.current = false
      input.current?.focus({ preventScroll: true })
    }
  }

  function editorKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing || event.keyCode === 229) return
    event.preventDefault()
    event.currentTarget.form?.requestSubmit()
  }

  function toggleExpanded() {
    setExpanded(value => !value)
    input.current?.focus({ preventScroll: true })
  }

  return (
    <>
      <form ref={form} className="welcome-composer" data-docked={docked || undefined} data-stacked={stacked || undefined}
        data-expanded={expanded || undefined} data-attachments={hasAttachments || undefined}
        aria-label="消息输入" onSubmit={send}>
        <input ref={picker} type="file" hidden multiple accept={Object.keys(limits).map(ext => '.' + ext).join(',')}
          onChange={event => {
            if (event.currentTarget.files) add(event.currentTarget.files, preferred.current)
            event.currentTarget.value = ''
          }} />
        <textarea ref={measure} className="composer-measure" rows={1} readOnly aria-hidden="true" tabIndex={-1} />
        {dragging && <div className="file-drop">松开以添加资料</div>}
        {error && <div className="upload-error" role="alert">{error}</div>}
        {hasAttachments && (
          <div className="welcome-attachments">
            {sources.map(({ id, file, role }) => {
              const roles = rolesFor(file.name)
              const image = file.type.startsWith('image/')
              return (
                <div className="welcome-attachment" key={id} title={file.name}>
                  {image ? <ImagePreview file={file} /> : <Icon name={role === 'site' ? 'redline' : 'brief'} />}
                  <span>{file.name}</span>
                  {roles.length > 1 && <select aria-label={`${file.name} 的用途`} value={role} disabled={busy}
                    onChange={event => {
                      const role = event.currentTarget.value as FileRole
                      setSources(list => list.map(item => item.id === id ? { ...item, role } : item))
                    }}>
                    {roles.map(value => <option key={value} value={value}>{roleNames[value]}</option>)}
                  </select>}
                  <button type="button" aria-label={image ? '移除参考图片' : `移除 ${file.name}`} disabled={busy}
                    onClick={() => { setError(''); setSources(list => list.filter(item => item.id !== id)) }}>
                    <Icon name="close" />
                  </button>
                </div>
              )
            })}
          </div>
        )}

        <div className="composer-add-slot">
          <button type="button" className="welcome-add" disabled={busy || demo} popoverTarget="welcome-add-options"
            aria-label="添加资料或场地条件" title={demo ? "请到本机预检中添加资料" : "添加资料或场地条件"}>
            <Icon name="add" />
          </button>
          <div ref={menu} id="welcome-add-options" className="welcome-add-options" popover="auto">
            <div className="welcome-add-group" role="group" aria-label="资料输入">
              {fileOptions.map(option => (
                <button type="button" key={option.kind} onClick={() => chooseFile(option)}>
                  <Icon name={option.kind} />{option.label}
                </button>
              ))}
            </div>
            <div className="host-note">选线与标点需连接 Rhino</div>
          </div>
        </div>
        <div className="composer-writing" data-multiline={wrapped || undefined}>
          <textarea ref={input} className="composer-editor" aria-label="询问 MediPlan" title="Enter 发送，Shift + Enter 换行"
            maxLength={maxText} readOnly={busy && sending.current} rows={1} placeholder={demo ? "模拟调度 · 使用固定演示资料" : "输入委托，或拖入 PDF、Word、DXF…"} value={draft}
            onChange={event => setDraft(event.currentTarget.value)} onKeyDown={editorKeyDown} />
          {wrapped && <button type="button" className="composer-expand" aria-label={expanded ? '收起书写区域' : '展开书写区域'}
            title={expanded ? '收起书写区域' : '展开书写区域'} aria-pressed={expanded} onClick={toggleExpanded}>
            <Icon name={expanded ? 'collapse' : 'expand'} />
          </button>}
        </div>
        <div className="composer-actions">
          {busy ? (
            <button type="button" className="welcome-send" aria-label="停止执行" onClick={onStop}>
              <span className="composer-stop" aria-hidden="true" />
            </button>
          ) : (
            <button type="submit" className="welcome-send" disabled={!canSend} aria-label="发送消息">
              <Icon name="send" />
            </button>
          )}
        </div>
      </form>
      {!docked && !demo && <div className="intake-hint">
        V2 本机预检 · <a href="?demo=crew" target="_blank" rel="noopener">多智能体调度演示 ↗</a>
      </div>}
    </>
  )
}
