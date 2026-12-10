export type BoundaryKind = 'redline' | 'setback'
export type SitePoint = readonly [number, number]

export type BoundaryGeometry = {
  id: string
  points: readonly SitePoint[]
  area: number
  closed: boolean
}

type ConfirmedBoundary = { status: 'confirmed'; geometry: BoundaryGeometry }
type Boundary =
  | { status: 'unselected' | 'stale' }
  | { status: 'invalid'; geometry?: BoundaryGeometry }
  | ConfirmedBoundary

export type SiteSelection = { target: BoundaryKind; attemptId: string }
export type BoundaryResult = SiteSelection & (
  | { status: 'confirmed'; geometry: BoundaryGeometry; redlineId?: string }
  | { status: 'invalid' | 'failed' | 'cancelled'; message: string; geometry?: BoundaryGeometry }
)

export type SiteBoundaries = {
  redline: Boundary
  setback: Boundary
  selection?: SiteSelection
  notice?: { target: BoundaryKind; status: Exclude<BoundaryResult['status'], 'confirmed'>; message: string }
}

export const emptySite: SiteBoundaries = { redline: { status: 'unselected' }, setback: { status: 'unselected' } }

export function siteConfirmation(site: SiteBoundaries) {
  if (site.selection || site.redline.status !== 'confirmed' || site.setback.status !== 'confirmed') return
  return { redlineId: site.redline.geometry.id, setbackId: site.setback.geometry.id }
}

export function selectBoundary(site: SiteBoundaries, selection: SiteSelection): SiteBoundaries {
  if (site.selection || (selection.target === 'setback' && site.redline.status !== 'confirmed')) return site
  return { ...site, selection, notice: undefined }
}

export function acceptBoundaryResult(site: SiteBoundaries, result: BoundaryResult): SiteBoundaries {
  const { target, attemptId } = result
  if (site.selection?.attemptId !== attemptId || site.selection.target !== target) return site
  if (result.status === 'cancelled' || result.status === 'failed') {
    return { ...site, selection: undefined, notice: { target, status: result.status, message: result.message } }
  }
  const matchedRedline = target !== 'setback' ||
    (result.status === 'confirmed' && site.redline.status === 'confirmed' &&
      result.redlineId === site.redline.geometry.id && result.geometry.area <= site.redline.geometry.area)
  const geometry = result.geometry
  const usable = result.status === 'confirmed' && matchedRedline && geometry?.closed &&
    Number.isFinite(geometry.area) && geometry.area > 0 && geometry.points.length >= 3 &&
    geometry.points.every(point => point.every(Number.isFinite))
  const boundary: Boundary = usable ? { status: 'confirmed', geometry } : { status: 'invalid', geometry }
  const setback: Boundary = target === 'redline' && site.setback.status !== 'unselected'
    ? { status: 'stale' } : site.setback
  return {
    ...site, setback, [target]: boundary, selection: undefined,
    notice: usable ? undefined : {
      target, status: 'invalid', message: result.status === 'invalid' ? result.message : '边界校验未通过，请重新选择。',
    },
  }
}
