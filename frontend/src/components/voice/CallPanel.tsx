// Voice call: talk, pause, hear the answer, talk again. Every turn goes into this chat, so the assistant keeps its
// tools, memory and history. Talking over the answer interrupts it.
import { Box, Button, IconButton, Paper, Stack, Tooltip, Typography } from '@mui/material'
import { alpha, keyframes } from '@mui/material/styles'
import { CallSlash, Microphone2, MicrophoneSlash1 } from 'iconsax-react'
import { useEffect, useRef, useState } from 'react'
import { t } from '../../i18n'
import { Mic, MicError, TurnDetector } from '../../voice/mic'
import { speechLang, transcribe, useVoiceOptions } from '../../voice/options'
import { browserCanRecognize, LiveText } from '../../voice/recognition'
import { SentenceFeed, Speaker } from '../../voice/speaker'

type Phase = 'starting' | 'listening' | 'hearing' | 'transcribing' | 'thinking' | 'speaking' | 'failed'

const LABEL: Record<Phase, string> = {
  starting: 'Đang mở micro…', listening: 'Đang nghe, cứ nói', hearing: 'Đang nghe bạn nói…', transcribing: 'Đang chép lời…',
  thinking: 'Đang nghĩ…', speaking: 'Đang trả lời (nói chen để ngắt)', failed: 'Không mở được micro',
}
const breathe = keyframes`0%,100% { transform: scale(1) } 50% { transform: scale(1.08) }`
const MAX_TURN_SECONDS = 30

export interface CallProps {
  /** Send one spoken turn to the chat; resolves once the answer has started. */
  onUtterance: (text: string) => Promise<void>
  /** The answer as it streams in (null when no turn is running). */
  liveText: string | null
  running: boolean
  error?: string
  onClose: () => void
}

