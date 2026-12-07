export type Point = { x: number; y: number }
type Segment = { a: Point; b: Point }
export type Wall = Segment & { vertical: boolean; doubled: boolean }
type Suite = readonly [phase: number, lane: number, centerLane: number, rooms: number,
  slot: number, scale: number, offset: number, turned?: boolean]

const suites: readonly Suite[] = [
  [.34, .15, .127, 5, 0, 1.19, .88], [.85, .14, .118, 3, 1, .96, 2.1],
  [.18, .38, .225, 2, 0, .75, 4.2, true], [.90, .63, .78, 0, 0, .74, 5.3, true],
  [.30, .81, .857, 2, 0, 1, .56], [.71, .85, .878, 4, 2, 1.12, 3.85],
  [.97, .87, .894, 0, 0, .65, 1.72, true],
]

const cellSize = 32
const attractionRadius = 17
const attractionRadiusSquared = attractionRadius ** 2
const tau = 2 * Math.PI

export const clampUnit = (value: number) => Math.max(0, Math.min(1, value))
export function smooth(value: number) {
  const t = clampUnit(value)
  return t * t * (3 - 2 * t)
}

function cycle(time: number, period: number) {
  const u = (time / period) % 1
  if (u < .12) return 0
  if (u < .46) return smooth((u - .12) / .34)
  if (u < .63) return 1
  return 1 - smooth((u - .63) / .37)
}

export class RoomScene {
  readonly walls: Wall[] = []
  readonly details: Segment[] = []
  readonly columns: Point[] = []
  private readonly columnKeys = new Set<string>()
  private bins: Wall[][] = []
  private binCols = 0
  private binRows = 0
  private origin = { x: 0, y: 0 }
  private scale = 1
  private turned = false
  private mergeCenter = this.origin
  private mergeScale = 1
  private mergeStrength = 0
  private readonly attraction = { x: 0, y: 0, vertical: false, gain: 0 }

  arrange(width: number, height: number, time: number) {
    this.walls.length = this.details.length = this.columns.length = 0
    this.columnKeys.clear()
    this.mergeStrength = 0
    const cols = Math.ceil(width / cellSize)
    const rows = Math.ceil(height / cellSize)
    if (cols !== this.binCols || rows !== this.binRows) {
      this.binCols = cols
      this.binRows = rows
      this.bins = Array.from({ length: cols * rows }, () => [])
    } else {
      for (const bin of this.bins) bin.length = 0
    }

    const narrow = width < 390
    const margin = Math.max(100, Math.min(118, width * .18))
    const span = width + 2 * margin
    const turn = tau * (time - 1.85) / 30
    for (const [phase, lane, centerLane, rooms, slot, scale, offset, turned = false] of suites) {
      if (narrow && turned) continue
      const lanePhase = tau * lane
      const travel = span * (time - 1.85) / 30 + 4 * (Math.sin(turn + lanePhase) - Math.sin(lanePhase))
      const x = (phase * span + travel) % span - margin
      const nx = x / width
      const bend = (centerLane - lane) * Math.exp(-(((nx - .5) / .38) ** 2))
      const y = lane + bend + .025 * Math.sin(nx * 5.8 + lanePhase + .36 * Math.sin(turn))
        + .009 * Math.cos(nx * 8.4 - lanePhase + .48 * Math.cos(turn)) - .056 * (nx - .5)
      this.origin = { x, y: height * y }
      this.scale = scale * (narrow ? .85 : 1)
      this.turned = turned
      if (rooms === 0) this.waitingRoom(time + offset)
      else if (rooms === 2) this.pair(time + offset)
      else this.group(rooms, slot, time)
    }
  }

  attract(x: number, y: number) {
    const col = Math.floor(x / cellSize)
    const row = Math.floor(y / cellSize)
    this.attraction.gain = 0
    if (col < 0 || row < 0 || col >= this.binCols || row >= this.binRows) return this.attraction
    let best = attractionRadiusSquared
    for (const { a, b, vertical } of this.bins[row * this.binCols + col]) {
      const qx = vertical ? a.x : Math.max(Math.min(a.x, b.x), Math.min(x, Math.max(a.x, b.x)))
      const qy = vertical ? Math.max(Math.min(a.y, b.y), Math.min(y, Math.max(a.y, b.y))) : a.y
      const distance = (qx - x) ** 2 + (qy - y) ** 2
      if (distance >= best) continue
      best = distance
      this.attraction.x = qx
      this.attraction.y = qy
      this.attraction.vertical = vertical
    }
    if (best < attractionRadiusSquared) {
      this.attraction.gain = smooth(1 - Math.sqrt(best) / attractionRadius)
    }
    return this.attraction
  }

  mergeLight(x: number, y: number) {
    if (!this.mergeStrength) return 0
    const distance = ((x - this.mergeCenter.x) / (105 * this.mergeScale)) ** 2
      + ((y - this.mergeCenter.y) / (57 * this.mergeScale)) ** 2
    return distance < 6 ? this.mergeStrength * Math.exp(-distance) : 0
  }

  private map(x: number, y: number): Point {
    return {
      x: this.origin.x + (this.turned ? -y : x) * this.scale,
      y: this.origin.y + (this.turned ? x : y) * this.scale,
    }
  }

  private column(x: number, y: number) {
    const point = this.map(x, y)
    const key = `${point.x},${point.y}`
    if (!this.columnKeys.has(key)) {
      this.columnKeys.add(key)
      this.columns.push(point)
    }
  }

