import { clampUnit, RoomScene, smooth } from './roomScene'
import type { Wall } from './roomScene'

const grays = [159, 124, 142]
const opacityLevels = 32
const palette = grays.flatMap(gray => Array.from({ length: opacityLevels + 1 },
  (_, level) => `rgba(${gray},${gray},${gray},${level / opacityLevels})`))

// Batch primitives that share the original 32-step opacity palette.
class Ink {
  private readonly strokes: (Path2D | undefined)[] = []
  private readonly fills: (Path2D | undefined)[] = []

  private path(paths: (Path2D | undefined)[], hue: number, alpha: number) {
    const level = Math.round(opacityLevels * clampUnit(alpha))
    if (!level) return
    const index = hue * (opacityLevels + 1) + level
    return paths[index] ??= new Path2D()
  }

  line(hue: number, alpha: number, x: number, y: number, endX: number, endY: number) {
    const path = this.path(this.strokes, hue, alpha)
    if (!path) return
    path.moveTo(x, y)
    path.lineTo(endX, endY)
  }

  square(hue: number, alpha: number, x: number, y: number, width: number) {
    this.path(this.fills, hue, alpha)?.rect(x - width / 2, y - width / 2, width, width)
  }

  mark(kind: number, hue: number, alpha: number, x: number, y: number) {
    if (kind === 0) {
      this.square(hue, alpha, x, y, 1.44)
    } else if (kind <= 2) {
      const dx = Number(kind === 1)
      const dy = Number(kind === 2)
      this.line(hue, alpha, x - 2.6 * dx, y - 2.6 * dy, x - .1 * dx, y - .1 * dy)
      this.line(hue, alpha, x + 1.4 * dx, y + 1.4 * dy, x + 2.3 * dx, y + 2.3 * dy)
    } else if (kind <= 4) {
      const arm = kind === 3 ? 2.7 : -2.7
      this.line(hue, alpha, x, y - arm, x, y)
      this.line(hue, alpha, x, y, x + arm, y)
    } else {
      this.cross(hue, alpha, x, y, 2.7)
    }
  }

  cross(hue: number, alpha: number, x: number, y: number, span: number) {
    this.line(hue, alpha, x - span, y, x + span, y)
    this.line(hue, alpha, x, y - span, x, y + span)
  }

  paint(ctx: CanvasRenderingContext2D) {
    this.strokes.forEach((path, index) => {
      if (!path) return
      ctx.strokeStyle = palette[index]
      ctx.stroke(path)
    })
    this.fills.forEach((path, index) => {
      if (!path) return
      ctx.fillStyle = palette[index]
      ctx.fill(path)
    })
    this.strokes.length = this.fills.length = 0
  }
}

function markAt(level: number, seed: number) {
  const axis = seed < .45 ? 1 : 2
  const corner = seed < .51 ? 3 : 4
  if (level === 2) return seed < .32 ? axis : 0
  if (level === 3) return seed < .32 ? corner : axis
  if (level === 4) return seed < .32 ? 5 : seed > .81 ? corner : axis
  return 0
}

function glyphSeed(col: number, row: number) {
  let hash = Math.imul(col, 1597334677) ^ Math.imul(row, 3812015801)
  hash = Math.imul(hash ^ (hash >>> 16), 2246822519)
  return ((hash ^ (hash >>> 13)) >>> 0) / 0xffffffff
}

export type PointerLight = { x: number; y: number; strength: number }

