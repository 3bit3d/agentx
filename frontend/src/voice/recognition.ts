// The browser's own speech recognition (Chrome, Edge, Safari). Used for live text while you talk, and as the only
// ear when the server has none. Any failure just means no live text; it never stops a recording.

interface Rec {
  lang: string; continuous: boolean; interimResults: boolean
  onresult: ((e: { resultIndex: number; results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }) => void) | null
  onerror: ((e: { error: string }) => void) | null
  onend: (() => void) | null
  start(): void; stop(): void; abort(): void
}

type RecCtor = new () => Rec
const Ctor = (): RecCtor | undefined => (window as unknown as { SpeechRecognition?: RecCtor; webkitSpeechRecognition?: RecCtor }).SpeechRecognition
  ?? (window as unknown as { webkitSpeechRecognition?: RecCtor }).webkitSpeechRecognition

export const browserCanRecognize = () => !!Ctor()

export class LiveText {
  private rec?: Rec
  private final = ''
  private interim = ''
  private on = false
  error = ''
  onText?: (text: string) => void

  start(langTag: string) {
    const C = Ctor()
    if (!C) return
    this.final = ''
    this.interim = ''
    this.error = ''
    this.on = true
    const rec = new C()
    rec.lang = langTag
    rec.continuous = true
    rec.interimResults = true
    rec.onresult = (e) => {
      let interim = ''
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const r = e.results[i]
        if (r.isFinal) this.final = `${this.final} ${r[0].transcript}`.trim()
        else interim += r[0].transcript
      }
      this.interim = interim
      this.onText?.(this.text)
    }
    rec.onerror = (e) => { if (e.error !== 'no-speech' && e.error !== 'aborted') this.error = e.error }
    rec.onend = () => {  // Chrome ends a session after a pause; keep listening while we are on
      if (this.on && !this.error) { try { rec.start() } catch { /* already started */ } }
    }
    try { rec.start(); this.rec = rec } catch (e) { this.error = String(e) }
  }

  get text() { return `${this.final} ${this.interim}`.trim() }

  /** Stop and return everything heard. */
  stop(): string {
    this.on = false
    try { this.rec?.stop() } catch { /* not running */ }
    this.rec = undefined
    return this.text
  }

  clear() { this.final = ''; this.interim = '' }
}
