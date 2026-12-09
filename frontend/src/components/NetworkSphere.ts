// "Particle sphere": thousands of specks, white on black in dark mode, logo violet on white in light mode. A dense core swirls in the middle; a thin cloud of specks
// forms the outer shell. Every note of the brain is one of the brighter, bigger specks in the shell (bigger still when
// it has more links). Wikilinks are only drawn, faintly, for the note under the pointer or the one picked.
// Plain canvas 2D, no WebGL.
export interface SphereNode { id: string; label: string; group: string; degree: number }
export interface SphereLink { source: string; target: string }
export type SphereMode = 'light' | 'dark'

// group colours, same order as the legend chips on the page: pale tints on black, violets on white
export const SPHERE_COLORS = {
  light: ['#6d4dff', '#b36af7', '#5b6cff', '#9b4dd8', '#d9468f', '#8a5cf6', '#4f63e8'],
  dark: ['#ffffff', '#cfd8ff', '#ffd6ec', '#d4f5ff', '#fff1c9', '#e2d4ff', '#d6ffe4'],
}
const LOGO: [string, string] = ['#B36AF7', '#5B6CFF'] // the logo's gradient, left to right
const SHADES = 8
const SHELL = 2400
const CORE = 2200
const PERSPECTIVE = 3.2

interface Speck { r: number; u: number; v: number; w: number; size: number; tw: number }
interface Note { x: number; y: number; z: number }
interface Proj { x: number; y: number; z: number; s: number }

function rgb(hex: string): [number, number, number] {
  const n = parseInt(hex.slice(1), 16)
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255]
}

/** A small round glow drawn once and stamped many times: far faster than arc() per speck. */
function sprite(colour: string, size = 64) {
  const c = document.createElement('canvas')
  c.width = c.height = size
  const g = c.getContext('2d')!
  const h = size / 2
  const grad = g.createRadialGradient(h, h, 0, h, h, h)
  grad.addColorStop(0, colour.replace('A', '1'))
  grad.addColorStop(0.18, colour.replace('A', '.85'))
  grad.addColorStop(0.42, colour.replace('A', '.18'))
  grad.addColorStop(1, colour.replace('A', '0'))
  g.fillStyle = grad
  g.fillRect(0, 0, size, size)
  return c
}

export class NetworkSphere {
  autoRotate = true
  onHover?: (id: string | null, x: number, y: number) => void
  onSelect?: (id: string) => void

  private host: HTMLElement
  private canvas = document.createElement('canvas')
  private ctx: CanvasRenderingContext2D
  private nodes: SphereNode[] = []
  private notes: Note[] = []
  private shell: Speck[] = []
  private core: Speck[] = []
  private links = new Map<number, number[]>()
  private noteAt = new Map<string, number>() // note id -> index in notes
  private groupColor = new Map<string, string>()
  private glow = new Map<string, HTMLCanvasElement>()
  private mode: SphereMode
  private dots: HTMLCanvasElement[] = []
  private proj: Proj[] = []
  private time = 0
  private yaw = 0.4
  private pitch = 0.3
  private zoom = 1
  private target: { yaw: number; pitch: number } | null = null
  private focused = -1
  private hovered = -1
  private drag: { x: number; y: number; yaw: number; pitch: number; moved: boolean } | null = null
  private frame = 0
  private last = 0
  private w = 0
  private h = 0
  private dpr = 1
  private resizeObs: ResizeObserver
  private reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches

  /** `interactive: false` makes it a picture: no dragging, zooming or picking, so the page scrolls over it. */
  constructor(host: HTMLElement, mode: SphereMode = 'dark', { interactive = true } = {}) {
    this.host = host
    this.mode = mode
    this.ctx = this.canvas.getContext('2d')!
    Object.assign(this.canvas.style, { position: 'absolute', inset: '0', width: '100%', height: '100%', cursor: interactive ? 'grab' : 'default', touchAction: 'none' })
    host.appendChild(this.canvas)
    this.resizeObs = new ResizeObserver(() => this.resize())
    this.resizeObs.observe(host)
    this.resize()
    if (interactive) {
      this.canvas.addEventListener('pointerdown', this.onDown)
      this.canvas.addEventListener('pointermove', this.onMove)
      this.canvas.addEventListener('pointerup', this.onUp)
      this.canvas.addEventListener('pointerleave', this.onLeave)
      this.canvas.addEventListener('wheel', this.onWheel, { passive: false })
    }
    this.makeSpecks()
    this.setData([], [])
    this.frame = requestAnimationFrame(this.loop)
  }

