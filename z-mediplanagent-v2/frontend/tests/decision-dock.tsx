// Browser-only component fixture. No role, transport, tool runs or conversational responses.
import { useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { ComposerDock } from '../src/components/ComposerDock'
import { Conversation } from '../src/features/chat/Conversation'
import { applyEvent, createTurn } from '../src/features/chat/runEvents'
import type { DecisionScope, SiteSelectionAction } from '../src/features/decision/decision-types'
import { decisionStudyRequests, validateMockAnswer } from '../src/mocks/decision-study'
import { mockBoundaryResult } from '../src/mocks/decisions'
import { designStudyBody } from '../src/mocks/design-study'
import { designStudySources } from '../src/mocks/answer-sources'
import { outpatientTopology } from '../src/mocks/outpatient-topology'

const scope = { turnId: '0', batchId: 'form' }

function Fixture() {
  const [turn, setTurn] = useState(() => createTurn(scope.turnId, { text: '组件测试', attachments: [] }, 0))
  const dock = useRef<HTMLDivElement>(null)
  const count = useRef(0)
  const batch = turn.decisionBatch

  useEffect(() => {
    function open() {
      setTurn(prev => decisionStudyRequests.reduce((current, request) =>
        applyEvent(current, { type: 'decision-request', ...scope, request }, 0), prev))
    }
    function ready() {
      setTurn(prev => applyEvent(prev, { type: 'decision-batch-ready', ...scope,
        decisionIds: decisionStudyRequests.map(item => item.id) }, 0))
    }
    function validate() {
      if (!batch?.submission) return
      const { attemptId, answers } = batch.submission
      const results = []
      for (const { decisionId, answer } of answers) {
        const record = batch.records.get(decisionId)!
        const value = validateMockAnswer(record.request, answer, record.site)
        if (value.message) {
          setTurn(applyEvent(turn, { type: 'decision-batch-receipt', ...scope,
            receipt: { status: 'rejected', attemptId, decisionId, message: value.message } }, 0))
          return
        }
        results.push({ decisionId, summary: value.summary! })
      }
      setTurn(applyEvent(turn, { type: 'decision-batch-receipt', ...scope,
        receipt: { status: 'accepted', results, attemptId } }, 0))
    }
    function tables() {
      setTurn(prev => ({ ...prev, status: 'done', blocks: [...prev.blocks, {
        kind: 'answer', id: 'tables', text: designStudyBody('仅供组件测试的示例清单。'), sources: designStudySources,
        topology: outpatientTopology, suggestions: [],
      }] }))
    }
    const actions = { open, ready, validate, tables }
    for (const [name, fn] of Object.entries(actions)) window.addEventListener('fixture-' + name, fn)
    return () => {
      for (const [name, fn] of Object.entries(actions)) window.removeEventListener('fixture-' + name, fn)
    }
  }, [turn, batch])

  function siteSelection(item: DecisionScope, action: SiteSelectionAction) {
    if (action.type === 'select') {
      setTurn(applyEvent(turn, { type: 'decision-site-select', ...item,
        selection: { attemptId: String(++count.current), target: action.target } }, 0))
    } else {
      const site = batch?.records.get(item.decisionId)?.site
      const result = site && mockBoundaryResult(site, action.outcome)
      if (result) setTurn(applyEvent(turn, { type: 'decision-site-result', ...item, result }, 0))
    }
  }

  return <main className="welcome mediplan-shell" data-chat>
    <Conversation turns={[turn]} onSuggestion={() => {}} onDecision={() => {}} />
    <ComposerDock dockRef={dock} draftPrompt={null} busy={turn.status !== 'done'} docked
      turn={turn} focus={null} onSiteSelection={siteSelection}
      onDecisionDraft={(item, draft) => {
        const next = applyEvent(turn, { type: 'decision-draft', ...item, draft }, 0)
        setTurn(next)
        return next !== turn
      }}
      onDecisionSubmit={item => setTurn(applyEvent(turn, {
        type: 'decision-batch-submit', ...item, attemptId: String(++count.current),
      }, 0))}
      onSend={() => false} onStop={() => {}} />
  </main>
}

export function mount() {
  const host = document.createElement('div')
  host.id = 'root'
  document.getElementById('root')!.replaceWith(host)
  createRoot(host).render(<Fixture />)
}
