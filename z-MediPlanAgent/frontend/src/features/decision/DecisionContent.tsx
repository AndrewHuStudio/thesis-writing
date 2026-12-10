import { useLayoutEffect, useRef } from 'react'
import type { KeyboardEvent } from 'react'
import { Icon } from '../../components/ComposerIcon'
import { decisionSubmitting } from './decision-types'
import type { DecisionAnswer, DecisionDraft, DecisionRecord, SiteSelectionAction } from './decision-types'
import { RhinoActionBox } from './RhinoActionBox'

export function DecisionContent({ record, draft, onDraft, onAnswer, onSiteSelection }: {
  record: DecisionRecord
  draft: DecisionDraft
  onDraft: (draft: DecisionDraft) => void
  onAnswer: (answer: DecisionAnswer) => void
  onSiteSelection: (action: SiteSelectionAction) => void
}) {
  const { request, receipt } = record
  const busy = decisionSubmitting(record)
  const rows = useRef<HTMLDivElement>(null)
  const textInput = useRef<HTMLInputElement>(null)
  const rhinoControls = useRef<HTMLDivElement>(null)
  const previousPicking = useRef(draft.picking)
  const text = draft.text?.trim() ?? ''
  const selected = draft.selected ?? []
  const confirmChoice = request.kind === 'choice' && request.confirmSelection
  const isEntrance = request.kind === 'rhino-action' && request.action === 'entrance'

  useLayoutEffect(() => {
    if (previousPicking.current !== draft.picking) rhinoControls.current?.querySelector('button')?.focus()
    previousPicking.current = draft.picking
  }, [draft.picking])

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

  const chooseRhino = (selection: string | null) => {
    if (request.kind !== 'rhino-action' || request.action === 'site-boundaries') return
    onDraft({ ...draft, picking: false })
    onAnswer({ kind: 'rhino-action', action: request.action, selection })
  }

  return (
    <div className="decision-content" onKeyDown={keys}>
      {request.description && <p className="decision-note">{request.description}</p>}
      {(request.kind === 'choice' || request.kind === 'multi-select') && (
        <div className="decision-options" ref={rows} role="group" aria-label="决策选项">
          {request.options.map((option, index) => {
            const checked = selected.includes(option.id)
            return (
              <button key={option.id} type="button" className="decision-option" aria-disabled={busy || undefined}
                aria-keyshortcuts={index < 9 ? String(index + 1) : undefined}
                aria-pressed={confirmChoice || request.kind === 'multi-select' ? checked : undefined}
                onClick={() => {
                  if (busy) return
                  if (confirmChoice) onDraft({ ...draft, selected: [option.id], text: '' })
                  else if (request.kind === 'choice') onAnswer({ kind: 'choice', optionId: option.id })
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

      {(request.kind === 'choice' || request.kind === 'input') && (
        <form className="decision-response" onSubmit={event => {
          event.preventDefault()
          if (!busy && text) onAnswer({ kind: 'text', value: text })
        }}>
          {request.kind === 'choice' && <span className="decision-number" aria-hidden="true">{request.options.length + 1}</span>}
          <input ref={textInput} aria-label={request.kind === 'input' ? request.label : '自定义回答'}
            placeholder={request.kind === 'input' ? request.label : '输入自己的想法'}
            inputMode={request.kind === 'input' ? request.inputMode : undefined}
            readOnly={busy} value={draft.text ?? ''}
            onChange={event => onDraft({ ...draft, text: event.currentTarget.value,
              selected: confirmChoice ? [] : draft.selected })}
            onKeyDown={event => {
              if (event.key === 'ArrowUp' && !draft.text && rows.current) {
                event.preventDefault()
                Array.from(rows.current.querySelectorAll('button')).at(-1)?.focus()
              }
            }} />
          {request.kind === 'input' && request.unit && <span className="decision-unit">{request.unit}</span>}
          {text && !confirmChoice && <button className="decision-send" type="submit" aria-label="提交回答" aria-disabled={busy || undefined}>
            <Icon name="send" />
          </button>}
        </form>
      )}

      {confirmChoice && <div className="decision-actions">
        <button type="button" className="decision-primary" disabled={!text && !selected.length} aria-disabled={busy || undefined}
          onClick={() => {
            if (!busy) onAnswer(text ? { kind: 'text', value: text } : { kind: 'choice', optionId: selected[0] })
          }}>确认选择</button>
      </div>}
      {request.kind === 'multi-select' && <div className="decision-actions">
        <button type="button" className="decision-primary" disabled={!selected.length} aria-disabled={busy || undefined}
          onClick={() => !busy && onAnswer({ kind: 'multi-select', optionIds: selected })}>确认所选功能</button>
      </div>}
      {request.kind === 'approval' && <>
        <p className="decision-change">{request.change}</p>
        <div className="decision-actions">
          <button type="button" aria-disabled={busy || undefined}
            onClick={() => !busy && onAnswer({ kind: 'approval', approved: false })}>保留原条件</button>
          <button type="button" className="decision-primary" aria-disabled={busy || undefined}
            onClick={() => !busy && onAnswer({ kind: 'approval', approved: true })}>确认变更</button>
        </div>
      </>}
      {record.site && <RhinoActionBox site={record.site} busy={busy} onSelection={onSiteSelection} onAnswer={onAnswer} />}
      {request.kind === 'rhino-action' && request.action !== 'site-boundaries' && <div ref={rhinoControls}>
        {draft.picking ? (
          <div className="decision-picker" role="group" aria-label="Rhino 模拟选择">
            <button type="button" onClick={() => chooseRhino('closed')}>{isEntrance ? '确认出入口位置' : '确认闭合边界'}</button>
            <button type="button" onClick={() => chooseRhino('open')}>{isEntrance ? '模拟无效位置' : '模拟无效边界'}</button>
            <button type="button" onClick={() => chooseRhino('stale')}>模拟过期选择</button>
            <button type="button" onClick={() => chooseRhino(null)}>取消选择</button>
          </div>
        ) : <div className="decision-actions">
          <button type="button" className="decision-primary" aria-disabled={busy || undefined}
            onClick={() => !busy && onDraft({ ...draft, picking: true })}>{request.label}（模拟）</button>
        </div>}
      </div>}

      {busy && <p className="decision-feedback" role="status">正在校验答复…</p>}
      {receipt && receipt.status !== 'accepted' && !draft.picking &&
        <p className="decision-feedback" role="alert" data-status={receipt.status}>{receipt.message}</p>}
    </div>
  )
}
