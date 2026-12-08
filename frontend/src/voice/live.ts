// Audio for live calls: the microphone as 16-bit PCM chunks at the rate the voice model wants, and gapless
// playback of the PCM it sends back, which can be cut off at once when the owner talks over it.

const WORKLET = `
class Tap extends AudioWorkletProcessor {
  process(inputs) {
    const ch = inputs[0] && inputs[0][0]
    if (ch) this.port.postMessage(ch.slice(0))
    return true
  }
}
registerProcessor('agentx-tap', Tap)
`

export class LiveMic {
  private ctx: AudioContext | null = null
  private stream: MediaStream | null = null
  private node: AudioWorkletNode | null = null
  private pending: Float32Array[] = []
  private size = 0
  muted = false

  /** Calls `onChunk` about every 100 ms with PCM16 at `rate`, and `onLevel` with 0..1. */
  async start(rate: number, onChunk: (pcm: ArrayBuffer) => void, onLevel: (v: number) => void) {
    this.stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 } })
    this.ctx = new AudioContext({ sampleRate: rate })  // the browser resamples the microphone to this rate
    const url = URL.createObjectURL(new Blob([WORKLET], { type: 'text/javascript' }))
    await this.ctx.audioWorklet.addModule(url)
    URL.revokeObjectURL(url)
    const src = this.ctx.createMediaStreamSource(this.stream)
    this.node = new AudioWorkletNode(this.ctx, 'agentx-tap')
    const every = Math.round(rate / 10)
    this.node.port.onmessage = (e: MessageEvent<Float32Array>) => {
      const f = this.muted ? new Float32Array(e.data.length) : e.data
      this.pending.push(f)
      this.size += f.length
      if (this.size < every) return
      const pcm = new Int16Array(this.size)
      let i = 0, peak = 0
      for (const part of this.pending) for (const s of part) {
        const v = Math.max(-1, Math.min(1, s))
        peak = Math.max(peak, Math.abs(v))
        pcm[i++] = v < 0 ? v * 0x8000 : v * 0x7fff
      }
      this.pending = []
      this.size = 0
      onLevel(Math.min(1, peak * 2))
      onChunk(pcm.buffer)
    }
    src.connect(this.node)
  }

  stop() {
    this.node?.disconnect()
    this.stream?.getTracks().forEach((tr) => tr.stop())
    this.ctx?.close().catch(() => undefined)
    this.ctx = null
  }
}

export class LivePlayer {
  private ctx: AudioContext
  private next = 0
  private playing = new Set<AudioBufferSourceNode>()
  private rate: number

  constructor(rate: number) {
    this.rate = rate
    this.ctx = new AudioContext({ sampleRate: rate })
  }

  get busy() { return this.playing.size > 0 }

  play(data: ArrayBuffer) {
    const pcm = new Int16Array(data)
    if (!pcm.length) return
    const buf = this.ctx.createBuffer(1, pcm.length, this.rate)
    const ch = buf.getChannelData(0)
    for (let i = 0; i < pcm.length; i++) ch[i] = pcm[i] / 0x8000
    const src = this.ctx.createBufferSource()
    src.buffer = buf
    src.connect(this.ctx.destination)
    this.next = Math.max(this.next, this.ctx.currentTime + 0.03)
    src.start(this.next)
    this.next += buf.duration
    this.playing.add(src)
    src.onended = () => this.playing.delete(src)
  }

  /** Stop at once and drop what is queued. */
  flush() {
    for (const s of this.playing) { try { s.stop() } catch { /* already ended */ } }
    this.playing.clear()
    this.next = 0
  }

  close() {
    this.flush()
    this.ctx.close().catch(() => undefined)
  }
}
