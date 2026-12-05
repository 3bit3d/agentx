// "Network sphere": points spread evenly over a sphere, joined to their neighbours like a geodesic net, with small
// lights travelling along the links. Every note of the brain is one of the points (bigger and coloured by its group,
// bigger still when it has more links); wikilinks are drawn as arcs between notes. Plain canvas 2D, no WebGL.
export interface SphereNode { id: string; label: string; group: string; degree: number }
export interface SphereLink { source: string; target: string }
export type SphereMode = 'light' | 'dark'

const LOOK = {
  light: {
    glow: 'rgba(120,110,255,.16)', net: [100, 104, 255], netAlpha: 1, link: 'rgba(217,70,143,', label: '#fff',
    labelBorder: 'rgba(109,77,255,.18)', labelInk: '#4b5563', ring: '#4680FF',
  },
  dark: {
    glow: 'rgba(140,110,255,.30)', net: [140, 140, 255], netAlpha: 1.4, link: 'rgba(255,179,236,', label: 'rgba(22,18,40,.88)',
    labelBorder: 'rgba(180,160,255,.25)', labelInk: '#e5dcff', ring: '#ffffff',
  },
}
// group colours, same order as the legend chips on the page
export const SPHERE_COLORS = {
  light: ['#6d4dff', '#5a3ee6', '#8a5cf6', '#4f63e8', '#9b4dd8', '#d9468f', '#5b6cff'],
  dark: ['#b9a4ff', '#9f8bff', '#d4b8ff', '#8f9cff', '#c79bff', '#ffb8e6', '#a5b4ff'],
}
const MIN_POINTS = 220
const PERSPECTIVE = 3.2

interface Pt { x: number; y: number; z: number; note: number } // note: index into nodes, or -1
interface Proj { x: number; y: number; z: number; s: number }

function rgb(hex: string): [number, number, number] {
  const n = parseInt(hex.slice(1), 16)
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255]
}

export class NetworkSphere {
  autoRotate = true
  onHover?: (id: string | null, x: number, y: number) => void
  onSelect?: (id: string) => void

  private host: HTMLElement
  private canvas = document.createElement('canvas')
  private ctx: CanvasRenderingContext2D
  private mode: SphereMode
  private nodes: SphereNode[] = []
  private pts: Pt[] = []
  private net: [number, number][] = []
  private nb: number[][] = []
  private arcs: [number, number][] = []
  private noteAt = new Map<string, number>() // note id -> point index
  private groupColor = new Map<string, string>()
  private proj: Proj[] = []
  private pulses: { a: number; b: number; t: number }[] = []
  private yaw = 0.4
  private pitch = 0.38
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
  constructor(host: HTMLElement, mode: SphereMode = 'light', { interactive = true } = {}) {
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
    this.setData([], [])
    this.frame = requestAnimationFrame(this.loop)
  }

  setMode(mode: SphereMode) {
    this.mode = mode
    this.recolour()
  }

