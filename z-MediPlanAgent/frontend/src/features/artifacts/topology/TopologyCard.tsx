import { useId, useMemo, useRef, useState } from 'react'
import { ExecutionIcon } from '../../execution/ExecutionIcon'
import { createGraphLayout, graphBounds } from './graph-layout'
import { TopologyGraph, TopologyScene } from './TopologyGraph'
import { topologyZones } from './topology-types'
import type { TopologyArtifact } from './topology-types'
import './topology.css'

export function TopologyCard({ artifact }: { artifact: TopologyArtifact }) {
  const title = useId()
  const modal = useRef<HTMLDialogElement>(null)
  const opener = useRef<HTMLButtonElement>(null)
  const [open, setOpen] = useState(false)
  const layout = useMemo(() => createGraphLayout(artifact), [artifact])
  const { x, y, width, height } = graphBounds(layout.nodes)
  const counts = `${layout.nodes.size} 个空间 · ${layout.edges.length} 条关系`

  function showGraph() {
    modal.current?.showModal()
    setOpen(true)
  }

  function restoreFocus() {
    setOpen(false)
    opener.current?.focus({ preventScroll: true })
  }

  return (
    <section className="topology-artifact" aria-label="模拟空间拓扑成果">
      <header><h3>空间拓扑图谱</h3><span>Mock · {counts}</span></header>
      <div className="topology-card">
        <svg className="topology-thumbnail" viewBox={`${x} ${y} ${width} ${height}`} role="img" aria-label={`空间关系预览，${counts}`}>
          <TopologyScene layout={layout} compact />
        </svg>
        <button ref={opener} type="button" aria-haspopup="dialog" onClick={showGraph}>
          <ExecutionIcon name="Network" />查看空间拓扑图谱
        </button>
      </div>
      <dialog ref={modal} className="topology-dialog" aria-labelledby={title} onClose={restoreFocus}>
        <div className="topology-heading"><h3 id={title}>空间拓扑图谱</h3><span>Mock · {counts}</span></div>
        <button type="button" className="topology-close" autoFocus aria-label="关闭空间拓扑图谱" onClick={() => modal.current?.close()}>
          <ExecutionIcon name="X" />
        </button>
        {open && <TopologyGraph artifact={artifact} />}
        <ul className="topology-legend" aria-label="功能分区">
          {Object.values(topologyZones).map(zone => <li key={zone.label}><span style={{ backgroundColor: zone.color }} />{zone.label}</li>)}
        </ul>
      </dialog>
    </section>
  )
}
