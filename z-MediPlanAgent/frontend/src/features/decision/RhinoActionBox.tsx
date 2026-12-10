import { useLayoutEffect, useRef } from 'react'
import { Icon } from '../../components/ComposerIcon'
import type { DecisionAnswer, SiteSelectionAction } from './decision-types'
import { siteConfirmation } from './site-boundaries'
import type { BoundaryGeometry, BoundaryKind, SiteBoundaries } from './site-boundaries'

const boundaries = [
  { kind: 'redline', title: '用地红线', name: '红线' },
  { kind: 'setback', title: '建筑退线', name: '退线' },
] as const

const statusLabels = {
  unselected: '未选择', selecting: '选择中', confirmed: '已确认', invalid: '无效', stale: '待重选',
}

const areaFormat = new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 1 })
const formatArea = (geometry?: BoundaryGeometry) => geometry?.closed ? `${areaFormat.format(geometry.area)} ㎡` : ''

function BoundaryPreview({ redline, setback, variant }: {
  redline?: BoundaryGeometry
  setback?: BoundaryGeometry
  variant: BoundaryKind | 'combined'
}) {
  return (
    <svg className="site-preview" viewBox="-10 -9 100 88" aria-hidden="true">
      {!redline && variant !== 'setback' &&
        <rect className="site-placeholder" x="5" y="5" width="70" height="60" />}
      {!setback && variant !== 'redline' &&
        <rect className="site-placeholder" x="14" y="14" width="52" height="42" />}
      {([['redline', redline], ['setback', setback]] as const).map(([kind, geometry]) => {
        if (!geometry) return null
        const Shape = geometry.closed ? 'polygon' : 'polyline'
        return <Shape key={kind} className={`site-outline site-outline--${kind}`}
          data-open={!geometry.closed || undefined} data-overlay={variant === 'combined' || undefined}
          points={geometry.points.map(point => point.join(',')).join(' ')} />
      })}
    </svg>
  )
}

export function RhinoActionBox({ site, busy, onSelection, onAnswer }: {
  site: SiteBoundaries
  busy: boolean
  onSelection: (action: SiteSelectionAction) => void
  onAnswer: (answer: DecisionAnswer) => void
}) {
  const root = useRef<HTMLDivElement>(null)
  const previous = useRef(site.selection)
  const confirmation = siteConfirmation(site)
  const redline = site.redline.status === 'confirmed' ? site.redline.geometry : undefined
  const setback = site.setback.status === 'confirmed' ? site.setback.geometry : undefined
  const picking = site.selection

  useLayoutEffect(() => {
    if (previous.current === picking) return
    const before = previous.current
    previous.current = picking
    const selector = picking ? '[data-site-preview-pick]' : `[data-site-select="${before?.target}"]`
    root.current?.querySelector<HTMLButtonElement>(selector)?.focus()
  }, [picking])

  return (
    <div className="site-box" ref={root} aria-label="场地条件选择">
      <div className="site-grid">
        {boundaries.map(({ kind, title, name }) => {
          const boundary = site[kind]
          const status = picking?.target === kind ? 'selecting' : boundary.status
          const geometry = 'geometry' in boundary ? boundary.geometry : undefined
          const reselect = boundary.status === 'confirmed' || boundary.status === 'invalid'
          const locked = busy || Boolean(picking) || (kind === 'setback' && !redline)
          const notice = site.notice?.target === kind ? site.notice : undefined
          const feedback = notice?.status === 'failed' ? '选择失败' : notice?.status === 'cancelled' ? '已取消' : undefined
          const label = status === 'confirmed' ? formatArea(geometry) : statusLabels[status]
          return (
            <section className="site-tile" key={kind} aria-label={title}>
              <button type="button" className="site-frame" data-site-select={kind} disabled={locked}
                aria-label={`${reselect ? '重选' : '选择'}${name}`}
                aria-describedby={`site-value-${kind}`}
                title={notice?.message ?? `${reselect ? '重选' : '选择'}${name}`}
                onClick={() => onSelection({ type: 'select', target: kind })}>
                <BoundaryPreview variant={kind} redline={kind === 'redline' ? geometry : undefined}
                  setback={kind === 'setback' ? geometry : undefined} />
                <span id={`site-value-${kind}`} className="site-value" data-state={status} data-kind={kind}>
                  {feedback && status !== 'confirmed' ? feedback : status === 'unselected' ? (
                    <><span className="site-sr-only">{label}</span>{!locked && <Icon name="add" />}</>
                  ) : label}
                </span>
              </button>
              <h3>{title}</h3>
              {notice && <span className="site-sr-only"
                role={notice.status === 'cancelled' ? 'status' : 'alert'}>{notice.message}</span>}
            </section>
          )
        })}
        <section className="site-tile" aria-label="组合结果">
          <div className="site-frame">
            <BoundaryPreview variant="combined" redline={picking?.target === 'redline' ? undefined : redline}
              setback={confirmation ? setback : undefined} />
            {confirmation && <span className="site-value" data-state="confirmed" data-kind="setback">
              <span className="site-sr-only">可建面积 </span>{formatArea(setback)}
            </span>}
          </div>
          <h3>组合结果</h3>
        </section>
      </div>
      {picking && <div className="site-simulation">
        <div className="decision-picker" role="group" aria-label="Rhino 模拟选择">
          {([
            ['confirmed', '选取示例边界'], ['invalid', '模拟无效边界'], ['failed', '模拟读取失败'],
            ['expired', '模拟过期选择'], ['cancelled', '取消选择'],
          ] as const).map(([outcome, label]) => (
            <button key={outcome} type="button" data-site-preview-pick={outcome === 'confirmed' || undefined}
              onClick={() => onSelection({ type: 'result', attemptId: picking.attemptId, outcome })}>{label}</button>
          ))}
        </div>
      </div>}
      <footer className="site-footer decision-actions">
        <button type="button" className="decision-primary" disabled={!confirmation} aria-disabled={busy || undefined}
          onClick={() => {
            if (confirmation && !busy) onAnswer({ kind: 'rhino-action', action: 'site-boundaries', ...confirmation })
          }}>确认并继续 <Icon name="next" /></button>
      </footer>
    </div>
  )
}
