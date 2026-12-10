import type { DecisionRequest, SiteSelectionAction } from '../features/decision/decision-types'
import type { BoundaryGeometry, BoundaryResult, SiteBoundaries, SitePoint } from '../features/decision/site-boundaries'

export const siteBoundaryRequest = {
  id: 'site-boundaries', taskId: 'site-constraints', agentId: 'invoke-topology-1',
  kind: 'rhino-action', action: 'site-boundaries', question: '请确认项目的场地边界',
} satisfies DecisionRequest

type Outcome = Extract<SiteSelectionAction, { type: 'result' }>['outcome']

export function mockBoundaryResult(site: SiteBoundaries, outcome: Outcome): BoundaryResult | undefined {
  const selection = site.selection
  if (!selection) return
  const name = selection.target === 'redline' ? '红线' : '退线'
  switch (outcome) {
    case 'cancelled':
      return { ...selection, status: 'cancelled', message: `已取消${name}选择，可重新操作。` }
    case 'failed':
      return { ...selection, status: 'failed', message: `模拟 Rhino 未能读取${name}，请重试。` }
    case 'expired':
      return { ...selection, status: 'failed', message: `这次模拟${name}选择已过期，请重试。` }
    case 'invalid':
      return { ...selection, status: 'invalid', message: `所选${name}未闭合，请重新选择。`,
        geometry: { id: selection.attemptId, area: 0, closed: false, points: [[4, 4], [70, 4], [68, 46], [18, 59]] } }
    case 'confirmed': {
      const redline = site.redline.status === 'confirmed' ? site.redline.geometry : undefined
      const firstSite = redline?.id.includes('80x70')
      const [width, height] = selection.target === 'redline'
        ? firstSite ? [75, 75] : [80, 70]
        : firstSite ? [70, 60] : [65, 65]
      const x = selection.target === 'redline' ? 0 : 5
      const y = x
      const points: SitePoint[] = [[x, y], [x + width, y], [x + width, y + height], [x, y + height]]
      const geometry: BoundaryGeometry = {
        id: `${selection.attemptId}-${width}x${height}`, points, area: width * height, closed: true,
      }
      return { ...selection, status: 'confirmed', geometry, redlineId: redline?.id }
    }
  }
}
