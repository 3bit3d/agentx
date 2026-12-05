// Dictation: talk, then the words land in the composer. The browser shows live text while you speak; the server
// ear (Whisper on this machine, or a cloud ear) writes the final version.
import { Box, CircularProgress, IconButton, Stack, Tooltip, Typography } from '@mui/material'
import { keyframes } from '@mui/material/styles'
import { useSnackbar } from 'notistack'
import { Microphone2, StopCircle } from 'iconsax-react'
import { useEffect, useRef, useState } from 'react'
import { t } from '../../i18n'
import { Mic, MicError } from '../../voice/mic'
import { speechLang, transcribe, useVoiceOptions } from '../../voice/options'
import { browserCanRecognize, LiveText } from '../../voice/recognition'

const MAX_SECONDS = 300
const pulse = keyframes`0% { box-shadow: 0 0 0 0 rgba(220,38,38,.45) } 70% { box-shadow: 0 0 0 10px rgba(220,38,38,0) } 100% { box-shadow: 0 0 0 0 rgba(220,38,38,0) }`

export function MicButton({ onText, onLive, disabled }: {
  /** The final words; `send` is true when the owner chose to send dictation straight away. */
  onText: (text: string, send: boolean) => void
  /** Live words while recording (empty string when done), to show in the composer. */
  onLive?: (text: string) => void
  disabled?: boolean
}) {
  const { enqueueSnackbar } = useSnackbar()
  const options = useVoiceOptions()
  const [phase, setPhase] = useState<'idle' | 'recording' | 'working'>('idle')
  const [secs, setSecs] = useState(0)
  const [level, setLevel] = useState(0)
  const mic = useRef<Mic | null>(null)
  const live = useRef<LiveText | null>(null)
  const timer = useRef<number>(0)

  const serverEar = !!options.data && options.data.active_ear !== 'browser'
  const usable = serverEar || browserCanRecognize()

  const cleanup = () => {
    window.clearInterval(timer.current)
    mic.current?.close()
    mic.current = null
    live.current?.stop()
    live.current = null
    onLive?.('')
    setLevel(0)
  }
  useEffect(() => () => cleanup(), []) // eslint-disable-line react-hooks/exhaustive-deps

  const start = async () => {
    if (!usable) {
      enqueueSnackbar(t('Chưa có cách nhận giọng nói. Vào Cài đặt › Giọng nói để cài Whisper trên máy hoặc thêm khoá API.'), { variant: 'warning' })
      return
    }
    const m = new Mic()
    try { await m.open() } catch (e) {
      enqueueSnackbar(e instanceof MicError ? t(e.message) : (e as Error).message, { variant: 'error' })
      m.close()
      return
    }
    let last = 0
    m.onLevel = (rms) => { const now = performance.now(); if (now - last > 80) { last = now; setLevel(Math.min(1, rms * 12)) } }
    m.start(false)
    mic.current = m
    const lt = new LiveText()
    lt.onText = (s) => onLive?.(s)
    lt.start(speechLang(options.data))
    live.current = lt
    setSecs(0)
    const began = Date.now()
    timer.current = window.setInterval(() => {
      const s = Math.floor((Date.now() - began) / 1000)
      setSecs(s)
      if (s >= MAX_SECONDS) void stop()
    }, 1000)
    setPhase('recording')
  }

  const stop = async () => {
    const m = mic.current, lt = live.current
    if (!m) return
    const audio = m.stop()
    const draft = lt?.stop() ?? ''
    const browserError = lt?.error ?? ''
    cleanup()
    setPhase('working')
    try {
      let text = draft
      if (serverEar && audio) text = (await transcribe(audio, draft)).text
      if (!text.trim()) {
        enqueueSnackbar(browserError && !serverEar ? t('Trình duyệt không nhận được giọng nói ({error}).', { error: browserError }) : t('Không nghe thấy lời nào'), { variant: 'info' })
      } else onText(text.trim(), !!options.data?.settings.auto_send)
    } catch (e) {
      enqueueSnackbar((e as Error).message, { variant: 'error' })
    } finally { setPhase('idle') }
  }

  const cancel = () => { mic.current?.discard(); cleanup(); setPhase('idle') }

  useEffect(() => {
    if (phase !== 'recording') return
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') { e.stopPropagation(); cancel() } }
    window.addEventListener('keydown', onKey, true)
    return () => window.removeEventListener('keydown', onKey, true)
  }, [phase]) // eslint-disable-line react-hooks/exhaustive-deps

  if (phase === 'working') return <Box sx={{ width: 40, display: 'grid', placeItems: 'center' }}><CircularProgress size={20} /></Box>
  if (phase === 'recording') {
    return (
      <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
        <Tooltip title={t('Dừng và chuyển thành chữ (Esc để huỷ)')}>
          <IconButton onClick={stop} aria-label={t('Dừng ghi âm')} sx={{ color: 'error.main', animation: `${pulse} 1.6s infinite` }}>
            <StopCircle size={20} color="currentColor" variant="Bold" />
          </IconButton>
        </Tooltip>
        <Box sx={{ width: 40, height: 6, borderRadius: 3, bgcolor: 'action.hover', overflow: 'hidden' }}>
          <Box sx={{ height: '100%', width: `${Math.round(level * 100)}%`, bgcolor: 'error.main', transition: 'width .08s' }} />
        </Box>
        <Typography variant="caption" sx={{ fontVariantNumeric: 'tabular-nums', color: 'error.main' }}>
          {Math.floor(secs / 60)}:{String(secs % 60).padStart(2, '0')}
        </Typography>
      </Stack>
    )
  }
  return (
    <Tooltip title={usable ? t('Nói thay vì gõ') : t('Chưa có cách nhận giọng nói: xem Cài đặt › Giọng nói')}>
      <span><IconButton onClick={start} disabled={disabled} aria-label={t('Nói thay vì gõ')}><Microphone2 size={18} color="currentColor" /></IconButton></span>
    </Tooltip>
  )
}