  setMode(mode: SphereMode) {
    this.mode = mode
    this.recolour()
  }

  setData(nodes: SphereNode[], links: SphereLink[]) {
    this.nodes = nodes
    // notes sit evenly on the shell, busiest first, so the big ones spread out
    const n = nodes.length
    const golden = Math.PI * (3 - Math.sqrt(5))
    const order = nodes.map((_, i) => i).sort((a, b) => nodes[b].degree - nodes[a].degree)
    this.notes = new Array(n)
    this.noteAt.clear()
    order.forEach((ni, k) => {
      const y = n > 1 ? 1 - ((k + 0.5) / n) * 2 : 0
      const rad = Math.sqrt(1 - y * y)
      const th = golden * k * 7.3
      const r = 0.78 + 0.16 * this.rand(k * 3.1)
      this.notes[ni] = { x: Math.cos(th) * rad * r, y: y * r, z: Math.sin(th) * rad * r }
      this.noteAt.set(nodes[ni].id, ni)
    })
    this.links = new Map()
    for (const l of links) {
      const a = this.noteAt.get(l.source), b = this.noteAt.get(l.target)
      if (a === undefined || b === undefined || a === b) continue
      this.links.set(a, [...(this.links.get(a) ?? []), b])
      this.links.set(b, [...(this.links.get(b) ?? []), a])
    }
    this.focused = -1
    this.recolour()
  }

  /** Highlight a note and turn the sphere so it faces the viewer. */
  focus(id: string | null) {
    this.focused = id ? this.noteAt.get(id) ?? -1 : -1
    if (this.focused < 0) return
    const p = this.notes[this.focused]
    const yaw = Math.atan2(-p.x, -p.z)
    const z1 = p.x * Math.sin(yaw) + p.z * Math.cos(yaw)
    const pitch = Math.atan(p.y / Math.min(-1e-3, z1))
    let dy = yaw - this.yaw
    dy = Math.atan2(Math.sin(dy), Math.cos(dy))
    this.target = { yaw: this.yaw + dy, pitch: Math.max(-1.2, Math.min(1.2, pitch)) }
  }

  dispose() {
    cancelAnimationFrame(this.frame)
    this.resizeObs.disconnect()
    this.canvas.remove()
  }

  // ---- specks ---------------------------------------------------------------------------------
  private rand(seed: number) {
    const s = Math.sin(seed * 12.9898 + 78.233) * 43758.5453
    return s - Math.floor(s)
  }

  private makeSpecks() {
    // shell: a cloud thickest near the rim, a few larger glints
    this.shell = Array.from({ length: SHELL }, (_, i) => {
      const r = 0.5 + 0.5 * Math.pow(this.rand(i + 0.1), 0.45)
      const glint = this.rand(i + 0.7) > 0.985
      return {
        r, u: this.rand(i + 0.2) * Math.PI * 2, v: Math.acos(2 * this.rand(i + 0.3) - 1),
        w: 0.02 + this.rand(i + 0.4) * 0.03, size: glint ? 3 + this.rand(i + 0.5) * 2 : 0.6 + this.rand(i + 0.6) * 0.8,
        tw: this.rand(i + 0.8) * Math.PI * 2,
      }
    })
    // core: a dense ball whose latitudes turn at different speeds, so it keeps twisting into rings and crescents
    this.core = Array.from({ length: CORE }, (_, i) => {
      const v = Math.acos(2 * this.rand(i + 1.3) - 1)
      return {
        r: 0.25 + 0.09 * Math.pow(this.rand(i + 1.1), 0.8), u: this.rand(i + 1.2) * Math.PI * 2, v,
        w: 0.35 + 0.9 * Math.abs(Math.cos(v)) + this.rand(i + 1.4) * 0.25, size: 0.8 + this.rand(i + 1.5) * 1.1,
        tw: this.rand(i + 1.6) * Math.PI * 2,
      }
    })
  }