  setData(nodes: SphereNode[], links: SphereLink[]) {
    this.nodes = nodes
    const n = Math.max(MIN_POINTS, Math.ceil(nodes.length * 1.6))
    const golden = Math.PI * (3 - Math.sqrt(5))
    this.pts = []
    for (let i = 0; i < n; i++) {
      const y = 1 - (i / (n - 1)) * 2
      const rad = Math.sqrt(1 - y * y)
      const th = golden * i
      const j = 1 + ((Math.sin(i * 12.9898) * 43758.5453) % 1) * 0.05
      this.pts.push({ x: Math.cos(th) * rad * j, y: y * j, z: Math.sin(th) * rad * j, note: -1 })
    }
    // spread the notes evenly over the sphere, busiest notes first
    this.noteAt.clear()
    const order = nodes.map((_, i) => i).sort((a, b) => nodes[b].degree - nodes[a].degree)
    order.forEach((ni, k) => {
      const p = Math.floor(((k * 0.618034 + 0.31) % 1) * n) // golden-ratio stride: even spread, groups mixed
      let idx = p
      while (this.pts[idx].note >= 0) idx = (idx + 1) % n
      this.pts[idx].note = ni
      this.noteAt.set(nodes[ni].id, idx)
    })
    // join every point to its close neighbours
    const reach = 3.6 / Math.sqrt(n)
    this.net = []
    for (let a = 0; a < n; a++) for (let b = a + 1; b < n; b++) {
      const dx = this.pts[a].x - this.pts[b].x, dy = this.pts[a].y - this.pts[b].y, dz = this.pts[a].z - this.pts[b].z
      if (dx * dx + dy * dy + dz * dz < reach * reach) this.net.push([a, b])
    }
    this.nb = this.pts.map(() => [])
    for (const [a, b] of this.net) { this.nb[a].push(b); this.nb[b].push(a) }
    this.arcs = links.map((l) => [this.noteAt.get(l.source) ?? -1, this.noteAt.get(l.target) ?? -1] as [number, number])
      .filter(([a, b]) => a >= 0 && b >= 0 && a !== b)
    this.pulses = Array.from({ length: 7 }, (_, k) => {
      const a = (k * 37) % n
      return { a, b: this.nb[a][0] ?? a, t: k / 7 }
    })
    this.focused = -1
    this.recolour()
  }

  /** Highlight a note and turn the sphere so it faces the viewer. */
  focus(id: string | null) {
    this.focused = id ? this.noteAt.get(id) ?? -1 : -1
    if (this.focused < 0) return
    const p = this.pts[this.focused]
    // yaw puts the point at x = 0 in front (z < 0), pitch then levels it
    const yaw = Math.atan2(-p.x, -p.z)
    const z1 = p.x * Math.sin(yaw) + p.z * Math.cos(yaw)
    const pitch = Math.atan(p.y / Math.min(-1e-3, z1)) // levels it, keeping it on the near side
    let dy = yaw - this.yaw
    dy = Math.atan2(Math.sin(dy), Math.cos(dy))
    this.target = { yaw: this.yaw + dy, pitch: Math.max(-1.2, Math.min(1.2, pitch)) }
  }

  dispose() {
    cancelAnimationFrame(this.frame)
    this.resizeObs.disconnect()
    this.canvas.remove()
  }

  // ---- drawing --------------------------------------------------------------------------------
  private recolour() {
    const colours = SPHERE_COLORS[this.mode]
    const groups = [...new Set(this.nodes.map((n) => n.group))]
    this.groupColor = new Map(groups.map((g, i) => [g, colours[i % colours.length]]))
  }

  private resize() {
    this.dpr = Math.min(window.devicePixelRatio || 1, 2)
    this.w = this.host.clientWidth
    this.h = this.host.clientHeight
    this.canvas.width = Math.max(1, this.w * this.dpr)
    this.canvas.height = Math.max(1, this.h * this.dpr)
  }

  private project() {
    const R = Math.min(this.w, this.h) * 0.36 * this.zoom
    const cy = Math.cos(this.yaw), sy = Math.sin(this.yaw), ct = Math.cos(this.pitch), st = Math.sin(this.pitch)
    this.proj = this.pts.map((p) => {
      const x = p.x * cy - p.z * sy
      const z = p.x * sy + p.z * cy
      const y2 = p.y * ct - z * st
      const z2 = p.y * st + z * ct
      const s = PERSPECTIVE / (PERSPECTIVE + z2)
      return { x: this.w / 2 + x * R * s, y: this.h / 2 + y2 * R * s, z: z2, s }
    })
    return R
  }

  private loop = (now: number) => {
    this.frame = requestAnimationFrame(this.loop)
    const dt = this.last ? Math.min(50, now - this.last) : 16
    this.last = now
    if (this.target) {
      const k = 1 - Math.pow(0.002, dt / 1000)
      this.yaw += (this.target.yaw - this.yaw) * k
      this.pitch += (this.target.pitch - this.pitch) * k
      if (Math.abs(this.target.yaw - this.yaw) < 0.002 && Math.abs(this.target.pitch - this.pitch) < 0.002) this.target = null
    } else if (this.autoRotate && !this.drag && !this.reduced) {
      this.yaw += dt * 0.00012
    }
    this.draw(dt)
  }

