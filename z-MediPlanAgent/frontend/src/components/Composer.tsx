import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import type { FormEvent, KeyboardEvent, RefObject } from 'react'
import { Icon } from './ComposerIcon'
import { shortcuts } from '../features/welcome/shortcuts'
import type { Message } from '../features/chat/runEvents'

const fileOptions = [
  { kind: 'brief', label: '上传任务书', name: '任务书', accept: '.docx,.pdf,.pptx,.xlsx,.txt' },
  { kind: 'image', label: '上传参考图片', name: '参考图片', accept: 'image/*' },
] as const

const siteOptions = [
  { kind: 'redline', label: '选择用地红线', name: '用地红线' },
  { kind: 'setback', label: '选择建筑退线', name: '建筑退线' },
  { kind: 'entrance', label: '标记出入口', name: '出入口' },
] as const

const attachmentOptions = [...fileOptions, ...siteOptions]
type FileOption = (typeof fileOptions)[number]
type AttachmentKind = (typeof attachmentOptions)[number]['kind']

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

export function Composer({ draftPrompt, busy, docked, inputRef: input, onSend, onStop }: {
  draftPrompt: ComposerPrompt | null
  busy: boolean
  docked: boolean
  inputRef: RefObject<HTMLTextAreaElement | null>
  onSend: (message: Message) => boolean
  onStop: () => void
}) {
  const [draft, setDraft] = useState('')
  const [attachments, setAttachments] = useState<Partial<Record<AttachmentKind, File | true>>>({})
  const [expanded, setExpanded] = useState(false)
  const [wrapped, setWrapped] = useState(false)
  const form = useRef<HTMLFormElement>(null)
  const measure = useRef<HTMLTextAreaElement>(null)
  const picker = useRef<HTMLInputElement>(null)
  const fileKind = useRef<FileOption['kind']>('brief')
  const menu = useRef<HTMLDivElement>(null)
  const addedOptions = attachmentOptions.filter(option => attachments[option.kind])
  const hasAttachments = addedOptions.length > 0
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
    fileKind.current = option.kind
    control.accept = option.accept
    control.click()
  }

  function setAttachment(kind: AttachmentKind, value: File | true | undefined) {
    setAttachments(current => ({ ...current, [kind]: value }))
  }

  function chooseSite(kind: (typeof siteOptions)[number]['kind']) {
    menu.current?.hidePopover()
    setAttachment(kind, true)
  }

  function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!canSend) return
    if (!onSend({
      text: draft.trim(),
      attachments: addedOptions.map(({ kind, name }) => {
        const value = attachments[kind]
        return value instanceof File ? value.name : `${name}（模拟）`
      }),
    })) return
    setDraft('')
    setAttachments({})
    setExpanded(false)
    menu.current?.hidePopover()
    input.current?.focus({ preventScroll: true })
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
    <form ref={form} className="welcome-composer" data-docked={docked || undefined} data-stacked={stacked || undefined}
      data-expanded={expanded || undefined} data-attachments={hasAttachments || undefined}
      aria-label="消息输入" onSubmit={send}>
      <input ref={picker} type="file" hidden
        onChange={event => {
          const selected = event.currentTarget.files?.[0]
          if (selected) setAttachment(fileKind.current, selected)
          event.currentTarget.value = ''
        }} />
      <textarea ref={measure} className="composer-measure" rows={1} readOnly aria-hidden="true" tabIndex={-1} />

      {addedOptions.length > 0 && (
        <div className="welcome-attachments">
          {addedOptions.map(({ kind, name }) => {
            const value = attachments[kind]
            const caption = value instanceof File ? value.name : `${name}（模拟）`
            return (
              <span className="welcome-attachment" key={kind} title={caption}>
                {kind === 'image' && value instanceof File ? <ImagePreview file={value} /> : <Icon name={kind} />}
                <span>{caption}</span>
                <button type="button" aria-label={`移除${name}`} onClick={() => setAttachment(kind, undefined)}>
                  <Icon name="close" />
                </button>
              </span>
            )
          })}
        </div>
      )}

      <div className="composer-add-slot">
        <button type="button" className="welcome-add" popoverTarget="welcome-add-options"
          aria-label="添加资料或场地条件" title="添加资料或场地条件">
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
          <div className="welcome-add-group" role="group" aria-label="场地操作">
            {siteOptions.map(option => (
              <button type="button" key={option.kind} onClick={() => chooseSite(option.kind)}>
                <Icon name={option.kind} />{option.label}
              </button>
            ))}
          </div>
        </div>
      </div>
      <div className="composer-writing" data-multiline={wrapped || undefined}>
        <textarea ref={input} className="composer-editor" aria-label="询问 MediPlan" title="Enter 发送，Shift + Enter 换行"
          rows={1} placeholder="询问 MediPlan…" value={draft}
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
  )
}