  // ---- drawing --------------------------------------------------------------------------------
  private recolour() {
    if (this.mode === 'dark') this.dots = [sprite('rgba(255,255,255,A)')]
    else {
      const [a, b] = [rgb(LOGO[0]), rgb(LOGO[1])]
      this.dots = Array.from({ length: SHADES }, (_, k) => {
        const m = k / (SHADES - 1)
        const [r, g, bl] = a.map((v, j) => Math.round(v + (b[j] - v) * m))
        return sprite(`rgba(${r},${g},${bl},A)`)
      })
    }
    const colours = SPHERE_COLORS[this.mode]
    const groups = [...new Set(this.nodes.map((x) => x.group))]
    this.groupColor = new Map(groups.map((g, i) => [g, colours[i % colours.length]]))
    this.glow = new Map([...new Set(this.groupColor.values())].map((c) => {
      const [r, g, b] = rgb(c)
      return [c, sprite(`rgba(${r},${g},${b},A)`)]
    }))
  }

  /** The speck sprite for a screen position: one white in dark mode, the logo gradient left to right in light. */
  private tint(x: number) {
    if (this.dots.length === 1) return this.dots[0]
    const R = Math.min(this.w, this.h) * 0.42 * this.zoom
    const m = Math.max(0, Math.min(1, (x - (this.w / 2 - R)) / (2 * R)))
    return this.dots[Math.round(m * (this.dots.length - 1))]
  }

  private resize() {
    this.dpr = Math.min(window.devicePixelRatio || 1, 2)
    this.w = this.host.clientWidth
    this.h = this.host.clientHeight
    this.canvas.width = Math.max(1, this.w * this.dpr)
    this.canvas.height = Math.max(1, this.h * this.dpr)
  }

  private rot(x: number, y: number, z: number): Proj {
    const R = Math.min(this.w, this.h) * 0.42 * this.zoom
    const cy = Math.cos(this.yaw), sy = Math.sin(this.yaw), ct = Math.cos(this.pitch), st = Math.sin(this.pitch)
    const x1 = x * cy - z * sy
    const z1 = x * sy + z * cy
    const y2 = y * ct - z1 * st
    const z2 = y * st + z1 * ct
    const s = PERSPECTIVE / (PERSPECTIVE + z2)
    return { x: this.w / 2 + x1 * R * s, y: this.h / 2 + y2 * R * s, z: z2, s }
  }

  private loop = (now: number) => {
    this.frame = requestAnimationFrame(this.loop)
    const dt = this.last ? Math.min(50, now - this.last) : 16
    this.last = now
    if (!this.reduced) this.time += dt / 1000
    if (this.target) {
      const k = 1 - Math.pow(0.002, dt / 1000)
      this.yaw += (this.target.yaw - this.yaw) * k
      this.pitch += (this.target.pitch - this.pitch) * k
      if (Math.abs(this.target.yaw - this.yaw) < 0.002 && Math.abs(this.target.pitch - this.pitch) < 0.002) this.target = null
    } else if (this.autoRotate && !this.drag && !this.reduced) {
      this.yaw += dt * 0.00008
    }
    this.draw()
  }

  private stamp(img: HTMLCanvasElement, x: number, y: number, size: number, alpha: number) {
    if (alpha <= 0.01) return
    this.ctx.globalAlpha = Math.min(1, alpha * (this.mode === 'dark' ? 1 : 1.4)) // violet on white reads lighter than white on black
    const d = size * 4
    this.ctx.drawImage(img, x - d / 2, y - d / 2, d, d)
  }

