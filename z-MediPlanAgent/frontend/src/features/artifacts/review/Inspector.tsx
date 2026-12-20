import type { ReviewScene } from '../../../contracts/review'
import type { Change, Run, Trial } from '../../../contracts/reviewProcess'

export type Stage = '生成' | '审查' | '调整' | '复验'
const parts: Record<string, string> = { entry: '门诊入口', family: '家庭服务', central: '综合服务',
  east: '住院联系与检验', west: '医技与转运' }
const label = (v: ReviewScene, key: string) => v.rooms.find(r => r.id === key)?.name ?? key
const percent = (n: number) => (n * 100).toFixed(2) + '%'
const n2 = (n: number) => n.toFixed(2)

export function Stats({ run, stage }: {run: Run; stage: Stage}) {
  const [a,b] = [run.pair.before.metrics, run.pair.after.metrics]
  const pair = stage === '调整' || stage === '复验'
  const rows = [
    ['医护穿候诊 · 条', a.staff_wait, b.staff_wait],
    ['洁污接触 · 污物路径数', a.clean_pairs, b.clean_pairs],
    ['患者室内平均往返 · m', n2(run.flows[0].patient!.meanM), n2(run.flows[1].patient!.meanM)],
    ['医患共线 · m', n2(a.staff_overlap), n2(b.staff_overlap)],
    ['交通面积占比', percent(a.share), percent(b.share)],
  ]
  return <section className="rw-stats">{rows.map(([title, x, y],i) =>
    <div key={title}><span>{title}</span>
      <div><b>{x}</b>{pair && <> <span>→</span> <strong className={parseFloat(String(y)) > parseFloat(String(x))
        ? 'rp-cost' : y === x ? 'rp-same' : ''}>{y}</strong></>}</div>
      {!pair && i===0 && <small>原案完整拼接后测得</small>}
    </div>)}</section>
}

function trialText(t: Trial, run: Run) {
  if (t.issues.includes('outside_buildable')) return '外扩越过可建范围，停止评估。'
  if (t.issues.length) return t.issues[0].replace('outside range', '调整后面积越界，实测值为')
  if (!t.objectives) return '未取得完整复核。'
  const blind = t.objectives.blind - run.pair.before.metrics.blind
  return (blind > 0 ? '缺少无遮挡外窗的诊室增加 ' + blind + ' 间。' : '') +
    (t.through ?? []).map(q => '前往' + label(run.pair.before,q.target) + '仍需穿候诊。').join('') +
    '医护穿候诊 ' + t.objectives.staff_wait + ' 条，洁污接触 ' + t.objectives.clean_pairs + ' 条。患者平均往返 ' +
    n2(t.patientM!) + ' m。'
}

function Requests({ run, focus, locate, checked }: {
  run: Run; focus?: Change; locate: (q: Change) => void; checked: boolean
}) {
  const {before,after} = run.pair
  return <>
    <h3>{checked ? '逐条复验' : 'Reviewer 修改要求'} <small>点击定位</small></h3>
    {run.requests.map((q,i) => {
      const ev = q.evidence
      const result = run.recheck.checks.find(c => c.issueId === q.issue_id)!
      const layout = q.suggested_agent === 'layout'
      const target = label(before,ev.targets[0])
      const oldTrip = before.routes.find(r => r.id === ev.routeIds[0])!
      const newTrip = after.routes.find(r => r.id === result.routeIds[0])!
      return <div key={q.issue_id} className="rp-request">
        <button aria-pressed={focus === q} onClick={() => locate(q)}>
          <small>{String(i+1).padStart(2,'0')}</small>
          <span>{target}<small>{layout ? 'Layout · 穿越' : 'Topology · 洁污接触于'}{label(before,ev.roomIds[0])}</small></span>
          <em>{checked ? result.status === 'resolved' ? '已消除' : '仍存在' : '定位'}</em>
        </button>
        {focus === q && <div className="rp-detail">
          <b>{layout ? 'Layout' : 'Topology'}</b>　{ev.request}
          <p>{ev.goal}</p>
          <p>{ev.routeIds.join(' · ')}<br/>{layout ? '医护' : '污物'}路径　{n2(oldTrip.indoorM)}
            {checked && ' → ' + n2(newTrip.indoorM)} m</p>
          <details><summary>路径经过的空间与门洞</summary>
            {ev.routeIds.map(id => {
              const t = before.routes.find(r => r.id === id)!
              const next = after.routes.find(r => r.role === t.role && r.target === t.target)!
              return <div key={id}><p>{id}　原案<br/>{t.roomIds.map(k => label(before,k)).join(' → ')}
                <br/>{t.doorIds.join(' · ')}</p>
                {checked && <p>{next.id}　改案<br/>{next.roomIds.map(k => label(after,k)).join(' → ')}
                  <br/>{next.doorIds.join(' · ')}</p>}</div>
            })}
          </details>
        </div>}
      </div>
    })}
  </>
}

