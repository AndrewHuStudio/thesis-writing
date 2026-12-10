import { useId, useMemo, useRef, useState } from 'react'
import { ExecutionIcon } from '../../execution/ExecutionIcon'
import { createGraphLayout, graphBounds } from './graph-layout'
import { TopologyGraph } from './TopologyGraph'
import { TopologyScene } from './TopologyScene'
import { adaptTopology } from './topology-adapter.ts'
import type { TopologyArtifact, TopologyView } from './topology-types'
import { useGraphScale } from './use-graph-scale'
import './topology.css'

export function TopologyCard({ artifact }: { artifact: TopologyArtifact }) {
  const result = useMemo(() => {
    try {
      return { view: adaptTopology(artifact.value) }
    } catch (error) {
      return { error: error instanceof Error ? error.message : '空间拓扑无法展示。' }
    }
  }, [artifact])
  if (!result.view) return <p role="status">{result.error}</p>
  return <TopologyPreview view={result.view} mock={artifact.mock} />
}

function TopologyPreview({ view, mock }: { view: TopologyView; mock?: true }) {
  const title = useId()
  const modal = useRef<HTMLDialogElement>(null)
  const opener = useRef<HTMLButtonElement>(null)
  const [open, setOpen] = useState(false)
  const layout = useMemo(() => createGraphLayout(view), [view])
  const { x, y, width, height } = graphBounds(layout.nodes)
  const { ref, scale } = useGraphScale(width, height)
  const counts = `${view.nodes.length} 个空间 · ${view.edges.length} 条关系`
  const metadata = mock ? `Mock · ${counts}` : counts

  function showGraph() {
    modal.current?.showModal()
    setOpen(true)
  }

  function restoreFocus() {
    setOpen(false)
    opener.current?.focus({ preventScroll: true })
  }

  return (
    <section className="topology-artifact" aria-label={mock ? '模拟空间拓扑成果' : '空间拓扑成果'}>
      <header><h3>空间拓扑图谱</h3><span>{metadata}</span></header>
      <div className="topology-card">
        <svg ref={ref} className="topology-thumbnail" viewBox={`${x} ${y} ${width} ${height}`} role="img" aria-label={`空间关系预览，${counts}`}>
          <TopologyScene layout={layout} scale={scale} compact />
        </svg>
        <button ref={opener} type="button" aria-haspopup="dialog" onClick={showGraph}>
          <ExecutionIcon name="Network" />查看空间拓扑图谱
        </button>
      </div>
      <dialog ref={modal} className="topology-dialog" aria-labelledby={title} onClose={restoreFocus}>
        <div className="topology-heading"><h3 id={title}>空间拓扑图谱</h3><span>{metadata}</span></div>
        <button type="button" className="topology-close" autoFocus aria-label="关闭空间拓扑图谱" onClick={() => modal.current?.close()}>
          <ExecutionIcon name="X" />
        </button>
        {open && <TopologyGraph view={view} />}
      </dialog>
    </section>
  )
}