  private draw() {
    const { ctx, w, h, dpr } = this
    const t = this.time
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    ctx.globalAlpha = 1
    ctx.globalCompositeOperation = 'source-over'
    ctx.clearRect(0, 0, w, h)
    const unit = Math.min(w, h) / 760 * Math.sqrt(this.zoom)
    const dark = this.mode === 'dark'
    // light adds up to white on black; on white the specks simply sit on top
    ctx.globalCompositeOperation = dark ? 'lighter' : 'source-over'

    for (const p of this.shell) {
      const u = p.u + t * p.w
      const sv = Math.sin(p.v)
      const q = this.rot(Math.cos(u) * sv * p.r, Math.cos(p.v) * p.r, Math.sin(u) * sv * p.r)
      const front = (1 - q.z) / 2
      const twinkle = 0.75 + 0.25 * Math.sin(t * 1.7 + p.tw)
      this.stamp(this.tint(q.x), q.x, q.y, p.size * q.s * unit, (0.22 + front * 0.5) * twinkle)
    }

    for (const p of this.core) {
      const u = p.u + t * p.w
      const v = p.v + 0.35 * Math.sin(t * 0.6 + p.u * 2)
      const r = p.r * (1 + 0.16 * Math.sin(3 * p.v + t * 1.1 + u))
      const sv = Math.sin(v)
      const q = this.rot(Math.cos(u) * sv * r, Math.cos(v) * r, Math.sin(u) * sv * r)
      const band = 0.5 + 0.5 * Math.sin(u - 2 * v + t * 0.8) // bright arcs that drift round the core
      const front = (1 - q.z) / 2
      this.stamp(this.tint(q.x), q.x, q.y, p.size * (0.8 + band * 0.5) * q.s * unit, (0.06 + band * band * 1.1) * (0.5 + front * 0.5))
    }

    // the notes
    this.proj = this.notes.map((n) => this.rot(n.x, n.y, n.z))
    const lit = this.focused >= 0 ? this.focused : this.hovered
    if (lit >= 0) {
      ctx.globalAlpha = 1
      ctx.lineWidth = Math.max(0.6, unit * 0.8)
      const A = this.proj[lit]
      for (const b of this.links.get(lit) ?? []) {
        const B = this.proj[b]
        ctx.strokeStyle = `${dark ? 'rgba(255,255,255,' : 'rgba(109,77,255,'}${0.12 + (1 - (A.z + B.z) / 2) * 0.12})`
        ctx.beginPath(); ctx.moveTo(A.x, A.y); ctx.lineTo(B.x, B.y); ctx.stroke()
      }
    }
    this.proj.forEach((q, i) => {
      const node = this.nodes[i]
      const front = (1 - q.z) / 2
      const size = (2.2 + Math.min(2.6, Math.sqrt(node.degree) * 0.7)) * q.s * unit
      const img = this.glow.get(this.groupColor.get(node.group) ?? '') ?? this.tint(q.x)
      const pulse = 0.85 + 0.15 * Math.sin(t * 2 + i)
      this.stamp(img, q.x, q.y, size * (i === lit ? 1.5 : 1), (0.35 + front * 0.65) * pulse)
    })

    ctx.globalCompositeOperation = 'source-over'
    ctx.globalAlpha = 1
    if (lit >= 0) {
      const q = this.proj[lit]
      ctx.strokeStyle = dark ? 'rgba(255,255,255,.85)' : 'rgba(109,77,255,.85)'
      ctx.lineWidth = 1.5
      ctx.beginPath(); ctx.arc(q.x, q.y, 11 * q.s * unit + 6, 0, 7); ctx.stroke()
    }
    this.drawLabels(unit)
  }

