// Live voice call with a speech-to-speech model (OpenAI Realtime or Gemini Live), relayed through AgentX so the
// API key stays on the server. The model answers at once and can be interrupted; for real work it asks AgentX,
// which runs a normal turn in this chat.
import { Alert, Box, Chip, IconButton, Paper, Stack, Tooltip, Typography } from '@mui/material'
import { alpha, keyframes } from '@mui/material/styles'
import { CallSlash, Microphone2, MicrophoneSlash1 } from 'iconsax-react'
import { useEffect, useRef, useState } from 'react'
import { t } from '../../i18n'
import { LiveMic, LivePlayer } from '../../voice/live'

type Phase = 'connecting' | 'live' | 'ended' | 'failed'
const breathe = keyframes`0%,100% { transform: scale(1) } 50% { transform: scale(1.08) }`

export function LiveCallPanel({ ensureSession, mode, onChanged, onClose }: {
  /** The chat id to call in (a draft chat is created first). */
  ensureSession: () => Promise<string>
  mode: string
  /** Something was saved in the chat: refresh it. */
  onChanged: () => void
  onClose: () => void
}) {
  const [phase, setPhase] = useState<Phase>('connecting')
  const [info, setInfo] = useState('')
  const [problem, setProblem] = useState('')
  const [heard, setHeard] = useState('')
  const [said, setSaid] = useState('')
  const [working, setWorking] = useState('')
  const [level, setLevel] = useState(0)
  const [muted, setMuted] = useState(false)
  const [speaking, setSpeaking] = useState(false)
  const [secs, setSecs] = useState(0)
  const mic = useRef<LiveMic | null>(null)
  const changed = useRef(onChanged)
  changed.current = onChanged

  useEffect(() => {
    let ws: WebSocket | null = null
    let player: LivePlayer | null = null
    let closed = false
    const ticker = window.setInterval(() => {
      setSecs((s) => s + 1)
      setSpeaking(!!player?.busy)
    }, 1000)
    const fail = (msg: string) => { if (!closed) { setProblem(msg); setPhase('failed') } }

    ;(async () => {
      const sid = await ensureSession()
      if (closed) return
      ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/api/voice/realtime/ws?session=${encodeURIComponent(sid)}&mode=${mode}`)
      ws.binaryType = 'arraybuffer'
      ws.onmessage = async (e) => {
        if (e.data instanceof ArrayBuffer) { player?.play(e.data); setSpeaking(true); return }
        const ev = JSON.parse(e.data)
        if (ev.type === 'ready') {
          setInfo(`${ev.provider} · ${ev.model} · ${ev.voice}`)
          player = new LivePlayer(ev.out_rate)
          const m = new LiveMic()
          mic.current = m
          try {
            await m.start(ev.in_rate, (pcm) => { if (ws?.readyState === WebSocket.OPEN) ws.send(pcm) }, setLevel)
            setPhase('live')
          } catch {
            fail(t('Không mở được micro. Cho phép trình duyệt dùng micro rồi thử lại.'))
            ws?.close()
          }
        } else if (ev.type === 'interrupt') {
          player?.flush(); setSpeaking(false); setSaid('')
        } else if (ev.type === 'user') {
          setHeard(ev.text); setSaid(''); changed.current()
        } else if (ev.type === 'assistant') {
          if (ev.final) { setSaid(ev.text); changed.current() } else setSaid((s) => s + ev.text)
        } else if (ev.type === 'tool') {
          setWorking(ev.status === 'running' ? ev.request : '')
          if (ev.status === 'done') changed.current()
        } else if (ev.type === 'error') {
          fail(ev.message)
        } else if (ev.type === 'ended') {
          setPhase((p) => (p === 'failed' ? p : 'ended'))
        }
      }
      ws.onclose = (e) => {
        if (e.code === 4401) fail(t('Phiên đăng nhập đã hết, hãy đăng nhập lại'))
        else setPhase((p) => (p === 'failed' ? p : 'ended'))
        mic.current?.stop()
      }
      ws.onerror = () => fail(t('Mất kết nối tới AgentX'))
    })().catch((e) => fail((e as Error).message))

    return () => {
      closed = true
      window.clearInterval(ticker)
      if (ws?.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: 'stop' }))
      ws?.close()
      mic.current?.stop()
      player?.close()
      changed.current()
    }
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { if (mic.current) mic.current.muted = muted }, [muted])

  const label = phase === 'connecting' ? t('Đang kết nối…') : phase === 'failed' ? t('Cuộc gọi bị lỗi') : phase === 'ended' ? t('Cuộc gọi đã kết thúc')
    : working ? t('Đang nhờ AgentX làm…') : speaking ? t('Đang trả lời (nói chen để ngắt)') : muted ? t('Đã tắt micro') : t('Đang nghe, cứ nói')
  const color = phase === 'failed' ? '#DC2626' : speaking ? '#7265E6' : '#2CA87F'
  const mm = `${Math.floor(secs / 60)}:${String(secs % 60).padStart(2, '0')}`

  return (
    <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }}>
      <Stack direction="row" spacing={2} sx={{ alignItems: 'center' }}>
        <Box sx={{
          width: 56, height: 56, borderRadius: '50%', flexShrink: 0, bgcolor: alpha(color, 0.12), color,
          display: 'flex', alignItems: 'center', justifyContent: 'center',
          boxShadow: `0 0 0 ${Math.round(level * 14)}px ${alpha(color, 0.15)}`,
          animation: speaking ? `${breathe} 1.6s ease-in-out infinite` : undefined, transition: 'box-shadow .1s',
        }}><Microphone2 size={26} color="currentColor" variant="Bulk" /></Box>
        <Box sx={{ flex: 1, minWidth: 0 }}>
          <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
            <Typography sx={{ fontWeight: 600 }}>{label}</Typography>
            <Chip size="small" label={t('Gọi trực tiếp')} color="secondary" variant="outlined" />
            <Typography variant="caption" color="text.secondary">{mm}</Typography>
          </Stack>
          {info && <Typography variant="caption" color="text.secondary" component="div" noWrap>{info}</Typography>}
          {heard && <Typography variant="body2" noWrap>{t('Bạn')}: {heard}</Typography>}
          {said && <Typography variant="body2" color="text.secondary" sx={{ display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical', overflow: 'hidden' }}>{said}</Typography>}
          {working && <Typography variant="caption" color="secondary.main" component="div" noWrap>{t('AgentX đang làm: {req}', { req: working })}</Typography>}
        </Box>
        <Tooltip title={muted ? t('Bật micro') : t('Tắt micro')}>
          <span><IconButton disabled={phase !== 'live'} onClick={() => setMuted((m) => !m)} aria-label={muted ? t('Bật micro') : t('Tắt micro')}>
            {muted ? <MicrophoneSlash1 size={20} color="currentColor" /> : <Microphone2 size={20} color="currentColor" />}
          </IconButton></span>
        </Tooltip>
        <Tooltip title={t('Kết thúc')}>
          <IconButton onClick={onClose} aria-label={t('Kết thúc')} sx={{ bgcolor: '#DC2626', color: '#fff', '&:hover': { bgcolor: '#B91C1C' } }}><CallSlash size={20} color="currentColor" /></IconButton>
        </Tooltip>
      </Stack>
      {problem && <Alert severity="error" sx={{ mt: 1.5 }}>{problem}</Alert>}
    </Paper>
  )
}
