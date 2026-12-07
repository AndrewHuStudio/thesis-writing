import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import type { FormEvent, KeyboardEvent } from 'react'
import mark from '../../assets/mediplan-mark.svg'
import { WelcomeBackground } from './WelcomeBackground'
import './welcome.css'

const paths = {
  plan: 'M2 2h12v12H2zM7 2v6h3M7 11v3M12 8h2',
  clipboard: 'M5 3H3v11h10V3h-2M5 2h6v3H5zM5.5 8h5m-5 3h5',
  refine: 'M5 2H2v3m9-3h3v3m0 6v3h-3m-9-3v3h3m0-6 2 2 4-4',
  brief: 'M3 1.5h6l4 4v9H3zM9 1.5v4h4M8 12V7M5.8 9.2 8 7l2.2 2.2',
  image: 'M2 2h12v12H2zM2 11l4-4 3 3 2-2 3 3M11 5h.01',
  redline: 'M8 2l6 4-2.2 7H4.2L2 6z',
  setback: 'M5 2H2v3m9-3h3v3m0 6v3h-3m-9-3v3h3M5 5h6v6H5z',
  entrance: 'M13 6.5c0 3-5 7.5-5 7.5S3 9.5 3 6.5a5 5 0 1 1 10 0ZM10 6.5a2 2 0 1 0-4 0 2 2 0 0 0 4 0Z',
  add: 'M8 2.5v11M2.5 8h11',
  send: 'M8 13V3M3.5 7.5 8 3l4.5 4.5',
  close: 'm4 4 8 8m0-8-8 8',
}

const shortcuts = [
  {
    icon: 'plan',
    label: '生成门诊平面',
    prompt: '请帮我设计一套医院门诊平面。请结合现有场地条件和实际使用需求，合理安排功能空间与交通流线，形成满足医疗建筑设计要求的平面方案。',
  },
  {
    icon: 'clipboard',
    label: '编制设计任务书',
    prompt: '请帮我编制一份门诊设计任务书。请结合项目条件、适用的医疗建筑设计规范和同类案例，明确建设规模、功能分区、空间配置、房间数量和面积要求，供后续方案设计使用。',
  },
  {
    icon: 'refine',
    label: '优化设计方案',
    prompt: '请帮我审阅并优化现有门诊设计方案。请结合项目条件，从功能配置、空间关系、面积分配、交通流线和适用规范等方面找出主要问题，并据此调整方案。',
  },
] as const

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

function fitEditor(editor: HTMLTextAreaElement) {
  editor.style.height = '0px'
  editor.style.height = `${editor.scrollHeight}px`
}

function Icon({ name }: { name: keyof typeof paths }) {
  return (
    <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.3"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={paths[name]} />
    </svg>
  )
}

export function Welcome() {
  const [draft, setDraft] = useState('')
  const [attachments, setAttachments] = useState<Partial<Record<AttachmentKind, File | true>>>({})
  const [sending, setSending] = useState(false)
  const [receipt, setReceipt] = useState('')
  const input = useRef<HTMLTextAreaElement>(null)
  const picker = useRef<HTMLInputElement>(null)
  const fileKind = useRef<FileOption['kind']>('brief')
  const menu = useRef<HTMLDivElement>(null)
  const replyTimer = useRef<number | undefined>(undefined)
  const addedOptions = attachmentOptions.filter(option => attachments[option.kind])
  const canSend = Boolean(draft.trim() || addedOptions.length) && !sending

  useLayoutEffect(() => {
    if (input.current) fitEditor(input.current)
  }, [draft])

  useEffect(() => {
    const editor = input.current
    if (!editor) return
    const fit = () => fitEditor(editor)
    window.addEventListener('resize', fit)
    return () => window.removeEventListener('resize', fit)
  }, [])

  useEffect(() => () => window.clearTimeout(replyTimer.current), [])

  function fillPrompt(prompt: string) {
    setDraft(current => {
      const [first, ...rest] = current.split('\n')
      const notes = shortcuts.some(task => task.prompt === first) ? rest.join('\n') : current
      return notes.trim() ? `${prompt}\n${notes}` : prompt
    })
    input.current?.focus()
  }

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
    if (!canSend || replyTimer.current !== undefined) return
    const contents = [draft.trim() && '消息', ...addedOptions.map(option => option.name)].filter(Boolean).join('、')
    setDraft('')
    setAttachments({})
    setReceipt('正在模拟发送…')
    setSending(true)
    menu.current?.hidePopover()
    replyTimer.current = window.setTimeout(() => {
      replyTimer.current = undefined
      setReceipt(`模拟已收到${contents}。`)
      setSending(false)
    }, 680)
  }

  function editorKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing || event.keyCode === 229) return
    event.preventDefault()
    event.currentTarget.form?.requestSubmit()
  }

  return (
    <section className="welcome" aria-labelledby="welcome-title">
      <WelcomeBackground />
      <div className="welcome-content">
        <header className="welcome-brand">
          <img src={mark} width="64" height="64" alt="" />
          <h1 id="welcome-title">MediPlan</h1>
        </header>

        <div className="welcome-shortcuts" role="group" aria-label="快捷入口">
          {shortcuts.map(task => (
            <button type="button" key={task.icon} onClick={() => fillPrompt(task.prompt)}>
              <Icon name={task.icon} />{task.label}
            </button>
          ))}
        </div>

        <form className="welcome-composer" aria-label="消息输入" onSubmit={send}>
          <input ref={picker} type="file" hidden
            onChange={event => {
              const selected = event.currentTarget.files?.[0]
              if (selected) setAttachment(fileKind.current, selected)
              event.currentTarget.value = ''
            }} />
          <textarea ref={input} aria-label="询问 MediPlan" title="Enter 发送，Shift + Enter 换行"
            rows={1} placeholder="询问 MediPlan…" value={draft}
            onChange={event => setDraft(event.currentTarget.value)} onKeyDown={editorKeyDown} />

          {addedOptions.length > 0 && (
            <div className="welcome-attachments">
              {addedOptions.map(({ kind, name }) => {
                const value = attachments[kind]
                const caption = value instanceof File ? value.name : `${name}（模拟）`
                return (
                  <span className="welcome-attachment" key={kind} title={caption}>
                    <Icon name={kind} /><span>{caption}</span>
                    <button type="button" aria-label={`移除${name}`} onClick={() => setAttachment(kind, undefined)}>
                      <Icon name="close" />
                    </button>
                  </span>
                )
              })}
            </div>
          )}

          <div className="welcome-toolbar">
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
            <button type="submit" className="welcome-send" disabled={!canSend} aria-label={sending ? '正在模拟发送' : '发送消息'}>
              {sending ? <span className="welcome-spinner" aria-hidden="true" /> : <Icon name="send" />}
            </button>
          </div>
        </form>
        <p className="welcome-receipt" role="status">{receipt}</p>
      </div>
    </section>
  )
}