  /** Name pills for the busiest notes facing the viewer, plus the one picked. */
  private drawLabels(unit: number) {
    const { ctx } = this
    const P = this.proj
    const picks = [...this.noteAt.values()]
      .filter((i) => P[i].z < -0.35)
      .sort((a, b) => this.nodes[b].degree - this.nodes[a].degree)
    if (this.focused >= 0) picks.unshift(this.focused)
    ctx.font = `500 ${Math.round(Math.max(11, 12 * unit))}px ui-monospace, SFMono-Regular, Consolas, monospace`
    ctx.textBaseline = 'middle'
    const placed: [number, number, number, number][] = []
    let shown = 0
    for (const i of [...new Set(picks)]) {
      if (shown >= 3) break
      const q = P[i]
      const text = this.nodes[i].label
      const tw = ctx.measureText(text).width
      const padX = 10, hgt = 24
      const right = q.x > this.w / 2
      const bw = tw + padX * 2
      const bx = right ? q.x + 14 : q.x - 14 - bw
      const by = q.y - hgt / 2
      if (placed.some(([x, y, w2, h2]) => bx < x + w2 + 6 && bx + bw + 6 > x && by < y + h2 + 6 && by + hgt + 6 > y)) continue
      placed.push([bx, by, bw, hgt])
      shown++
      ctx.globalAlpha = i === this.focused ? 1 : Math.min(1, (-q.z - 0.35) * 4)
      const dark = this.mode === 'dark'
      ctx.fillStyle = dark ? 'rgba(0,0,0,.6)' : 'rgba(255,255,255,.9)'
      ctx.strokeStyle = dark ? 'rgba(255,255,255,.22)' : 'rgba(109,77,255,.25)'
      ctx.lineWidth = 1
      ctx.beginPath(); ctx.roundRect(bx, by, bw, hgt, 12); ctx.fill(); ctx.stroke()
      ctx.fillStyle = dark ? 'rgba(255,255,255,.92)' : '#3b2a8f'
      ctx.fillText(text, bx + padX, q.y + 0.5)
      ctx.globalAlpha = 1
    }
  }

  // ---- input ----------------------------------------------------------------------------------
  private pick(x: number, y: number): number {
    let best = -1, bestD = 18 * 18
    this.proj.forEach((q, i) => {
      if (q.z > 0.35) return // behind the sphere
      const d = (q.x - x) ** 2 + (q.y - y) ** 2
      if (d < bestD) { best = i; bestD = d }
    })
    return best
  }

  private local(e: PointerEvent) {
    const r = this.canvas.getBoundingClientRect()
    return { x: e.clientX - r.left, y: e.clientY - r.top }
  }

  private onDown = (e: PointerEvent) => {
    const { x, y } = this.local(e)
    this.drag = { x, y, yaw: this.yaw, pitch: this.pitch, moved: false }
    this.target = null
    this.canvas.setPointerCapture(e.pointerId)
    this.canvas.style.cursor = 'grabbing'
  }

  private onMove = (e: PointerEvent) => {
    const { x, y } = this.local(e)
    if (this.drag) {
      const dx = x - this.drag.x, dy = y - this.drag.y
      if (Math.abs(dx) + Math.abs(dy) > 3) this.drag.moved = true
      this.yaw = this.drag.yaw + dx * 0.006
      this.pitch = Math.max(-1.3, Math.min(1.3, this.drag.pitch + dy * 0.006))
      return
    }
    const i = this.pick(x, y)
    if (i !== this.hovered) {
      this.hovered = i
      this.canvas.style.cursor = i >= 0 ? 'pointer' : 'grab'
    }
    this.onHover?.(i >= 0 ? this.nodes[i].id : null, x, y)
  }

  private onUp = (e: PointerEvent) => {
    const d = this.drag
    this.drag = null
    this.canvas.style.cursor = 'grab'
    if (d && !d.moved) {
      const { x, y } = this.local(e)
      const i = this.pick(x, y)
      if (i >= 0) this.onSelect?.(this.nodes[i].id)
    }
  }

  private onLeave = () => {
    this.hovered = -1
    this.onHover?.(null, 0, 0)
  }

  private onWheel = (e: WheelEvent) => {
    e.preventDefault()
    this.zoom = Math.max(0.6, Math.min(2.4, this.zoom * Math.exp(-e.deltaY * 0.0012)))
  }
}
