import { useEffect, useState } from 'react'
import type { Bounds, Flow, Layer, ReviewScene, ViewMode } from '../../../contracts/review'
import type { Change, Run } from '../../../contracts/reviewProcess'
import { zoneVisual } from '../topology/topology-taxonomy'
import { extent, flows, heatColors, heatLabels, padded, Plan, zoom } from './Plan'
import { Inspector, Stats, type Stage } from './Inspector'
import './process.css'

const stages: Stage[] = ['生成', '审查', '调整', '复验']
const modes = { split: '并排', overlay: '叠加', before: '原案', after: '改案' } as const
const layers = { plan: '平面', zone: '分区', heat: '热力' } as const

function buttons<T extends string>(choices: Record<T, string>, value: T, choose: (v: T) => void) {
  return <div className="rw-toggle">{(Object.keys(choices) as T[]).map(k =>
    <button key={k} aria-pressed={value === k} onClick={() => choose(k)}>{choices[k]}</button>)}</div>
}

function assemble(run: Run, step: number): ReviewScene {
  const { before } = run.pair
  const built = new Set(run.steps.slice(0, step + 1).flatMap(s => s.rooms))
  const parts = new Set(before.rooms.map(r => r.id))
  return { ...before, rooms: before.rooms.filter(r => built.has(r.id)),
    openings: before.openings.filter(d => d.spaces.every(k => !parts.has(k) || built.has(k))),
    windows: before.windows.filter(w => built.has(w.roomId)), routes: [] }
}

// IDs can be renumbered between reviews. Follow the same tasks, including each clean delivery.
function matching(before: ReviewScene, view: ReviewScene, changes: Change[]) {
  const ids = new Set(changes.flatMap(q => q.evidence.routeIds))
  const tasks = before.routes.filter(r => ids.has(r.id))
  return view.routes.filter(r => tasks.some(t => t.role === r.role && t.target === r.target)).map(r => r.id)
}