  private line(x: number, y: number, ex: number, ey: number, doubled = false) {
    if (((x - ex) ** 2 + (y - ey) ** 2) * this.scale ** 2 < .01) return
    const a = this.map(x, y)
    const b = this.map(ex, ey)
    const wall = { a, b, doubled, vertical: a.x === b.x }
    this.walls.push(wall)
    const left = Math.max(0, Math.floor((Math.min(a.x, b.x) - attractionRadius) / cellSize))
    const top = Math.max(0, Math.floor((Math.min(a.y, b.y) - attractionRadius) / cellSize))
    const right = Math.min(this.binCols - 1, Math.floor((Math.max(a.x, b.x) + attractionRadius) / cellSize))
    const bottom = Math.min(this.binRows - 1, Math.floor((Math.max(a.y, b.y) + attractionRadius) / cellSize))
    for (let row = top; row <= bottom; row++) {
      for (let col = left; col <= right; col++) this.bins[row * this.binCols + col].push(wall)
    }
  }

  private doorWall(x: number, y: number, width: number, side: number, opening: number) {
    const hinge = x + width * .4
    const gap = 6 * opening
    this.line(x, y, hinge, y, true)
    this.line(hinge + gap, y, x + width, y, true)
    if (gap < .1) return
    let point = this.map(hinge, y + side * gap)
    this.details.push({ a: this.map(hinge, y), b: point })
    for (let i = 1; i <= 8; i++) {
      const angle = (1 - i / 8) * Math.PI / 2
      const next = this.map(hinge + gap * Math.cos(angle), y + side * gap * Math.sin(angle))
      this.details.push({ a: point, b: next })
      point = next
    }
  }

  // Open the middle of a shared wall while retaining the jambs at its ends.
  private partition(x: number, y: number, w: number, h: number, opened: number, stub = 0) {
    const cap = (1 - opened) / 2
    const extra = stub * opened
    this.line(x, y, x + w * cap + (w > 0 ? extra : 0), y + h * cap + (h > 0 ? extra : 0))
    this.line(x + w * (1 - cap), y + h * (1 - cap), x + w, y + h)
  }

  private group(count: number, slot: number, time: number) {
    const beat = (time - 1.65 - slot * 10 + 30) % 30
    const stage = clampUnit(Math.min((beat - .35) / 4.4, (8.5 - beat) / 2.6))
    const dockTop = smooth(stage / .19)
    const openTop = smooth((stage - .19) / .21)
    const dockBottom = smooth((stage - .44) / .25)
    const openRest = smooth((stage - .69) / .31)
    const strength = .18 * dockTop + .25 * openTop + .30 * openRest
    if (strength > this.mergeStrength) {
      this.mergeCenter = this.origin
      this.mergeScale = this.scale
      this.mergeStrength = strength
    }
    const w = 41
    const h = 26
    for (let i = 0; i < count; i++) {
      const top = i < 2
      const col = top ? i : i - 2
      const free = 1 - (top ? dockTop : dockBottom)
      const x = (col - (count === 5 ? 1.5 : 1)) * w + (col - .55) * 9 * free
      const y = (top ? -h : 0) + ((top ? -3 : 9) + col % 2 * 2.8) * free
      const joined = free === 0
      if (col === 0 || !joined) this.line(x, y, x, y + h, true)
      const last = top ? col === 1 : i === count - 1
      if (last || !joined) this.line(x + w, y, x + w, y + h, true)
      else this.partition(x + w, y, 0, h, top ? openTop : openRest, 2)
      const entry = !top && col === 0 ? 1 : 1 - (top && col === 1 ? openTop : openRest)
      this.doorWall(x, top ? y : y + h, w, top ? 1 : -1, entry)
      if (top && dockBottom === 1 && col < count - 2) this.partition(x, y + h, w, 0, openRest)
      else if (top || dockBottom < 1 || col > 1) {
        const edge = top ? y + h : y
        this.line(x, edge, x + w, edge, true)
      }
      this.column(x, y)
      this.column(x + w, y + h)
    }
  }

  private room(x: number, y: number, w: number, h: number, left = 1, right = 1, door = 1) {
    this.line(x, y, x + w, y, true)
    this.doorWall(x, y + h, w, -1, door)
    this.partition(x, y, 0, h, 1 - left)
    this.partition(x + w, y, 0, h, 1 - right)
    this.column(x, y)
    this.column(x + w, y + h)
  }

  private pair(time: number) {
    const phase = cycle(time, 6.9)
    const dock = smooth(phase / .58)
    const split = 1 - smooth((phase - .58) / .42)
    this.room(-38 + 8 * dock, -11 - dock, 30, 24, 1, split)
    this.room(9 * (1 - dock), -23 + 11 * dock, 30, 24, dock === 1 ? 0 : split, 1, split)
  }

  private waitingRoom(time: number) {
    const phase = cycle(time, 8.4)
    const end = 8 + 24 * smooth(phase / .70)
    const dock = smooth((phase - .1) / .9)
    this.line(-34, 0, -34, 15, true)
    this.doorWall(-34, 15, end + 34, -1, 1)
    this.line(end, 15, end, 0)
    this.line(-7, 0, Math.min(end, 4), 0)
    this.column(-34, 15)
    this.column(end, 15)
    this.room(-34, -20, 27, 20)
    this.room(22 - 18 * dock, -43 + 23 * dock, 28, 20)
    for (let i = 0; i < 3; i++) {
      const x = -28.4 + 5.5 * i
      const a = this.map(x, 6.5)
      const b = this.map(x, 4)
      const c = this.map(x + 3.5, 4)
      const d = this.map(x + 3.5, 6.5)
      this.details.push({ a, b }, { a: b, b: c }, { a: c, b: d })
    }
  }
}
