import { useEffect, useState } from 'react'
import exampleUrl from '../../../../../contracts/examples/review.json?url'
import { relatedIssues } from '../../../bridge/review'
import type { Bounds, Finding, Flow, Layer, ReviewPair, ReviewScene, ViewMode } from '../../../contracts/review'
import { zoneVisual } from '../topology/topology-taxonomy'
import { extent, flows, heatColors, heatLabels, padded, Plan, zoom } from './Plan'
import './review.css'

const modes = { split: '并排', overlay: '叠加', before: '初案', after: '改选' } as const
const layers = { plan: '平面', zone: '功能分区', heat: '路径热力' } as const
const metrics = [
  ['total', '患者室内平均往返', 'm'], ['urgent', '急诊室内最长转运', 'm'], ['staff_overlap', '医患共线路段', 'm'],
  ['staff_wait', '医护穿候诊', '条'], ['clean_pairs', '触及净物流的污物路径', '条'],
  ['blind', '缺少无遮挡外窗的诊室', '间'],
] as const

function indoor(view: ReviewScene, role: Flow, max = false) {
  const trips = view.routes.filter(r => r.role === role)
  if (!trips.length) return 0
  const lengths = trips.map(r => r.indoorM)
  return Number((max ? Math.max(...lengths) : lengths.reduce((a, b) => a+b) / lengths.length).toFixed(2))
}

function value(view: ReviewScene, key: keyof ReviewScene['metrics']) {
  return key === 'total' ? indoor(view, 'patient') : key === 'urgent' ? indoor(view, 'emergency', true) : view.metrics[key]
}

function Toggle<T extends string>({ labels, value, onChange }: {
  labels: Record<T, string>; value: T; onChange: (item: T) => void
}) {
  return <div className="rw-toggle">{(Object.keys(labels) as T[]).map(k =>
    <button key={k} aria-pressed={k === value} onClick={() => onChange(k)}>{labels[k]}</button>)}</div>
}

function roomName(view: ReviewScene, id: string) {
  return view.rooms.find(r => r.id === id)?.name ?? id
}

