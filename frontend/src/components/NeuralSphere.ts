// Glowing "neural sphere": a bright core, hundreds of wavy filaments radiating out, a glowing dot at
// each tip. Every note of the brain is one tip (bigger when it has more links); extra ambient
// filaments keep the sphere dense even for a small brain. Wikilinks are drawn as arcs between tips.
import * as THREE from 'three'
import { OrbitControls } from 'three/addons/controls/OrbitControls.js'
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js'
import { RenderPass } from 'three/addons/postprocessing/RenderPass.js'
import { UnrealBloomPass } from 'three/addons/postprocessing/UnrealBloomPass.js'
import { OutputPass } from 'three/addons/postprocessing/OutputPass.js'

export interface SphereNode { id: string; label: string; group: string; degree: number }
export interface SphereLink { source: string; target: string }

const SEGMENTS = 28
const RADIUS = 10
export type SphereMode = 'light' | 'dark'

/** Dark: glowing light on black (additive + bloom). Light: solid ink on the page colour (normal blending, no bloom). */
const LOOK = {
  dark: {
    clear: 0x000000, bloom: true, palette: ['#b9a4ff', '#9f8bff', '#d4b8ff', '#8f9cff', '#c79bff', '#ffb8e6', '#a5b4ff'],
    core: [[3.2, 0.9, 0xfff0ff], [8, 0.35, 0xc8a8ff], [18, 0.1, 0x7e63ff]] as [number, number, number][],
    filament: 0xa08cff, filamentOpacity: 0.3, ambientOpacity: [0.08, 0.14], ambientTip: '#e9dcff', blob: 0xffc9ef,
    link: 0xffb3ec, linkOpacity: 0.5, highlight: 0xffffff, tipCenter: [1, 1, 1],
  },
  light: {
    clear: 0xf8f9fa, bloom: false, palette: ['#6d4dff', '#5a3ee6', '#8a5cf6', '#4f63e8', '#9b4dd8', '#d9468f', '#5b6cff'],
    core: [[3.2, 0.95, 0x6d4dff], [8, 0.28, 0x8a6cff], [18, 0.08, 0x9d8bff]] as [number, number, number][],
    filament: 0x6a55e0, filamentOpacity: 0.26, ambientOpacity: [0.07, 0.12], ambientTip: '#9d8bf0', blob: 0xd9468f,
    link: 0xd9468f, linkOpacity: 0.45, highlight: 0x4680ff, tipCenter: [0.25, 0.15, 0.6],
  },
}

