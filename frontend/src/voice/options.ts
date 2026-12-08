import { useQuery } from '@tanstack/react-query'
import { api, http } from '../api/client'
import { lang } from '../i18n'

export interface VoiceDef { id: string; name: string; lang: 'vi' | 'en' | 'multi'; gender: 'female' | 'male' }
export interface VoiceSettings {
  ear: 'auto' | 'local' | 'groq' | 'openai' | 'gemini' | 'browser'
  lang: 'vi' | 'en' | 'auto'
  tts: 'edge' | 'openai' | 'elevenlabs' | 'browser'
  voice: string
  gender: 'female' | 'male'
  rate: number
  local_model: string
  auto_send: boolean
  telegram_reply: boolean
  call_mode: 'turns' | 'realtime'
  rt_provider: 'openai' | 'gemini'
  rt_model_openai: string
  rt_model_gemini: string
  rt_voice_openai: string
  rt_voice_gemini: string
}
export interface RealtimeDef { id: 'openai' | 'gemini'; name: string; models: string[]; voices: string[]; ready: boolean }
export interface VoiceOptions {
  settings: VoiceSettings
  ears: { id: string; name: string }[]
  active_ear: string
  keys: Record<'groq' | 'openai' | 'gemini' | 'elevenlabs', boolean>
  local: { installed: boolean; model: string; model_ready: boolean; state: string; error: string }
  voices: { edge: VoiceDef[]; openai: VoiceDef[]; elevenlabs: (VoiceDef & { category?: string })[] }
  eleven_model: string
  eleven_models: { id: string; vi: boolean }[]
  models: string[]
  realtime: RealtimeDef[]
}

export const useVoiceOptions = () => useQuery({
  queryKey: ['voice-options'], queryFn: () => api.get<VoiceOptions>('/voice/options'), staleTime: 60_000,
  // while Whisper installs or downloads, check back until it is done
  refetchInterval: (q) => (['installing', 'downloading'].includes(q.state.data?.local.state ?? '') ? 3000 : false),
})

/** BCP-47 tag for the browser's recognizer: your speaking language, or the UI language when set to auto. */
export function speechLang(o?: VoiceOptions): string {
  const l = o?.settings.lang === 'auto' || !o ? lang() : o.settings.lang
  return l === 'en' ? 'en-US' : 'vi-VN'
}

/** Send a recording to the server ear. `draft` is what the browser heard, used if the server hears nothing. */
export async function transcribe(audio: Blob, draft = ''): Promise<{ text: string; ear: string }> {
  const form = new FormData()
  form.append('file', audio, 'speech.wav')
  form.append('draft', draft)
  const r = await http.post<{ text: string; ear: string }>('/voice/stt', form, { timeout: 130_000 })
  return r.data
}