export function Comparison({ pair }: { pair: ReviewPair }) {
  const { before, after } = pair
  const [mode, setMode] = useState<ViewMode>('split')
  const [layer, setLayer] = useState<Layer>('plan')
  const [active, setActive] = useState<Flow[]>(['patient'])
  const [focus, setFocus] = useState<{ scene: ReviewScene; issue?: Finding; room?: string }>()
  const fit = padded(extent([before, after].flatMap(s => s.rooms.flatMap(r => r.points))), 4)
  const [viewport, setBounds] = useState<Bounds>()
  const bounds = viewport ?? fit
  const [tab, setTab] = useState<'issues' | 'metrics'>('issues')
  const current = focus?.scene ?? (mode === 'before' ? before : after)
  const visible = mode === 'split' ? [before, after] : [current]
  const issues = (focus?.room ? relatedIssues(current, [focus.room], []) : current.issues)
    .filter(i => !i.entryIds.length)
  const space = current.rooms.find(r => r.id === focus?.room)
  const names = (scene: ReviewScene) => scene === before ? '初案' : '改选'
  const keys = (Object.keys(flows) as Flow[]).filter(k => before.flows[k] || after.flows[k])

  function reset() {
    setBounds(undefined)
    setFocus(undefined)
  }
  function locate(issue: Finding) {
    setFocus({ scene: current, issue })
    setBounds(padded(issue.bounds, 9))
  }
  function switchLayer(next: Layer) {
    setLayer(next)
    setFocus(undefined)
    setActive([])
    setBounds(undefined)
  }

  return <main className="rw">
    <header>
      <div><span className="rw-brand">MediPlan</span><span className="rw-crumb"> /　方案审查　 /　首层</span>
        <h1>五科综合医院 · 方案对比</h1></div>
      <a href="?review=process" className="rw-brand">查看六案调整与复验 →</a>
      <Toggle labels={modes} value={mode} onChange={k => { setMode(k); reset() }} />
    </header>
    <section className="rw-stats">
      {metrics.slice(0, 5).map(([key, title, unit]) => {
        const delta = Number((value(after, key) - value(before, key)).toFixed(2))
        return <div key={key}><span>{title}</span>
          <div><b>{value(before, key)}</b> <span>→</span> <strong>{value(after, key)}</strong> {unit}</div>
          <small>{delta ? (delta < 0 ? '减少 ' : '增加 ') + Math.abs(delta) + ' ' + unit : '未变化'}</small>
        </div>
      })}
    </section>
    <section className="rw-body">
      <div className="rw-desk">
        <div className="rw-tools">
          <Toggle labels={layers} value={layer} onChange={switchLayer} />
          <div className="rw-nav">
            <button aria-label="缩小" onClick={() => setBounds(zoom(bounds, 1.35))}>−</button>
            <button aria-label="放大" onClick={() => setBounds(zoom(bounds, .74))}>＋</button>
            <button onClick={reset}>全图</button>
          </div>
        </div>
        <div className="rw-flow">
          {keys.map(k => <button key={k} aria-pressed={focus?.issue
            ? current.routes.some(r => r.role === k && focus.issue!.routeIds.includes(r.id)) : active.includes(k)} onClick={() => {
            if (focus?.issue) {
              reset()
              setActive([k])
            } else setActive(active.includes(k) ? active.filter(a => a !== k) : [...active, k])
          }}><i style={{ backgroundColor: flows[k][1] }} />{flows[k][0]}</button>)}
          <button onClick={() => { setActive([]); reset() }}>隐藏流线</button>
        </div>
        <div className="rw-boards">
          {visible.map(view => <section key={view.sceneId}>
            <div><b>{names(view)}　{String(view.candidate).padStart(2, '0')}</b>
              <span>{mode === 'overlay' ? '赭色虚线为初案' :
                active.length === 1 && view.flows[active[0]] && !focus?.issue ?
                  `${view.flows[active[0]]!.count} 条 · 均长 ${indoor(view, active[0])} m` :
                  view.rooms.length + ' 个空间'}</span></div>
            <Plan scene={view} ghost={mode === 'overlay' ? before : undefined} layer={layer}
              active={focus?.issue ? [] : active} bounds={bounds} onBounds={setBounds}
              issue={focus?.scene === view ? focus.issue : undefined} room={focus?.room}
              onPick={room => { setTab('issues'); setFocus({ scene: view, room }) }} />
          </section>)}
        </div>
        <div className="rw-legend">
          {layer === 'zone' && [...new Set(current.rooms.map(r => r.zone))].sort().map(z =>
            <span key={z}><i style={{ background: zoneVisual(z).color }} />{zoneVisual(z).label}</span>)}
          {layer === 'heat' && <>{heatLabels.map((label, i) =>
            <span key={label}><i style={{ background: heatColors[i] }} />{label}</span>)}
            六类主路径，每条在同一空间计一次，非实际人流。</>}
          {layer === 'plan' && <span>米制场地坐标　·　拖动平移，点击空间查看关联问题。路径至建筑外门为止。</span>}
        </div>
      </div>
      <aside>
        <Toggle labels={{ issues: '问题定位', metrics: '设计指标' }} value={tab} onChange={setTab} />
        {tab === 'issues' ? <>
          <div className="rw-context">
            <strong>{names(current)} · {space?.name ?? issues.length + ' 项提示'}</strong>
            {focus && <button onClick={reset}>清除选择</button>}
          </div>
          {space && <p>{space.id}　{space.heat} 条主路径经过</p>}
          {focus?.issue && <p className="rw-note">{focus.issue.suggestion}
            <br />调整环节　{focus.issue.owner === 'layout' ? '平面生成' : focus.issue.owner === 'topology' ? '空间拓扑' : '需求分析'}
            <br />{focus.issue.routeIds.slice(0, 3).join(' · ')}</p>}
          {!issues.length && <p>该空间没有关联提示。其余专项仍需核验。</p>}
          <div className="rw-list">{issues.map(i =>
            <button key={i.id} aria-pressed={focus?.issue?.id === i.id} onClick={() => locate(i)}>
              <small>{String(current.issues.indexOf(i) + 1).padStart(2, '0')}</small>
              <span>{i.title}<small>{i.entryIds.length ? i.entryIds.join(' / ') :
                i.roomIds.map(k => roomName(current, k)).slice(0, 2).join(' · ')}　{i.routeIds[0]}</small></span>
              <b>⌖</b>
            </button>)}</div>
        </> : <div className="rw-data">
          <h3>初案 → 改选</h3>
          {metrics.map(([k, label, unit]) => <p key={k}>{label}
            <b>{value(before, k)} → {value(after, k)} {unit}</b></p>)}
          <p>建筑占地<b>{before.footprintM2} → {after.footprintM2} m²</b></p>
          <h3>{names(current)} · 室内路径均长</h3>
          {keys.map(k => current.flows[k] && <p key={k}>{flows[k][0]}
            <b>{current.flows[k]!.count} 条　{indoor(current, k)} m</b></p>)}
          <p>未验证项目包括{current.unverified.join('、')}。</p>
        </div>}
      </aside>
    </section>
    <footer>Layout18　/　Medium　·　同一委托的两次试排　·　研究复核结果，未经专业合规审定</footer>
  </main>
}

export default function Review() {
  const [pair, setPair] = useState<ReviewPair>()
  const [error, setError] = useState(false)
  useEffect(() => {
    const controller = new AbortController()
    fetch(exampleUrl, { signal: controller.signal }).then(async response => {
      if (!response.ok) throw new Error('Missing review data')
      const value: ReviewPair = await response.json()
      if (value.schema !== 'mediplan.review/1' || value.before.briefId !== value.after.briefId ||
          JSON.stringify(value.before.frame) !== JSON.stringify(value.after.frame)) throw new Error('Incompatible scenes')
      setPair(value)
    }).catch(() => { if (!controller.signal.aborted) setError(true) })
    return () => controller.abort()
  }, [])
  if (!pair) return <p role="status">{error ? '无法读取同一场地的审查数据，请检查方案文件。' : '载入审查方案…'}</p>
  return <Comparison pair={pair} />
}