function rand(seed: number) {
  // deterministic so the same brain always looks the same
  let s = seed >>> 0
  return () => {
    s = (s + 0x6d2b79f5) >>> 0
    let t = s
    t = Math.imul(t ^ (t >>> 15), t | 1)
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61)
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

function hash(text: string) {
  let h = 2166136261
  for (let i = 0; i < text.length; i++) h = Math.imul(h ^ text.charCodeAt(i), 16777619)
  return h >>> 0
}

function glowTexture(): THREE.Texture {
  const c = document.createElement('canvas')
  c.width = c.height = 128
  const g = c.getContext('2d')!
  const grd = g.createRadialGradient(64, 64, 0, 64, 64, 64)
  grd.addColorStop(0, 'rgba(255,255,255,1)')
  grd.addColorStop(0.18, 'rgba(255,230,255,0.85)')
  grd.addColorStop(0.45, 'rgba(170,140,255,0.28)')
  grd.addColorStop(1, 'rgba(120,90,255,0)')
  g.fillStyle = grd
  g.fillRect(0, 0, 128, 128)
  const tex = new THREE.CanvasTexture(c)
  tex.colorSpace = THREE.SRGBColorSpace
  return tex
}

interface Filament {
  base: Float32Array // rest positions, SEGMENTS * 3
  normal: THREE.Vector3
  binormal: THREE.Vector3
  phase: number
  speed: number
  amp: number
  geom: THREE.BufferGeometry
}

export class NeuralSphere {
  private renderer: THREE.WebGLRenderer
  private scene = new THREE.Scene()
  private camera: THREE.PerspectiveCamera
  private controls: OrbitControls
  private composer: EffectComposer
  private root = new THREE.Group()
  private filaments: Filament[] = []
  private tips: THREE.Points | null = null
  private tipIds: string[] = []
  private tipPositions: THREE.Vector3[] = []
  private highlight: THREE.Sprite
  private raycaster = new THREE.Raycaster()
  private pointer = new THREE.Vector2(9, 9)
  private frame = 0
  private clock = new THREE.Clock()
  private resizeObs: ResizeObserver
  autoRotate = true
  onHover?: (id: string | null, x: number, y: number) => void
  onSelect?: (id: string) => void

  private host: HTMLElement
  private mode: SphereMode
  private bloom: UnrealBloomPass
  private last: [SphereNode[], SphereLink[], number] | null = null

  /** `interactive: false` makes it a picture: no dragging, zooming or picking, so the page scrolls over it. */
  constructor(host: HTMLElement, mode: SphereMode = 'dark', { interactive = true, distance = 30 } = {}) {
    this.host = host
    this.mode = mode
    const { clientWidth: w, clientHeight: h } = host
    this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false })
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2))
    this.renderer.setSize(w, h)
    this.renderer.setClearColor(LOOK[mode].clear)
    host.appendChild(this.renderer.domElement)

    this.camera = new THREE.PerspectiveCamera(55, w / h, 0.1, 500)
    this.camera.position.set(0, 0, distance)
    this.controls = new OrbitControls(this.camera, this.renderer.domElement)
    this.controls.enabled = interactive
    this.controls.enableDamping = true
    this.controls.dampingFactor = 0.06
    this.controls.minDistance = 8
    this.controls.maxDistance = 80
    this.controls.enablePan = false

    this.composer = new EffectComposer(this.renderer)
    this.composer.addPass(new RenderPass(this.scene, this.camera))
    this.bloom = new UnrealBloomPass(new THREE.Vector2(w, h), 0.75, 0.35, 0.18)
    this.bloom.enabled = LOOK[mode].bloom
    this.composer.addPass(this.bloom)
    this.composer.addPass(new OutputPass())

    this.scene.add(this.root)
    const tex = glowTexture()
    // the bright core and its wide halo
    for (const [scale, opacity, color] of LOOK[mode].core) {
      const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, color, transparent: true, opacity, blending: this.blending, depthWrite: false }))
      s.scale.setScalar(scale)
      this.root.add(s)
    }
    this.highlight = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, color: LOOK[mode].highlight, transparent: true, opacity: 0, blending: this.blending, depthWrite: false }))
    this.highlight.scale.setScalar(3.2)
    this.root.add(this.highlight)

    if (interactive) {
      this.renderer.domElement.addEventListener('pointermove', this.onPointerMove)
      this.renderer.domElement.addEventListener('click', this.onClick)
    }
    this.resizeObs = new ResizeObserver(() => this.resize())
    this.resizeObs.observe(host)
    this.loop()
  }

  private get blending() {
    return this.mode === 'light' ? THREE.NormalBlending : THREE.AdditiveBlending
  }

  /** Follow the app's light/dark theme without rebuilding the scene from scratch. */
  setMode(mode: SphereMode) {
    if (mode === this.mode) return
    this.mode = mode
    const look = LOOK[mode]
    this.renderer.setClearColor(look.clear)
    this.bloom.enabled = look.bloom
    look.core.forEach(([, opacity, color], i) => {
      const m = (this.root.children[i] as THREE.Sprite).material as THREE.SpriteMaterial
      m.color.set(color); m.opacity = opacity; m.blending = this.blending; m.needsUpdate = true
    })
    const hm = this.highlight.material as THREE.SpriteMaterial
    hm.color.set(look.highlight); hm.blending = this.blending; hm.needsUpdate = true
    if (this.last) this.setData(...this.last)
  }

  setData(nodes: SphereNode[], links: SphereLink[], ambient = 650) {
    this.last = [nodes, links, ambient]
    this.clearData()
    const look = LOOK[this.mode]
    const PALETTE = look.palette
    const tex = glowTexture()
    const filamentMat = new THREE.LineBasicMaterial({ color: look.filament, transparent: true, opacity: look.filamentOpacity, blending: this.blending, depthWrite: false })
    const groups = [...new Set(nodes.map((n) => n.group))]
    const total = nodes.length + ambient
    const golden = Math.PI * (3 - Math.sqrt(5))
    const tipPos: number[] = []
    const tipCol: number[] = []
    const tipSize: number[] = []
    const byId = new Map<string, THREE.Vector3>()

    for (let i = 0; i < total; i++) {
      const isNote = i < nodes.length
      const r = rand(isNote ? hash(nodes[i].id) : i * 7919 + 13)
      // even spread on a sphere (fibonacci), jittered, at a varied distance from the core
      const k = isNote ? i * (total / Math.max(nodes.length, 1)) : i
      const y = 1 - ((k % total) / (total - 1)) * 2
      const rad = Math.sqrt(1 - y * y)
      const theta = golden * k + r() * 0.6
      const dir = new THREE.Vector3(Math.cos(theta) * rad, y, Math.sin(theta) * rad).normalize()
      const dist = isNote ? RADIUS * (0.62 + 0.38 * r()) - Math.min(nodes[i].degree, 8) * 0.25 : RADIUS * (0.55 + 0.75 * r())
      const tip = dir.clone().multiplyScalar(dist)

      // wavy filament from the core to the tip
      const normal = new THREE.Vector3().crossVectors(dir, Math.abs(dir.y) < 0.9 ? new THREE.Vector3(0, 1, 0) : new THREE.Vector3(1, 0, 0)).normalize()
      const binormal = new THREE.Vector3().crossVectors(dir, normal).normalize()
      const waves = 3 + r() * 4
      const wobble = 0.6 + r() * 1.4
      const base = new Float32Array(SEGMENTS * 3)
      for (let s = 0; s < SEGMENTS; s++) {
        const t = s / (SEGMENTS - 1)
        const p = dir.clone().multiplyScalar(dist * t)
        const env = Math.sin(Math.PI * Math.min(t * 1.1, 1)) * wobble
        p.addScaledVector(normal, Math.sin(t * Math.PI * waves + r()) * env)
        p.addScaledVector(binormal, Math.cos(t * Math.PI * waves * 0.7) * env * 0.6)
        base.set([p.x, p.y, p.z], s * 3)
      }
      const geom = new THREE.BufferGeometry()
      geom.setAttribute('position', new THREE.BufferAttribute(base.slice(), 3))
      const line = new THREE.Line(geom, isNote ? filamentMat : filamentMat.clone())
      if (!isNote) (line.material as THREE.LineBasicMaterial).opacity = look.ambientOpacity[0] + r() * look.ambientOpacity[1]
      this.root.add(line)
      this.filaments.push({ base, normal, binormal, phase: r() * Math.PI * 2, speed: 0.4 + r() * 0.8, amp: 0.15 + r() * 0.35, geom })

      tipPos.push(tip.x, tip.y, tip.z)
      const color = new THREE.Color(isNote ? PALETTE[groups.indexOf(nodes[i].group) % PALETTE.length] : look.ambientTip)
      tipCol.push(color.r, color.g, color.b)
      tipSize.push(isNote ? 0.85 + Math.min(nodes[i].degree, 10) * 0.12 : 0.3 + r() * 0.4)
      if (isNote) {
        // without bloom (light mode) a point stays a couple of pixels wide, so each note also gets a coloured dot
        if (this.mode === 'light') {
          const dot = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, color, transparent: true, opacity: 0.95, depthWrite: false }))
          dot.position.copy(tip)
          dot.scale.setScalar(1.05 + Math.min(nodes[i].degree, 10) * 0.1)
          this.root.add(dot)
        }
        this.tipIds.push(nodes[i].id)
        this.tipPositions.push(tip)
        byId.set(nodes[i].id, tip)
      }
      // a few soft blobs like the reference video
      if (!isNote && r() > 0.955) {
        const blob = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, color: look.blob, transparent: true, opacity: this.mode === 'light' ? 0.25 : 0.55, blending: this.blending, depthWrite: false }))
        blob.position.copy(tip)
        blob.scale.setScalar(1.2 + r() * 1.6)
        this.root.add(blob)
      }
    }

    const tipGeom = new THREE.BufferGeometry()
    tipGeom.setAttribute('position', new THREE.Float32BufferAttribute(tipPos, 3))
    tipGeom.setAttribute('color', new THREE.Float32BufferAttribute(tipCol, 3))
    tipGeom.setAttribute('size', new THREE.Float32BufferAttribute(tipSize, 1))
    const tipMat = new THREE.ShaderMaterial({
      uniforms: { scale: { value: this.renderer.getPixelRatio() * 38 }, center: { value: new THREE.Vector3(...look.tipCenter) }, hard: { value: this.mode === 'light' ? 1 : 0 } },
      vertexShader: `attribute float size; varying vec3 vColor; uniform float scale;
        void main(){ vColor = color; vec4 mv = modelViewMatrix * vec4(position,1.0);
        gl_PointSize = size * scale / -mv.z; gl_Position = projectionMatrix * mv; }`,
      // dark: soft glow that bloom spreads; light: a crisper dot, since there is no bloom to make it visible
      fragmentShader: `varying vec3 vColor; uniform vec3 center; uniform float hard;
        void main(){ float d = length(gl_PointCoord - 0.5); if (d > 0.5) discard;
        float a = mix(smoothstep(0.5, 0.0, d), smoothstep(0.5, 0.3, d), hard);
        gl_FragColor = vec4(mix(vColor, center, a * a * (1.0 - hard * 0.6)), a); }`,
      vertexColors: true, transparent: true, depthWrite: false, blending: this.blending,
    })
    this.tips = new THREE.Points(tipGeom, tipMat)
    this.root.add(this.tips)

    // wikilinks: arcs that bow toward the core
    const linkMat = new THREE.LineBasicMaterial({ color: look.link, transparent: true, opacity: look.linkOpacity, blending: this.blending, depthWrite: false })
    for (const l of links) {
      const a = byId.get(l.source)
      const b = byId.get(l.target)
      if (!a || !b) continue
      const mid = a.clone().add(b).multiplyScalar(0.32)
      const curve = new THREE.QuadraticBezierCurve3(a, mid, b)
      this.root.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(curve.getPoints(24)), linkMat))
    }
  }

  focus(id: string | null) {
    const i = id ? this.tipIds.indexOf(id) : -1
    const mat = this.highlight.material as THREE.SpriteMaterial
    if (i < 0) { mat.opacity = 0; return }
    this.highlight.position.copy(this.tipPositions[i])
    mat.opacity = 1
  }

  private clearData() {
    for (const f of this.filaments) f.geom.dispose()
    this.filaments = []
    this.tipIds = []
    this.tipPositions = []
    const keep = this.root.children.slice(0, 4) // core sprites + highlight
    for (const child of [...this.root.children]) {
      if (keep.includes(child)) continue
      this.root.remove(child)
      const m = child as THREE.Mesh
      m.geometry?.dispose()
    }
    this.tips = null
  }

  private onPointerMove = (e: PointerEvent) => {
    const rect = this.renderer.domElement.getBoundingClientRect()
    this.pointer.set(((e.clientX - rect.left) / rect.width) * 2 - 1, -((e.clientY - rect.top) / rect.height) * 2 + 1)
    const id = this.pick()
    this.renderer.domElement.style.cursor = id ? 'pointer' : 'grab'
    this.onHover?.(id, e.clientX - rect.left, e.clientY - rect.top)
  }

  private onClick = () => {
    const id = this.pick()
    if (id) this.onSelect?.(id)
  }

  private pick(): string | null {
    if (!this.tips || !this.tipIds.length) return null
    this.raycaster.setFromCamera(this.pointer, this.camera)
    this.raycaster.params.Points = { threshold: 0.45 }
    const hit = this.raycaster.intersectObject(this.tips).find((h) => (h.index ?? Infinity) < this.tipIds.length)
    return hit ? this.tipIds[hit.index!] : null
  }

  private resize() {
    const { clientWidth: w, clientHeight: h } = this.host
    if (!w || !h) return
    this.camera.aspect = w / h
    this.camera.updateProjectionMatrix()
    this.renderer.setSize(w, h)
    this.composer.setSize(w, h)
  }

  private loop = () => {
    this.frame = requestAnimationFrame(this.loop)
    const t = this.clock.getElapsedTime()
    if (this.autoRotate) {
      this.root.rotation.y = t * 0.06
      this.root.rotation.x = Math.sin(t * 0.05) * 0.15
    }
    // let every filament sway; the motion grows toward the tip so the core stays still
    for (const f of this.filaments) {
      const arr = f.geom.attributes.position.array as Float32Array
      for (let s = 1; s < SEGMENTS; s++) {
        const k = s / (SEGMENTS - 1)
        const w = Math.sin(t * f.speed + f.phase + k * 4) * f.amp * k
        const i = s * 3
        arr[i] = f.base[i] + f.normal.x * w + f.binormal.x * w * 0.5
        arr[i + 1] = f.base[i + 1] + f.normal.y * w + f.binormal.y * w * 0.5
        arr[i + 2] = f.base[i + 2] + f.normal.z * w + f.binormal.z * w * 0.5
      }
      f.geom.attributes.position.needsUpdate = true
    }
    const pulse = 1 + Math.sin(t * 1.6) * 0.04
    this.root.children[0].scale.setScalar(9 * pulse)
    this.controls.update()
    this.composer.render()
  }

  dispose() {
    cancelAnimationFrame(this.frame)
    this.resizeObs.disconnect()
    this.renderer.domElement.removeEventListener('pointermove', this.onPointerMove)
    this.renderer.domElement.removeEventListener('click', this.onClick)
    this.clearData()
    this.controls.dispose()
    this.composer.dispose()
    this.renderer.dispose()
    this.renderer.domElement.remove()
  }
}