export function createWelcomeRenderer(ctx: CanvasRenderingContext2D) {
  const scene = new RoomScene()
  const ink = new Ink()
  const field = { clear: 0, near: 0, wave: 0, hue: 0 }
  let width = 1
  let height = 1
  let time = 1.85
  let pointer: PointerLight = { x: 0, y: 0, strength: 0 }

  function light(px: number, py: number) {
    const x = px / width
    const y = py / height
    const phase = y * 10.8 - x * 5.9 + 1.55 * Math.sin(x * 5.8 + y * .85 + time * .24)
      + .66 * Math.sin(y * 6.6 + x * 1.9 - time * .21) - time * .48
    const crest = .5 + .5 * Math.cos(phase)
    const distance = Math.sqrt(((x - .5) / .51) ** 2 + ((y - .49) / .32) ** 2)
    let clear = .018 + .982 * smooth((distance - .59) / .58)
    const near = pointer.strength > .003
      ? pointer.strength * Math.exp(-((px - pointer.x) ** 2 + (py - pointer.y) ** 2) / 6200)
      : 0
    clear += (1 - clear) * .33 * near
    field.wave = clampUnit((.05 + .95 * crest ** 2 + .07 * Math.sin(x * 18 - y * 12 + time * .42)
      + .80 * near + scene.mergeLight(px, py) * (.87 + .13 * crest)) * clear)
    field.clear = clear
    field.near = near
    field.hue = near > .24 ? 1 : 0
    return field
  }

  function glyphs() {
    const spacing = Math.max(1, Math.sqrt(width * height / 650_000))
    const stepX = 8.5 * spacing
    const stepY = 10 * spacing
    const dx = time * 5.1
    const dy = time * -2.4
    const firstCol = Math.floor(-dx / stepX)
    for (let row = Math.floor(-dy / stepY); row * stepY + dy < height + 3; row++) {
      const y = row * stepY + dy
      for (let col = firstCol; col * stepX + dx < width + 3; col++) {
        const x = col * stepX + dx
        const { wave, clear, near, hue } = light(x, y)
        // Skip troughs that cannot reach the drawing threshold even at a wall.
        if (wave + .22 * clear < .055) continue
        const wall = scene.attract(x, y)
        const energy = Math.min(1, wave + .22 * wall.gain * clear)
        if (energy < .055) continue
        const seed = glyphSeed(col, row)
        const alpha = .84 * smooth((energy - .045) / .44) * (.28 + .38 * energy + .21 * near)
        const rank = Math.max(0, Math.min(3.999, 3.55 * energy + .46 * Math.sin(.85 * time + 2 * Math.PI * seed)))
        const level = Math.floor(rank)
        const first = markAt(level, seed)
        const next = markAt(level + 1, seed)
        const blend = first === next ? 0 : smooth(rank - level)
        const pull = wall.gain * (.18 + .65 * energy)
        const px = pull ? x + (wall.x - x) * pull : x
        const py = pull ? y + (wall.y - y) * pull : y
        const align = wall.gain * (.27 + .69 * energy)
        const baseInk = alpha * (1 - align)
        ink.mark(first, hue, baseInk * (1 - blend), px, py)
        if (blend > 0) ink.mark(next, hue, baseInk * blend, px, py)
        if (align > 0) ink.mark(wall.vertical ? 2 : 1, hue, alpha * align, px, py)
      }
    }
  }

  function wall({ a, b, vertical, doubled }: Wall) {
    const count = Math.max(1, Math.ceil(Math.hypot(b.x - a.x, b.y - a.y) / 4.5))
    const sx = (b.x - a.x) / count
    const sy = (b.y - a.y) / count
    const ox = vertical ? 1.75 : 0
    const oy = vertical ? 0 : 1.75
    for (let i = 0; i < count; i++) {
      const x = a.x + sx * (i + .5)
      const y = a.y + sy * (i + .5)
      const { wave, clear, hue } = light(x, y)
      const growth = smooth((wave - .045) / .73)
      const half = .19 + .32 * growth
      const alpha = .84 * clear * (.27 + .68 * growth)
      const dx = sx * half
      const dy = sy * half
      ink.line(hue, alpha, x - dx, y - dy, x + dx, y + dy)
      if (doubled && growth > .42) ink.line(hue, alpha * .62 * smooth((growth - .42) / .55),
        x - dx + ox, y - dy + oy, x + dx + ox, y + dy + oy)
    }
  }

  return (viewWidth: number, viewHeight: number, seconds: number, pointerLight: PointerLight) => {
    if (viewWidth < 1 || viewHeight < 1) return
    width = viewWidth
    height = viewHeight
    time = seconds
    pointer = pointerLight
    ctx.clearRect(0, 0, width, height)
    scene.arrange(width, height, time)
    glyphs()
    ink.paint(ctx)
    for (const segment of scene.walls) wall(segment)
    for (const { a, b } of scene.details) {
      const { wave, clear, hue } = light(a.x, a.y)
      ink.line(hue, .84 * clear * (.13 + .73 * smooth((wave - .06) / .74)), a.x, a.y, b.x, b.y)
    }
    for (const { x, y } of scene.columns) {
      const { wave, clear, hue } = light(x, y)
      const gather = smooth((wave - .08) / .70)
      const span = 1.35 + 2.35 * gather
      const alpha = .84 * clear * (.33 + .66 * gather)
      ink.cross(hue || 2, alpha * .46, x, y, span + 1.4)
      ink.square(hue || 2, alpha, x, y, span)
    }
    ink.paint(ctx)
  }
}