function Explorer({ run }: { run: Run }) {
  const { before, after, comparison } = run.pair
  const [stage, setStage] = useState<Stage>('复验')
  const [step, setStep] = useState(0)
  const [playing, play] = useState(false)
  const [box, setBox] = useState<Bounds>()
  const [layer, setLayer] = useState<Layer>('plan')
  const [mode, setMode] = useState<ViewMode>('split')
  const [active, setActive] = useState<Flow[]>([])
  const [priority, setPriority] = useState(true)
  const [focus, setFocus] = useState<Change>()
  const [room, pick] = useState<string>()
  const [edit, select] = useState<string[]>()
  const fit = padded(extent([before, after].flatMap(s => s.rooms.flatMap(r => r.points))), 3)
  const bounds = box ?? fit
  const generating = stage === '生成'
  const changes = focus ? [focus] : run.requests
  const issues = before.issues.filter(i => changes.some(q => q.evidence.finding === i.id))
  const ids = (v: ReviewScene) => priority ? matching(before, v, changes) : undefined
  const roles = (Object.keys(flows) as Flow[]).filter(k => before.flows[k])
  const shown = generating ? [assemble(run, step)] : mode === 'split' ? [before, after] :
    [mode === 'before' ? before : after]
  const highlight = edit ?? (stage === '调整' ? [...comparison.rooms.added, ...comparison.rooms.changed] : undefined)

  function clear() {
    setBox(undefined)
    setFocus(undefined)
    select(undefined)
    pick(undefined)
  }
  function go(next: Stage, auto = false) {
    play(auto && next !== '复验')
    setStage(next)
    setStep(0)
    setMode(next === '复验' ? 'split' : next === '调整' ? 'overlay' : 'before')
    setLayer(next === '生成' ? 'zone' : 'plan')
    setPriority(next === '审查' || next === '复验')
    setActive([])
    clear()
  }
  useEffect(() => {
    if (!playing) return
    const timer = window.setTimeout(() => {
      if (stage === '生成' && step + 1 < run.steps.length) setStep(step + 1)
      else go(stages[stages.indexOf(stage) + 1], true)
    }, stage === '生成' ? 950 : 4200)
    return () => window.clearTimeout(timer)
  }, [playing, stage, step, run])

  function locate(q: Change) {
    play(false)
    clear()
    setLayer('plan')
    setPriority(true)
    setActive([])
    setFocus(q)
    const spaces = [before, after].flatMap(v => v.rooms.filter(r =>
      [...q.evidence.roomIds, q.evidence.targets[0]].includes(r.id)).flatMap(r => r.points))
    setBox(padded(extent([...spaces, ...q.evidence.geometry.flatMap(g => g.points)]), 5))
  }
  function showEdit(keys: string[]) {
    play(false)
    clear()
    select(keys)
    setPriority(false)
    setActive([])
    setBox(padded(extent([before, after].flatMap(v =>
      v.rooms.filter(r => keys.includes(r.id)).flatMap(r => r.points))), 4))
  }
  function filter(list: Flow[], important = false) {
    play(false)
    clear()
    setPriority(important)
    setActive(list)
  }
  return <>
    <nav className="rp-stages" aria-label="设计过程">
      {stages.map((s,i) => <button key={s} aria-pressed={stage === s} onClick={() => go(s)}>
        <span>0{i+1}</span>{s}</button>)}
      <button className="rp-play" onClick={() => playing ? play(false) : go('生成', true)}>
        {playing ? 'Ⅱ 暂停' : '▷ 播放全过程'}</button>
    </nav>
    <Stats run={run} stage={stage} />
    <section className="rw-body">
      <div className="rw-desk">
        <div className="rw-tools">
          {buttons(layers, layer, k => { filter([]); setLayer(k) })}
          {(stage === '调整' || stage === '复验') &&
            buttons(modes, mode, k => { play(false); setMode(k) })}
          <div className="rw-nav">
            <button aria-label="缩小" onClick={() => setBox(zoom(bounds, 1.35))}>−</button>
            <button aria-label="放大" onClick={() => setBox(zoom(bounds, .74))}>＋</button>
            <button onClick={clear}>全图</button>
          </div>
        </div>
        {generating ? <div className="rp-range">
          <label htmlFor="sequence">组团拼接　{step+1} / {run.steps.length}</label>
          <input id="sequence" type="range" min={0} max={run.steps.length-1} value={step}
            onChange={e => { play(false); clear(); setStep(+e.target.value) }} />
        </div> : <div className="rw-flow">
          <button aria-pressed={priority} onClick={() => filter([], true)}>审查路径</button>
          {roles.map(k => <button key={k} aria-pressed={active.includes(k)} onClick={() =>
            filter(active.includes(k) ? active.filter(a => a !== k) : [...active, k])}>
            <i style={{ background: flows[k][1] }} />{flows[k][0]}</button>)}
          <button onClick={() => filter([])}>隐藏流线</button>
        </div>}
        <div className="rw-boards">
          {shown.map(v => {
            const original = generating || v === before
            const issue = priority && focus && original ? issues[0] : undefined
            const count = ids(v)?.length ?? v.routes.filter(r => active.includes(r.role)).length
            return <section key={v.sceneId} data-version={original ? 'before' : 'after'}>
              <div><b>{generating ? '首层拼接' : original ? '原案' : mode === 'overlay' ? '改案叠加原案' : '改案'}</b>
                <span>{generating ? v.rooms.length + ' 个空间' : mode === 'overlay' ? '赭色虚线为原案' :
                  count ? count + ' 条路径' : v.rooms.length + ' 个空间'}</span></div>
              <Plan scene={v} ghost={mode === 'overlay' ? before : undefined} ghostIds={ids(before)}
                layer={layer} active={active} bounds={bounds} onBounds={b => { play(false); setBox(b) }}
                routeIds={ids(v)} issue={issue} marks={priority && original ? issues : undefined}
                room={room} highlight={room ? undefined : focus ? focus.evidence.targets : highlight}
                onPick={key => { play(false); pick(key) }} />
            </section>
          })}
        </div>
        <div className="rw-legend">
          {layer === 'zone' && [...new Set(shown.flatMap(v => v.rooms.map(r => r.zone)))].sort().map(z =>
            <span key={z}><i style={{ background: zoneVisual(z).color }} />{zoneVisual(z).label}</span>)}
          {layer === 'heat' && <>{heatLabels.map((label, i) =>
            <span key={label}><i style={{ background: heatColors[i] }} />{label}</span>)}
            六类主路径经过次数，同一路径每空间计一次。</>}
          {layer === 'plan' && (priority ?
            <><span><i style={{ background: '#d03e1d' }} />原案冲突段或交点</span>
              {(['staff','logistics','waste'] as Flow[]).filter(k =>
                before.routes.some(r => r.role === k && ids(before)?.includes(r.id))).map(k =>
                <span key={k}><i style={{ background: flows[k][1] }} />{flows[k][0]}</span>)}</> :
            stage === '调整' && <span>橙色标出调整范围</span>)}
          <span>拖动平移，点击空间查看详情</span>
        </div>
      </div>
      <Inspector run={run} stage={stage} step={step} room={room} focus={focus}
        clear={clear} locate={locate} showEdit={showEdit} setStep={i => { play(false); clear(); setStep(i) }} />
    </section>
    <footer>Layout18 · {run.key}　/　按归档位姿重建首层，自动改案并独立复验。仅计算建筑外门以内的路径，接触按几何交点或共线判定。医疗工艺、实际人流与合规性待核查。</footer>
  </>
}

export function Process({ cases }: { cases: Run[] }) {
  const [index, choose] = useState(0)
  return <main className="rw rp">
    <header>
      <div><span className="rw-brand">MediPlan</span><span className="rw-crumb">　/　首层流线审查</span>
        <h1>医护穿候诊与洁污交叉</h1></div>
      <div className="rw-toggle rp-cases" aria-label="平面样本">{cases.map((r,i) =>
        <button key={r.key} aria-pressed={i===index} onClick={() => choose(i)}>{r.name}</button>)}</div>
    </header>
    <Explorer key={cases[index].key} run={cases[index]} />
  </main>
}
