import { useRef } from 'react'
import type { KeyboardEvent, ReactNode } from 'react'
import type { DecisionDraft, DecisionRecord, SiteReference, SiteSelectionAction } from './decision-types'
import { RhinoActionBox } from './RhinoActionBox'

export function DecisionContent({ record, busy, answered, siteReference, onDraft, onAdvance, onSiteSelection, children }: {
  record: DecisionRecord
  busy: boolean
  answered: boolean
  siteReference?: SiteReference
  onDraft: (draft: DecisionDraft, advance?: boolean) => void
  onAdvance: () => void
  onSiteSelection: (action: SiteSelectionAction) => void
  children: ReactNode
}) {
  const { request } = record
  const draft = record.draft ?? {}
  const rows = useRef<HTMLDivElement>(null)
  const textInput = useRef<HTMLInputElement>(null)
  const selected = draft.selected ?? []
  const optionRequest = request.kind === 'choice' || request.kind === 'multi-select'
  const allowsText = request.kind === 'input' || (request.kind === 'choice' && request.allowCustom !== false) ||
    (request.kind === 'multi-select' && request.allowCustom)

  function keys(event: KeyboardEvent<HTMLDivElement>) {
    if (busy || event.ctrlKey || event.metaKey || event.altKey || event.nativeEvent.isComposing) return
    const buttons = Array.from(rows.current?.querySelectorAll('button') ?? [])
    const index = buttons.indexOf(event.target as HTMLButtonElement)
    if (index < 0) return
    const number = /^[1-9]$/.test(event.key) ? Number(event.key) : 0
    if (number) {
      const button = buttons[number - 1]
      if (button) button.click()
      else if (number === buttons.length + 1) textInput.current?.focus()
      else return
    } else if (event.key === 'Home') buttons[0]?.focus()
    else if (event.key === 'End') buttons.at(-1)?.focus()
    else if (event.key === 'ArrowDown') (buttons[index + 1] ?? textInput.current)?.focus()
    else if (event.key === 'ArrowUp') buttons[index - 1]?.focus()
    else return
    event.preventDefault()
  }

  return (
    <div className="decision-content" onKeyDown={keys}>
      {request.description && <p className="decision-note">{request.description}</p>}
      {optionRequest && (
        <div className="decision-options" ref={rows} role="group" aria-label="决策选项">
          {request.options.map((option, index) => {
            const checked = selected.includes(option.id)
            return (
              <button key={option.id} type="button" className="decision-option" aria-disabled={busy || undefined}
                aria-keyshortcuts={index < 9 ? String(index + 1) : undefined}
                aria-pressed={checked}
                onClick={() => {
                  if (busy) return
                  if (request.kind === 'choice') onDraft({ selected: [option.id] }, true)
                  else onDraft({ ...draft, selected: checked ? selected.filter(id => id !== option.id) : [...selected, option.id] })
                }}>
                <span className="decision-number" aria-hidden="true">{checked ? '✓' : index + 1}</span>
                <span className="decision-option-label">
                  <strong>{option.label}</strong>
                  {option.description && <small>{option.description}</small>}
                </span>
                {option.recommended && <span className="decision-recommended">推荐</span>}
              </button>
            )
          })}
        </div>
      )}

      {allowsText && (
        <form className="decision-response" onSubmit={event => {
          event.preventDefault()
          if (!busy && answered && request.kind !== 'multi-select') onAdvance()
        }}>
          {optionRequest && <span className="decision-number" aria-hidden="true">{request.options.length + 1}</span>}
          <input ref={textInput} aria-label={request.kind === 'input' ? request.label : '自定义回答'}
            placeholder={request.kind === 'input' ? request.label : request.kind === 'multi-select' ? '补充其他选项…' : '输入自己的想法'}
            inputMode={request.kind === 'input' ? request.inputMode : undefined}
            readOnly={busy} value={draft.text ?? ''}
            onChange={event => onDraft({ ...draft, text: event.currentTarget.value,
              selected: request.kind === 'choice' ? [] : draft.selected })}
            onKeyDown={event => {
              if (event.key === 'Enter' && event.nativeEvent.isComposing) event.preventDefault()
              if (event.key === 'ArrowUp' && !draft.text && rows.current) {
                event.preventDefault()
                Array.from(rows.current.querySelectorAll('button')).at(-1)?.focus()
              }
            }} />
          {request.kind === 'input' && request.unit && <span className="decision-unit">{request.unit}</span>}
        </form>
      )}

      {record.site && <RhinoActionBox site={record.site} busy={busy} onSelection={onSiteSelection} />}
      {request.kind === 'rhino-action' && request.action !== 'site-boundaries' && (
        <div className="decision-picker">
          {draft.picking ? <>
            <button type="button" onClick={() => onDraft({ selection: 'mock-selection', site: siteReference }, true)}>选取示例位置</button>
            <button type="button" onClick={() => onDraft({ ...draft, picking: false })}>取消选择</button>
          </> : <button type="button" disabled={busy || Boolean(request.siteDecisionId && !siteReference)}
            onClick={() => onDraft({ ...draft, picking: true })}>
            {answered ? '已选 · ' : ''}{request.label}（模拟）
          </button>}
        </div>
      )}
      {children}
    </div>
  )
}