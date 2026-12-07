import type { ReactNode, Ref } from 'react'
import { STATUS, kTokens, used } from './crew-shared'
import type { CrewAgent } from './crew-shared'

type Props = {
  ref: Ref<HTMLDivElement>
  agent: CrewAgent
  at: { x: number; y: number; w: number } | null
  onClose: () => void
  toolReceipt?: ReactNode
}

export function CrewDetails({ ref, agent, at, onClose, toolReceipt }: Props) {
  const isTool = agent.toolId !== undefined
  return (
    <div ref={ref} className="crew-details" popover="manual" role="dialog"
      aria-label={`${agent.name} 详情`}
      onKeyDown={event => { if (event.key === 'Escape') onClose() }}
      style={at ? { left: at.x, top: at.y, width: at.w } : { visibility: 'hidden' }}>
      <div className="crew-details-top">
        <strong style={{ color: agent.color }}>{isTool ? '工具执行回执' : agent.name}</strong>
        <button type="button" onClick={onClose} aria-label={isTool ? '关闭工具详情' : '关闭智能体详情'}>×</button>
      </div>
      {isTool ? toolReceipt : <dl>
        <dt>状态</dt><dd>{STATUS[agent.status]}</dd>
        {agent.model && <><dt>模型</dt><dd>{agent.model}</dd></>}
        {agent.contextLimit !== undefined && <>
          <dt>上下文</dt><dd>{kTokens(used(agent))} / {kTokens(agent.contextLimit)} Token</dd>
        </>}
        {agent.activity && <><dt>当前工作</dt><dd>{agent.activity}</dd></>}
        {agent.task && <><dt>任务</dt><dd>{agent.task}</dd></>}
      </dl>}
      <small>模拟运行数据</small>
    </div>
  )
}
