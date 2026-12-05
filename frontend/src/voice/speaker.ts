// Reads text aloud through the server voice (Edge or OpenAI), one chunk at a time with the next one fetched while
// the current one plays. If the server voice is off or fails, the browser's own voice takes over.
import { http } from '../api/client'

const CODE = /```[\s\S]*?(```|$)/g
const CARD = /```agentx[\s\S]*?(```|$)/g
const SENTENCE_END = /^([.!?…;]\s|\n)/

type State = 'idle' | 'loading' | 'playing'

/** Rough cleanup so the split points are sentences of speech, not markup. The server cleans each chunk fully. */
export function roughSpeech(text: string): string {
  return text.replace(CARD, ' ').replace(CODE, ' ').replace(/!\[[^\]]*\]\([^)]*\)/g, ' ').replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
}

export class Speaker {
  private queue: string[] = []
  private audio = new Audio()
  private ahead = new Map<string, Promise<string | null>>()
  private gen = 0
  private running = false
  private urls: string[] = []
  state: State = 'idle'
  engine: 'server' | 'browser' = 'server'
  rate = 1.1
  onState?: (s: State) => void
  onError?: (message: string) => void

  private set(s: State) { this.state = s; this.onState?.(s) }

  /** Add text to say after what is already queued. */
  say(text: string) {
    const parts = splitChunks(text)
    if (!parts.length) return
    this.queue.push(...parts)
    if (this.engine === 'server') this.prefetch(this.queue[0])
    if (!this.running) void this.run()
  }

  /** True while something is queued or playing. */
  get busy() { return this.running }

  stop() {
    this.gen++
    this.queue = []
    this.ahead.clear()
    this.audio.pause()
    this.audio.removeAttribute('src')
    if ('speechSynthesis' in window) window.speechSynthesis.cancel()
    this.urls.forEach((u) => URL.revokeObjectURL(u))
    this.urls = []
    this.running = false
    this.set('idle')
  }

  /** Resolves once everything queued has been said (or stop() was called). */
  async drained(): Promise<void> {
    while (this.running) await new Promise((r) => setTimeout(r, 80))
  }

  private prefetch(text?: string) {
    if (!text || this.ahead.has(text)) return
    const p = http.post('/voice/tts', { text, rate: this.rate }, { responseType: 'blob', timeout: 20000 })
      .then((r) => { const u = URL.createObjectURL(r.data as Blob); this.urls.push(u); return u })
      .catch((e: Error) => { this.onError?.(e.message); return null })
    this.ahead.set(text, p)
  }

  private async run() {
    const gen = this.gen
    this.running = true
    while (this.queue.length && gen === this.gen) {
      const text = this.queue.shift()!
      if (this.engine === 'server') {
        this.prefetch(text)
        if (this.state !== 'playing') this.set('loading')
        const url = await this.ahead.get(text)
        this.ahead.delete(text)
        if (gen !== this.gen) return
        this.prefetch(this.queue[0])  // fetch the next chunk while this one plays
        if (url) { await this.play(url, gen); continue }
      }
      await this.browserSay(text, gen)  // no server voice, or it failed for this chunk
    }
    if (gen === this.gen) { this.running = false; this.set('idle') }
  }

  private play(url: string, gen: number): Promise<void> {
    return new Promise((resolve) => {
      if (gen !== this.gen) return resolve()
      const done = () => { this.audio.onended = this.audio.onerror = null; resolve() }
      this.audio.onended = done
      this.audio.onerror = done
      this.audio.src = url
      this.set('playing')
      this.audio.play().catch(done)  // autoplay blocked: skip rather than hang
    })
  }

  private browserSay(text: string, gen: number): Promise<void> {
    return new Promise((resolve) => {
      if (!('speechSynthesis' in window) || gen !== this.gen) return resolve()
      const u = new SpeechSynthesisUtterance(text)
      const vi = /[ăâđêôơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]/i.test(text)
      u.lang = vi ? 'vi-VN' : 'en-US'
      const voice = window.speechSynthesis.getVoices().find((v) => v.lang.toLowerCase().startsWith(vi ? 'vi' : 'en'))
      if (voice) u.voice = voice
      u.rate = this.rate
      u.onend = u.onerror = () => resolve()
      this.set('playing')
      window.speechSynthesis.speak(u)
    })
  }
}

/** Sentence-sized chunks; the first one short so speech starts quickly. */
export function splitChunks(text: string): string[] {
  const clean = roughSpeech(text).replace(/\s+\n/g, '\n').trim()
  if (!clean) return []
  const sentences = clean.split(/(?<=[.!?…;])\s+|\n+/).map((s) => s.trim()).filter((s) => /[\p{L}\p{N}]/u.test(s))
  const out: string[] = []
  for (const s of sentences) {
    const last = out[out.length - 1]
    if (last !== undefined && (out.length > 1 ? last.length + s.length < 380 : last.length < 40 && last.length + s.length < 160)) out[out.length - 1] = `${last} ${s}`
    else out.push(s)
  }
  return out
}

/**
 * Takes a growing answer as it streams in and hands back only the whole sentences not yet given out,
 * so speaking can start before the answer is finished.
 */
export class SentenceFeed {
  private said = 0
  /** New complete sentences in `full` since the last call. A period must be followed by a space, so "1.5" mid-stream is not an end. */
  next(full: string): string {
    let end = -1
    for (let i = full.length - 2; i >= this.said; i--) {
      if (SENTENCE_END.test(full.slice(i, i + 2)) && !insideCode(full, i)) { end = i + 1; break }
    }
    if (end <= this.said) return ''
    const out = roughSpeech(full.slice(this.said, end))
    this.said = end
    return out
  }
  /** Whatever is left once the answer is complete. */
  rest(full: string): string {
    const out = roughSpeech(full.slice(this.said))
    this.said = full.length
    return out
  }
  reset() { this.said = 0 }
}

function insideCode(text: string, upTo: number): boolean {
  return ((text.slice(0, upTo).match(/```/g) ?? []).length % 2) === 1
}

let shared: Speaker | null = null
/** The one speaker for "read aloud" buttons, so starting one reading stops the other. */
export function sharedSpeaker(): Speaker {
  shared ??= new Speaker()
  return shared
}
