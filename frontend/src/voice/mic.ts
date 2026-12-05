// Microphone capture as raw PCM, kept as WAV. Raw samples (not MediaRecorder) let a voice call keep the half second
// before speech was detected, so the first word is never clipped, and WAV decodes everywhere on the server.

const WORKLET = `
class AgentXMic extends AudioWorkletProcessor {
  constructor() { super(); this.buf = new Float32Array(1024); this.n = 0 }
  process(inputs) {
    const ch = inputs[0] && inputs[0][0]
    if (ch) for (let i = 0; i < ch.length; i++) {
      this.buf[this.n++] = ch[i]
      if (this.n === this.buf.length) { this.port.postMessage(this.buf.slice(0)); this.n = 0 }
    }
    return true
  }
}
registerProcessor('agentx-mic', AgentXMic)
`

export class MicError extends Error {}

/** Explains why the mic could not open, in words the owner can act on. */
function micMessage(e: unknown): string {
  const name = (e as DOMException)?.name
  if (!window.isSecureContext) return 'Trình duyệt chỉ cho dùng micro trên https hoặc localhost.'
  if (name === 'NotAllowedError' || name === 'SecurityError') return 'Trình duyệt đang chặn micro. Bấm biểu tượng ổ khoá trên thanh địa chỉ để cho phép.'
  if (name === 'NotFoundError' || name === 'OverconstrainedError') return 'Không tìm thấy micro nào.'
  if (name === 'NotReadableError') return 'Micro đang bị ứng dụng khác dùng.'
  return `Không mở được micro: ${(e as Error)?.message ?? e}`
}

export class Mic {
  private ctx?: AudioContext
  private stream?: MediaStream
  private node?: AudioWorkletNode
  private pre: Float32Array[] = []
  private rec: Float32Array[] | null = null
  private preBlocks = 1
  rate = 48000
  /** Called for every ~20 ms block with its loudness (RMS, 0..1). */
  onLevel?: (rms: number) => void

  async open() {
    if (!navigator.mediaDevices?.getUserMedia) throw new MicError(micMessage(null))
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } })
    } catch (e) { throw new MicError(micMessage(e)) }
    this.ctx = new AudioContext()
    this.rate = this.ctx.sampleRate
    this.preBlocks = Math.ceil((this.rate * 0.6) / 1024)  // 600 ms kept before speech starts
    const url = URL.createObjectURL(new Blob([WORKLET], { type: 'application/javascript' }))
    try { await this.ctx.audioWorklet.addModule(url) } finally { URL.revokeObjectURL(url) }
    const source = this.ctx.createMediaStreamSource(this.stream)
    this.node = new AudioWorkletNode(this.ctx, 'agentx-mic')
    const mute = this.ctx.createGain()
    mute.gain.value = 0
    source.connect(this.node).connect(mute).connect(this.ctx.destination)
    this.node.port.onmessage = (e: MessageEvent<Float32Array>) => {
      const block = e.data
      let sum = 0
      for (let i = 0; i < block.length; i++) sum += block[i] * block[i]
      if (this.rec) this.rec.push(block)
      else { this.pre.push(block); if (this.pre.length > this.preBlocks) this.pre.shift() }
      this.onLevel?.(Math.sqrt(sum / block.length))
    }
    if (this.ctx.state === 'suspended') await this.ctx.resume()
  }

  get recording() { return this.rec !== null }
  /** Seconds recorded so far. */
  get seconds() { return this.rec ? (this.rec.length * 1024) / this.rate : 0 }

  /** Start keeping audio, including what was heard just before (withPreRoll). */
  start(withPreRoll = true) { this.rec = withPreRoll ? [...this.pre] : []; this.pre = [] }

  /** Stop keeping audio and return it as 16 kHz mono WAV, or null if nothing was kept. */
  stop(): Blob | null {
    const blocks = this.rec
    this.rec = null
    if (!blocks?.length) return null
    return toWav(downsample(blocks, this.rate, 16000), 16000)
  }

  discard() { this.rec = null }

  close() {
    this.rec = null
    this.node?.port.close()
    this.stream?.getTracks().forEach((tr) => tr.stop())
    this.ctx?.close().catch(() => {})
    this.ctx = undefined
  }
}

function downsample(blocks: Float32Array[], from: number, to: number): Float32Array {
  const total = blocks.reduce((n, b) => n + b.length, 0)
  const all = new Float32Array(total)
  let o = 0
  for (const b of blocks) { all.set(b, o); o += b.length }
  if (from === to) return all
  const ratio = from / to
  const out = new Float32Array(Math.floor(total / ratio))
  for (let i = 0; i < out.length; i++) {  // average each window: a cheap low-pass that avoids aliasing hiss
    const a = Math.floor(i * ratio), b = Math.min(total, Math.floor((i + 1) * ratio))
    let s = 0
    for (let j = a; j < b; j++) s += all[j]
    out[i] = s / Math.max(1, b - a)
  }
  return out
}

function toWav(samples: Float32Array, rate: number): Blob {
  const buf = new ArrayBuffer(44 + samples.length * 2)
  const v = new DataView(buf)
  const str = (o: number, s: string) => { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)) }
  str(0, 'RIFF'); v.setUint32(4, 36 + samples.length * 2, true); str(8, 'WAVE'); str(12, 'fmt ')
  v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true); v.setUint32(24, rate, true)
  v.setUint32(28, rate * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true); str(36, 'data')
  v.setUint32(40, samples.length * 2, true)
  for (let i = 0; i < samples.length; i++) {
    const x = Math.max(-1, Math.min(1, samples[i]))
    v.setInt16(44 + i * 2, x < 0 ? x * 0x8000 : x * 0x7fff, true)
  }
  return new Blob([buf], { type: 'audio/wav' })
}

/**
 * Decides when someone starts and stops talking from loudness alone. The noise floor adapts to the room;
 * while the assistant is speaking the bar is raised above its own echo, so it does not interrupt itself.
 */
export class TurnDetector {
  floor = 0.004
  private loud = 0
  private quiet = 0
  speaking = false
  echo = 0  // loudness heard while our own voice plays
  silenceMs = 1100
  private blockMs: number
  constructor(blockMs: number) { this.blockMs = blockMs }

  threshold() { return Math.max(this.floor * 3, 0.012, this.echo * 1.8) }

  /** Feed one block; returns 'start' or 'end' when a turn begins or ends. */
  push(rms: number): 'start' | 'end' | null {
    const th = this.threshold()
    if (!this.speaking) {
      if (rms > th) this.loud += this.blockMs
      else { this.loud = 0; this.floor = this.floor * 0.97 + Math.min(rms, 0.05) * 0.03 }
      if (this.loud >= 160) { this.speaking = true; this.quiet = 0; return 'start' }
      return null
    }
    if (rms < th * 0.7) this.quiet += this.blockMs
    else this.quiet = 0
    if (this.quiet >= this.silenceMs) { this.speaking = false; this.loud = 0; return 'end' }
    return null
  }

  reset() { this.speaking = false; this.loud = 0; this.quiet = 0 }
}
