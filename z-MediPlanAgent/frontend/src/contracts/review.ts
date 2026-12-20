import type { FunctionalZone } from '../features/artifacts/topology/topology-taxonomy'

export type XY = [number, number]
export type Bounds = [number, number, number, number]
export type Flow = 'patient' | 'staff' | 'logistics' | 'waste' | 'emergency' | 'inpatient'
  | 'main_counter' | 'upper' | 'family' | 'diagnosis'

export type Space = {
  id: string; kind: string; name: string; group: string; zone: FunctionalZone
  points: XY[]; heat: number; byRole: Partial<Record<Flow, number>>
}
export type Route = {
  id: string; role: Flow; target: string; stops: string[]; entryIds: string[]; roomIds: string[]
  doorIds: string[]; points: XY[]; fullPoints: XY[]; indoorM: number; totalM: number
}
export type Finding = {
  id: string; code: string; title: string; suggestion: string; severity: 'warning' | 'notice'
  owner: 'layout' | 'topology' | 'analyst'; roomIds: string[]; routeIds: string[]; entryIds: string[]
  bounds: Bounds; geometry: { type: 'Point' | 'LineString' | 'Polygon'; points: XY[] }[]
}
type SiteShape = { exterior: XY[]; holes: XY[][] }
type Metric = 'total' | 'urgent' | 'detour' | 'staff_wait' | 'staff_overlap' | 'waste_public'
  | 'clean_pairs' | 'supply' | 'blind' | 'straight' | 'share' | 'fissure' | 'service'
export type ReviewScene = {
  schema: 'mediplan.review/1'; sceneId: string; briefId: string; planId: string; candidate: number
  sources: Record<string, number>
  frame: { units: 'm'; space: 'siteXY'; level: 1; basis: { origin: XY; ccw_deg: number } | null
    boundary: SiteShape; buildable: SiteShape[] }
  rooms: Space[]; routes: Route[]; issues: Finding[]
  openings: { id: string; kind: string; spaces: string[]; points: XY[] }[]
  entries: { id: string; role: string; doorId: string; proposed: boolean; points: XY[] }[]
  windows: { roomId: string; points: XY[] }[]
  metrics: Record<Metric, number>; footprintM2: number
  flows: Partial<Record<Flow, { count: number; meanM: number; maxM: number }>>
  warnings: string[]; unverified: string[]
}
export type ReviewPair = {
  schema: ReviewScene['schema']; before: ReviewScene; after: ReviewScene
  comparison: { adopt: boolean; gains: Metric[]; losses: Metric[]; veto: string[]
    delta: Record<Metric, number>; reason: 'paired_review'
    rooms: { added: string[]; removed: string[]; changed: string[] } }
}

export type ViewMode = 'split' | 'overlay' | 'before' | 'after'
export type Layer = 'plan' | 'zone' | 'heat'
export type ReviewScope = {
  turnId: string; taskId: string; revision: number; sceneId: string
  documentId: string; redlineId: string; setbackId: string
}
export type ReviewEvent = ReviewScope & (
  | { type: 'review-snapshot'; scene: ReviewScene }
  | { type: 'review-visibility'; attemptId: string; layer: Layer; flows: Flow[]; overlayId?: string }
  | { type: 'review-focus'; attemptId: string; roomIds: string[]; routeIds: string[]; issueId?: string; bounds: Bounds }
  | { type: 'review-selection'; roomIds: string[]; routeIds: string[]; objectIds: string[] }
  | { type: 'review-receipt'; attemptId: string; status: 'accepted' | 'expired' | 'failed'; message?: string }
)