  private draw(dt: number) {
    const { ctx, w, h, dpr } = this
    const look = LOOK[this.mode]
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    ctx.clearRect(0, 0, w, h)
    const R = this.project()
    const P = this.proj
    const unit = Math.min(w, h) / 700

    const glow = ctx.createRadialGradient(w / 2, h / 2, 0, w / 2, h / 2, R * 0.95)
    glow.addColorStop(0, look.glow)
    glow.addColorStop(1, 'rgba(120,110,255,0)')
    ctx.fillStyle = glow
    ctx.beginPath(); ctx.arc(w / 2, h / 2, R * 0.95, 0, 7); ctx.fill()

    // the net
    const [nr, ng, nbl] = look.net
    ctx.lineWidth = Math.max(0.6, unit * 0.9)
    for (const [a, b] of this.net) {
      const d = (P[a].z + P[b].z) / 2 // -1 front .. 1 back
      ctx.strokeStyle = `rgba(${nr},${ng},${nbl},${(0.05 + (1 - d) * 0.13) * look.netAlpha})`
      ctx.beginPath(); ctx.moveTo(P[a].x, P[a].y); ctx.lineTo(P[b].x, P[b].y); ctx.stroke()
    }

    // wikilinks between notes, bowed outward
    ctx.lineWidth = Math.max(0.8, unit)
    for (const [a, b] of this.arcs) {
      const d = (P[a].z + P[b].z) / 2
      const mx = (P[a].x + P[b].x) / 2, my = (P[a].y + P[b].y) / 2
      const cx = w / 2 + (mx - w / 2) * 1.25, cyy = h / 2 + (my - h / 2) * 1.25
      ctx.strokeStyle = `${look.link}${0.06 + (1 - d) * 0.16})`
      ctx.beginPath(); ctx.moveTo(P[a].x, P[a].y); ctx.quadraticCurveTo(cx, cyy, P[b].x, P[b].y); ctx.stroke()
    }

    // points, back to front
    const order = P.map((_, i) => i).sort((a, b) => P[b].z - P[a].z)
    for (const i of order) {
      const q = P[i], front = (1 - q.z) / 2 // 0 back .. 1 front
      const note = this.pts[i].note
      let r: number, g: number, bl: number, rad: number
      if (note >= 0) {
        ;[r, g, bl] = rgb(this.groupColor.get(this.nodes[note].group) ?? '#6d4dff')
        rad = (2.6 + Math.min(2.4, Math.sqrt(this.nodes[note].degree) * 0.8)) * q.s * unit
      } else {
        const m = Math.max(0, Math.min(1, (q.x - (w / 2 - R)) / (2 * R)))
        r = Math.round(179 + (91 - 179) * m); g = Math.round(106 + (108 - 106) * m); bl = Math.round(247 + (255 - 247) * m)
        rad = 1.5 * q.s * unit
      }
      ctx.fillStyle = `rgba(${r},${g},${bl},${(note >= 0 ? 0.14 : 0.08) + front * 0.18})`
      ctx.beginPath(); ctx.arc(q.x, q.y, rad * 3, 0, 7); ctx.fill()
      ctx.fillStyle = `rgba(${r},${g},${bl},${0.35 + front * 0.65})`
      ctx.beginPath(); ctx.arc(q.x, q.y, rad, 0, 7); ctx.fill()
      if (i === this.focused || i === this.hovered) {
        ctx.strokeStyle = look.ring
        ctx.lineWidth = 2
        ctx.beginPath(); ctx.arc(q.x, q.y, rad * 3.2, 0, 7); ctx.stroke()
      }
    }

    // lights travelling along the net
    for (const p of this.pulses) {
      if (!this.reduced) p.t += dt * 0.0009
      if (p.t >= 1) { p.t = 0; p.a = p.b; const c = this.nb[p.a]; p.b = c.length ? c[(Math.random() * c.length) | 0] : p.a }
      const A = P[p.a], B = P[p.b]
      if (!A || !B) continue
      const x = A.x + (B.x - A.x) * p.t, y = A.y + (B.y - A.y) * p.t, rr = 12 * unit
      const gg = ctx.createRadialGradient(x, y, 0, x, y, rr)
      gg.addColorStop(0, 'rgba(255,255,255,.95)'); gg.addColorStop(0.3, 'rgba(179,106,247,.7)'); gg.addColorStop(1, 'rgba(91,108,255,0)')
      ctx.fillStyle = gg; ctx.beginPath(); ctx.arc(x, y, rr, 0, 7); ctx.fill()
    }

    this.drawLabels(unit)
  }

