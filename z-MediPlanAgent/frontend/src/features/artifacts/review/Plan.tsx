import { useRef } from 'react'
import type { Bounds, Finding, Flow, Layer, ReviewScene, XY } from '../../../contracts/review'
import { zoneVisual } from '../topology/topology-taxonomy'

export const flows: Record<Flow, [string, string]> = {
  patient: ['门诊患者', '#087568'], staff: ['医护', '#285eb1'], logistics: ['净物流', '#42821f'],
  waste: ['污物', '#a23d80'], emergency: ['急诊', '#cf3e2c'], inpatient: ['住院', '#926122'],
  upper: ['上楼', '#6951ac'], family: ['家庭服务', '#ad5924'], diagnosis: ['医技', '#407995'],
  main_counter: ['集中柜台对照', '#68504b'],
}
export const heatColors = ['#f4f5f5', '#dce9ed', '#a7d3d4', '#f6cf85', '#ef905c', '#b83c28']
export const heatLabels = ['0', '1–4', '5–9', '10–19', '20–49', '≥50']

export function extent(points: XY[]): Bounds {
  const x = points.map(p => p[0]), y = points.map(p => p[1])
  return [Math.min(...x), Math.min(...y), Math.max(...x), Math.max(...y)]
}

export function padded([x, y, u, v]: Bounds, pad: number): Bounds {
  return [x - pad, y - pad, u + pad, v + pad]
}

export function zoom([x, y, u, v]: Bounds, ratio: number): Bounds {
  if (Math.max(u - x, v - y) * ratio < 6 || Math.max(u - x, v - y) * ratio > 500) return [x, y, u, v]
  const dx = (u - x) * (ratio - 1) / 2, dy = (v - y) * (ratio - 1) / 2
  return [x - dx, y - dy, u + dx, v + dy]
}

type Props = {
  routeIds?: string[]; highlight?: string[]; ghostIds?: string[]; marks?: Finding[]
  scene: ReviewScene; ghost?: ReviewScene; layer: Layer; active: Flow[]; bounds: Bounds
  onBounds: (box: Bounds) => void; issue?: Finding; room?: string; onPick: (id: string) => void
}

const points = (path: XY[]) => path.join(' ')

export function Plan({ scene, ghost, layer, active, bounds, onBounds, issue, room, onPick, routeIds, highlight,
  ghostIds, marks }: Props) {
  const drag = useRef<{ x: number; y: number; start: Bounds; moved: boolean } | null>(null)
  const [x, y, u, v] = bounds
  const scale = Math.max(u - x, v - y) / 125
  const selection = issue?.roomIds ?? (room ? [room] : [])
  const ids = routeIds ?? issue?.routeIds
  const selected = scene.routes.filter(r => ids ? ids.includes(r.id) : active.includes(r.role))
  return <svg className="rw-plan" role="img" aria-label={'方案 ' + scene.candidate + ' 平面'}
    viewBox={[x, -v, u - x, v - y].join(' ')}
    onPointerDown={e => {
      if (e.button === 0) drag.current = { x: e.clientX, y: e.clientY, start: bounds, moved: false }
    }}
    onPointerMove={e => {
      const p = drag.current
      if (!p || !e.buttons) return
      const dx = e.clientX - p.x, dy = e.clientY - p.y
      if (!p.moved && Math.hypot(dx, dy) < 4) return
      p.moved = true
      e.currentTarget.setPointerCapture(e.pointerId)
      const k = e.currentTarget.getScreenCTM()?.a ?? 1
      onBounds(p.start.map((a, i) => a + (i % 2 ? dy : -dx) / k) as Bounds)
    }}
    onPointerCancel={() => { drag.current = null }}>
    <g transform="scale(1,-1)" strokeLinejoin="round" strokeLinecap="round">
      {scene.rooms.map(r => {
        const sel = selection.includes(r.id) || highlight?.includes(r.id)
        const shade = layer === 'zone' ? zoneVisual(r.zone).color :
          layer === 'heat' ? heatColors[[1,5,10,20,50].filter(n => r.heat >= n).length] :
          r.zone === 'Z14' ? '#e4ebe9' : '#f7f9f8'
        return <polygon key={r.id} data-room={r.id} points={points(r.points)} fill={sel ? '#ffe1ae' : shade}
          fillOpacity={sel ? 1 : layer === 'zone' ? .65 : 1} stroke={sel ? '#c05c19' : '#778c8a'}
          strokeWidth={sel ? .5 : .16} onClick={() => { if (!drag.current?.moved) onPick(r.id) }}>
          <title>{r.name} · {r.heat} 条路径</title>
        </polygon>
      })}
      <g pointerEvents="none" fill="none">
        {scene.openings.map(d => <polyline key={d.id} points={points(d.points)} strokeWidth=".32"
          stroke={d.kind === 'window' ? '#456da6' : '#fff'} />)}
        {scene.windows.map((w, i) => <polyline key={i} points={points(w.points)} stroke="#23788a" strokeWidth=".32" />)}
        {ghost && <g stroke="#b65936" opacity=".7" strokeDasharray="1 .7" strokeWidth=".22">
          {ghost.rooms.map(r => <polygon key={r.id} points={points(r.points)} />)}
          {ghost.routes.filter(r => ghostIds ? ghostIds.includes(r.id) : active.includes(r.role) && !issue).map(r =>
            <polyline key={r.id} points={points(r.points)} strokeWidth=".45" />)}
        </g>}
        {selected.map(r => <polyline key={r.id} data-route={r.id} data-role={r.role} points={points(r.points)}
          stroke={flows[r.role][1]} strokeWidth={Math.max(.12, scale * .56)} opacity={selected.length > 8 ? .55 : .92} />)}
        {selected.map(r => {
          const [a, b] = r.role === 'waste' ? r.points.at(-1)! : r.points[0]
          return <circle key={r.id} data-terminal={r.id} cx={a} cy={b} r={scale * .92} fill={flows[r.role][1]} />
        })}
        {(issue?.geometry ?? marks?.flatMap(m => m.geometry))?.map((g, i) => g.type === 'Point'
          ? <circle key={i} cx={g.points[0][0]} cy={g.points[0][1]} r={scale*1.7} stroke="#d03e1d" strokeWidth={scale*.65} fill="white" />
          : <polyline key={i} points={points(g.points)} stroke="#d03e1d" strokeWidth={scale*1.05} />)}
      </g>
    </g>
    {!ghost && scene.rooms.map(r => {
      const [a, b, c, d] = extent(r.points)
      const compact = r.name.replace(r.group, '').replace('诊室接入廊', '接入廊')
      const label = scale < .34 && compact.length <= 5 && compact.length * scale * 3 < c-a
        ? compact : r.kind === 'hall' ? r.group : r.kind === 'lobby' ? '大厅' : ''
      if (!label || c - a < scale * 5 || d - b < scale * 4) return null
      return <text key={r.id} x={(a+c)/2} y={-(d+b)/2} fill="#193c38" stroke="#fff" strokeWidth={scale}
        paintOrder="stroke" fontSize={2.85*scale} fontWeight="600" textAnchor="middle"
        dominantBaseline="middle" pointerEvents="none">{label}</text>
    })}
  </svg>
}