function Adjustments({run, showEdit}: {run: Run; showEdit: (keys: string[]) => void}) {
  const {after} = run.pair
  return <>
    <h3>实体调整 <small>点击定位</small></h3>
    {run.edits.map(e => e.kind === 'access' ?
      <button className="rp-edit" key={e.hall} onClick={() => showEdit([e.aisle, e.hall, ...e.rooms])}>
        <b>Layout · {label(after,e.hall)}</b>
        <span>新增 {e.width} m 接入廊，移动诊室门洞。{e.junction > 0 && '诊廊边界再调整 ' + e.junction + ' m，打通接入口。'}</span>
      </button> :
      <button className="rp-edit" key={e.waste} onClick={() => showEdit([e.rail, ...e.order])}>
        <b>Topology · {label(after,e.rail)}</b>
        <span>调转后勤用房顺序，让{label(after,e.waste)}靠近外运门 {e.exit}。</span>
      </button>)}
    <h3>试排记录</h3>
    {run.trials.map(t => <div key={t.index} className="rp-trial">
      <b>第 {t.index} 次　{t.width} m 廊宽</b><em>{t.selected ? '选用' : '未选用'}</em>
      <p>{trialText(t,run)}</p>
    </div>)}
  </>
}

type Props = {
  run: Run; stage: Stage; step: number; room?: string; focus?: Change; clear: () => void
  setStep: (i: number) => void; locate: (q: Change) => void; showEdit: (ids: string[]) => void
}

export function Inspector({run, stage, step, room, focus, clear, locate, setStep, showEdit}: Props) {
  const {before,after} = run.pair
  const checked = stage === '复验'
  const selected = before.rooms.find(r => r.id === room) ?? after.rooms.find(r => r.id === room)
  return <aside key={stage} aria-label="过程记录">
    {selected && <div className="rp-selection"><b>{selected.name}</b>
      <button onClick={clear}>清除选择</button><p>{room}　·　{selected.group}</p>
      <p>经过的主路径　{before.rooms.find(r => r.id===room)?.heat ?? '新增空间'}
        {checked && ' → ' + (after.rooms.find(r => r.id===room)?.heat ?? '已移除')}</p></div>}
    {stage === '生成' ? <>
      <h3>组团拼接顺序</h3>
      <p>按归档生成位姿逐步展开最终平面。选择组团查看这一阶段已拼接的房间。</p>
      {run.steps.map((s,i) => <button className="rp-step" key={s.part} aria-pressed={i === step} onClick={() => setStep(i)}>
        <small>0{i+1}</small><span>{parts[s.part] ?? s.part}<small>{s.host ? '接入' + (parts[s.host] ?? s.host) : '首个组团'}</small></span>
        <em>{s.rooms.length} 空间</em></button>)}
      <p>拼接种子 {run.seed}　·　重建结果与归档方案指纹一致。</p>
    </> : stage === '调整' ? <Adjustments run={run} showEdit={showEdit}/> : <>
      <div className="rp-summary">
        <strong>{checked ? run.recheck.open ? '仍有 ' + run.recheck.open + ' 项待调整' : '两类路径冲突均已消除' :
          '原案发现 ' + run.requests.length + ' 项优先问题'}</strong>
        <p>{checked ? '原有 ' + before.routes.length + ' 条任务均已重算。按流线类型和目标空间匹配，新增问题 ' +
          run.recheck.new.length + ' 项。' : '医护穿候诊交给 Layout 调整接入廊，洁污接触交给 Topology 重排后勤用房。'}</p>
      </div>
      <Requests run={run} focus={focus} locate={locate} checked={checked} />
      {run.pending.length > 0 && checked && run.pending.map(q => <p key={q.issue_id}>
        待处理　{label(after,q.evidence.targets[0])}　{q.evidence.request}</p>)}
      {checked && <>
        <h3>其余检查</h3>
        <p>缺少无遮挡外窗的诊室　{before.metrics.blind} → {after.metrics.blind} 间<br/>
          污物穿公共区　{before.metrics.waste_public} → {after.metrics.waste_public} 条<br/>
          净物穿公共区　{before.metrics.supply} → {after.metrics.supply} 条</p>
        <details><summary>查看工具与版本回执</summary>
          {run.receipts.map((r,i) => <p key={i}>{r.agent}　{r.tool}　{r.key} v{r.revision}</p>)}
        </details>
      </>}
    </>}
  </aside>
}