  /** Name pills for the busiest notes facing the viewer, plus the one picked. */
  private drawLabels(unit: number) {
    const { ctx } = this
    const look = LOOK[this.mode]
    const P = this.proj
    const picks = [...this.noteAt.values()]
      .filter((i) => P[i].z < -0.25)
      .sort((a, b) => this.nodes[this.pts[b].note].degree - this.nodes[this.pts[a].note].degree)
    if (this.focused >= 0) picks.unshift(this.focused) // the picked note always gets its label first
    ctx.font = `500 ${Math.round(Math.max(11, 12 * unit))}px ui-monospace, SFMono-Regular, Consolas, monospace`
    ctx.textBaseline = 'middle'
    const placed: [number, number, number, number][] = []
    let shown = 0
    for (const i of [...new Set(picks)]) {
      if (shown >= 3) break
      const q = P[i]
      const text = this.nodes[this.pts[i].note].id
      const tw = ctx.measureText(text).width
      const padX = 10, hgt = 26, dot = 8
      const right = q.x > this.w / 2
      const bw = tw + padX * 2 + dot + 8
      const bx = right ? q.x + 14 : q.x - 14 - bw
      const by = q.y - hgt / 2
      if (placed.some(([x, y, w2, h2]) => bx < x + w2 + 6 && bx + bw + 6 > x && by < y + h2 + 6 && by + hgt + 6 > y)) continue
      placed.push([bx, by, bw, hgt])
      shown++
      const alpha = Math.min(1, (-q.z - 0.25) * 4)
      ctx.globalAlpha = i === this.focused ? 1 : alpha
      ctx.fillStyle = look.label
      ctx.strokeStyle = look.labelBorder
      ctx.lineWidth = 1
      ctx.beginPath(); ctx.roundRect(bx, by, tw + padX * 2 + dot + 8, hgt, 9); ctx.fill(); ctx.stroke()
      ctx.fillStyle = this.groupColor.get(this.nodes[this.pts[i].note].group) ?? '#b36af7'
      ctx.beginPath(); ctx.arc(bx + padX + dot / 2, q.y, dot / 2, 0, 7); ctx.fill()
      ctx.fillStyle = look.labelInk
      ctx.fillText(text, bx + padX + dot + 8, q.y + 0.5)
      ctx.globalAlpha = 1
    }
  }

  // ---- input ----------------------------------------------------------------------------------
  private pick(x: number, y: number): number {
    let best = -1, bestD = 18 * 18
    for (const i of this.noteAt.values()) {
      const q = this.proj[i]
      if (!q || q.z > 0.35) continue // behind the sphere
      const d = (q.x - x) ** 2 + (q.y - y) ** 2
      if (d < bestD) { best = i; bestD = d }
    }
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
    this.onHover?.(i >= 0 ? this.nodes[this.pts[i].note].id : null, x, y)
  }

  private onUp = (e: PointerEvent) => {
    const d = this.drag
    this.drag = null
    this.canvas.style.cursor = 'grab'
    if (d && !d.moved) {
      const { x, y } = this.local(e)
      const i = this.pick(x, y)
      if (i >= 0) this.onSelect?.(this.nodes[this.pts[i].note].id)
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