export function CallPanel({ onUtterance, liveText, running, error, onClose }: CallProps) {
  const options = useVoiceOptions()
  const [phase, setPhaseState] = useState<Phase>('starting')
  const [level, setLevel] = useState(0)
  const [muted, setMuted] = useState(false)
  const [heard, setHeard] = useState('')
  const [problem, setProblem] = useState('')
  const [secs, setSecs] = useState(0)
  const phaseRef = useRef<Phase>('starting')
  const mutedRef = useRef(false)
  const mic = useRef<Mic | null>(null)
  const speaker = useRef(new Speaker())
  const live = useRef<LiveText | null>(null)
  const feed = useRef(new SentenceFeed())
  const lastAnswer = useRef('')
  const answering = useRef(false)  // a turn of ours is running or still being spoken
  const playStarted = useRef(0)
  const detector = useRef<TurnDetector | null>(null)
  const serverEar = useRef(true)

  const setPhase = (p: Phase) => { phaseRef.current = p; setPhaseState(p) }
  mutedRef.current = muted
  // the mic callback is created once; it reaches the latest props through this ref
  const sendRef = useRef(onUtterance)
  sendRef.current = onUtterance

  const listenAgain = () => {
    answering.current = false
    detector.current?.reset()
    if (detector.current) detector.current.echo = 0
    live.current?.clear()
    setPhase('listening')
  }

  const finishTurn = async () => {
    const m = mic.current
    if (!m) return
    const audio = m.stop()
    const draft = live.current?.text ?? ''
    live.current?.clear()
    if (!audio) return listenAgain()
    setPhase('transcribing')
    let text = draft
    try {
      if (serverEar.current) text = (await transcribe(audio, draft)).text
    } catch (e) {
      setProblem((e as Error).message)
      return listenAgain()
    }
    text = text.trim()
    if (!text || text.replace(/[^\p{L}\p{N}]/gu, '').length < 2) return listenAgain()  // a cough or a click
    setHeard(text)
    setProblem('')
    setPhase('thinking')
    feed.current.reset()
    lastAnswer.current = ''
    answering.current = true
    try { await sendRef.current(text) } catch (e) { setProblem((e as Error).message); listenAgain() }
  }

  // open the mic once
  useEffect(() => {
    let alive = true
    const m = new Mic()
    const sp = speaker.current
    const opts = options.data
    serverEar.current = !opts || opts.active_ear !== 'browser'
    sp.engine = opts?.settings.tts === 'browser' ? 'browser' : 'server'
    sp.rate = opts?.settings.rate ?? 1.1
    sp.onState = (s) => {
      if (s === 'playing' && phaseRef.current !== 'hearing') {
        if (phaseRef.current !== 'speaking') playStarted.current = performance.now()
        setPhase('speaking')
      }
    }
    sp.onError = (msg) => setProblem(t('Giọng máy chủ lỗi, dùng giọng của trình duyệt: {error}', { error: msg }))
    ;(async () => {
      if (!serverEar.current && !browserCanRecognize()) {
        setProblem(t('Chưa có cách nhận giọng nói. Vào Cài đặt › Giọng nói để cài Whisper trên máy hoặc thêm khoá API.'))
        setPhase('failed')
        return
      }
      try { await m.open() } catch (e) {
        if (!alive) return
        setProblem(e instanceof MicError ? t(e.message) : (e as Error).message)
        setPhase('failed')
        return
      }
      if (!alive) { m.close(); return }
      mic.current = m
      const det = new TurnDetector((1024 / m.rate) * 1000)
      detector.current = det
      const lt = new LiveText()
      lt.start(speechLang(opts))
      live.current = lt
      let lastPaint = 0
      m.onLevel = (rms) => {
        const now = performance.now()
        if (now - lastPaint > 70) { lastPaint = now; setLevel(Math.min(1, rms * 10)) }
        const p = phaseRef.current
        if (mutedRef.current || (p !== 'listening' && p !== 'hearing' && p !== 'speaking')) return
        // the first half second of each reply teaches how loud our own voice comes back through the mic
        if (p === 'speaking' && now - playStarted.current < 500) { det.echo = Math.max(det.echo, rms); return }
        const ev = det.push(rms)
        if (ev === 'start') {
          if (p === 'speaking') { sp.stop(); answering.current = false }  // barge in
          m.start(true)
          setPhase('hearing')
        } else if ((ev === 'end' && phaseRef.current === 'hearing') || (phaseRef.current === 'hearing' && m.seconds > MAX_TURN_SECONDS)) {
          det.reset()
          void finishTurn()
        }
      }
      setPhase('listening')
    })()
    let lock: { release: () => Promise<void> } | null = null
    ;(navigator as unknown as { wakeLock?: { request: (k: string) => Promise<typeof lock> } }).wakeLock?.request('screen').then((l) => { lock = l }).catch(() => {})
    const began = Date.now()
    const tick = window.setInterval(() => setSecs(Math.floor((Date.now() - began) / 1000)), 1000)
    return () => {
      alive = false
      window.clearInterval(tick)
      sp.stop()
      live.current?.stop()
      m.close()
      lock?.release().catch(() => {})
    }
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  // speak whole sentences as the answer streams in
  useEffect(() => {
    if (!answering.current || liveText === null) return
    lastAnswer.current = liveText
    const s = feed.current.next(liveText)
    if (s) speaker.current.say(s)
  }, [liveText])

  // the answer is complete: say the rest, then listen again
  useEffect(() => {
    if (running || !answering.current) return
    const rest = feed.current.rest(lastAnswer.current)
    if (rest) speaker.current.say(rest)
    if (!lastAnswer.current) setProblem(error || t('Không có câu trả lời. Xem lỗi trong cuộc trò chuyện.'))
    ;(async () => {
      await speaker.current.drained()
      if (answering.current) listenAgain()
    })()
  }, [running]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  const interrupt = () => { speaker.current.stop(); listenAgain() }
  const toggleMute = () => {
    if (!muted && phaseRef.current === 'hearing') { mic.current?.discard(); listenAgain() }  // half a sentence is not sent
    setMuted(!muted)
  }
  const active = phase === 'hearing' || phase === 'speaking'

  return (
    <Paper elevation={0} sx={{ borderRadius: 3, p: 2, border: 1, borderColor: 'primary.main', bgcolor: (th) => alpha(th.palette.primary.main, 0.04) }}>
      <Stack direction="row" spacing={2} sx={{ alignItems: 'center' }}>
        <Box sx={{ position: 'relative', width: 56, height: 56, flexShrink: 0, display: 'grid', placeItems: 'center' }}>
          <Box sx={(th) => ({
            position: 'absolute', inset: 0, borderRadius: '50%',
            bgcolor: alpha(phase === 'failed' ? th.palette.error.main : phase === 'speaking' ? th.palette.secondary.main : th.palette.primary.main, 0.18),
            transform: `scale(${1 + (muted ? 0 : level) * 0.45})`, transition: 'transform .08s',
            animation: phase === 'thinking' || phase === 'transcribing' ? `${breathe} 1.4s ease-in-out infinite` : undefined,
          })} />
          <Box sx={{ width: 40, height: 40, borderRadius: '50%', bgcolor: phase === 'failed' ? 'error.main' : active ? 'primary.main' : 'primary.light', color: '#fff', display: 'grid', placeItems: 'center', zIndex: 1 }}>
            {muted ? <MicrophoneSlash1 size={20} color="currentColor" /> : <Microphone2 size={20} color="currentColor" variant="Bold" />}
          </Box>
        </Box>
        <Box sx={{ flex: 1, minWidth: 0 }}>
          <Stack direction="row" spacing={1} sx={{ alignItems: 'baseline' }}>
            <Typography variant="subtitle1" noWrap sx={{ flex: 1 }}>{muted ? t('Đã tắt micro') : t(LABEL[phase])}</Typography>
            <Typography variant="caption" sx={{ fontVariantNumeric: 'tabular-nums' }}>{Math.floor(secs / 60)}:{String(secs % 60).padStart(2, '0')}</Typography>
          </Stack>
          {problem ? <Typography variant="caption" color="error" sx={{ display: 'block' }}>{problem}</Typography>
            : heard ? <Typography variant="caption" noWrap component="div">{t('Bạn: {text}', { text: heard })}</Typography>
              : <Typography variant="caption" component="div">{t('Nói xong thì ngừng một chút, AgentX sẽ trả lời.')}</Typography>}
        </Box>
      </Stack>
      <Stack direction="row" spacing={1} sx={{ mt: 1.5, justifyContent: 'flex-end' }}>
        {phase === 'speaking' && <Button size="small" onClick={interrupt}>{t('Ngắt lời')}</Button>}
        <Tooltip title={muted ? t('Bật micro') : t('Tắt micro')}>
          <span><IconButton onClick={toggleMute} disabled={phase === 'failed'} color={muted ? 'error' : 'default'}>
            {muted ? <MicrophoneSlash1 size={18} color="currentColor" /> : <Microphone2 size={18} color="currentColor" />}
          </IconButton></span>
        </Tooltip>
        <Button variant="contained" color="error" startIcon={<CallSlash size={16} color="currentColor" />} onClick={onClose}>{t('Kết thúc (Esc)')}</Button>
      </Stack>
    </Paper>
  )
}
