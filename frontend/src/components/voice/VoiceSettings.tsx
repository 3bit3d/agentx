// Settings › Voice: which ear writes down your speech, which voice reads answers, and on-device Whisper.
import {
  Alert, Box, Button, CircularProgress, Divider, MenuItem, Slider, Stack, Switch, TextField, Typography,
} from '@mui/material'
import { useQueryClient } from '@tanstack/react-query'
import { useSnackbar } from 'notistack'
import { Microphone2, VolumeHigh } from 'iconsax-react'
import { useRef, useState } from 'react'
import { api } from '../../api/client'
import { t } from '../../i18n'
import { Mic, MicError } from '../../voice/mic'
import { transcribe, useVoiceOptions, type VoiceOptions, type VoiceSettings } from '../../voice/options'
import { browserCanRecognize } from '../../voice/recognition'
import { Speaker } from '../../voice/speaker'
import { MainCard, SoftChip } from '../ui'

const EAR_LABEL: Record<string, string> = {
  auto: 'Tự chọn', local: 'Whisper trên máy này', groq: 'Groq Whisper', openai: 'OpenAI', gemini: 'Gemini', browser: 'Trình duyệt',
}
const MODEL_SIZE: Record<string, string> = { tiny: '75 MB · nhanh, kém chính xác', base: '145 MB', small: '480 MB · nên dùng', medium: '1,5 GB · chậm trên CPU' }
const LOCAL_STATE: Record<string, [string, string]> = {
  missing: ['Chưa cài', '#8996A4'], installed: ['Chưa tải model', '#E58A00'], installing: ['Đang cài…', '#4680FF'],
  downloading: ['Đang tải model…', '#4680FF'], ready: ['Sẵn sàng', '#2CA87F'], error: ['Lỗi', '#DC2626'],
}

function Row({ title, text, children }: { title: string; text?: React.ReactNode; children: React.ReactNode }) {
  return (
    <Stack direction={{ xs: 'column', sm: 'row' }} spacing={{ xs: 1, sm: 2 }} sx={{ alignItems: { xs: 'stretch', sm: 'center' }, py: 1.5 }}>
      <Box sx={{ flex: 1, minWidth: 0 }}><Typography variant="h6">{title}</Typography>{text && <Typography variant="caption" component="div">{text}</Typography>}</Box>
      {children}
    </Stack>
  )
}

function earNote(o: VoiceOptions): string {
  if (o.active_ear !== 'browser') return t('Đang dùng: {ear}', { ear: t(EAR_LABEL[o.active_ear] ?? o.active_ear) })
  if (browserCanRecognize()) return t('Máy chủ chưa có bộ nhận giọng nói, đang dùng nhận giọng của trình duyệt (Chrome, Edge gửi âm thanh lên máy chủ của Google/Microsoft).')
  return t('Chưa có cách nhận giọng nói nào. Cài Whisper trên máy bên dưới, hoặc thêm khoá Groq/OpenAI/Gemini ở trang Model.')
}

export function VoiceSettings() {
  const qc = useQueryClient()
  const { enqueueSnackbar } = useSnackbar()
  const q = useVoiceOptions()
  const [testing, setTesting] = useState<'' | 'speak' | 'mic' | 'mic-working'>('')
  const [heard, setHeard] = useState('')
  const [elevenKey, setElevenKey] = useState('')
  const speaker = useRef(new Speaker())
  const o = q.data
  if (!o) return <MainCard title={t('Giọng nói')}><CircularProgress size={22} /></MainCard>
  const s = o.settings
  const busy = o.local.state === 'installing' || o.local.state === 'downloading'

  const save = async (values: Partial<VoiceSettings>) => {
    try {
      const r = await api.put<VoiceOptions>('/voice/settings', { values })
      qc.setQueryData(['voice-options'], r)
    } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) }
  }
  const install = async () => {
    await api.post('/voice/local/install')
    qc.invalidateQueries({ queryKey: ['voice-options'] })
  }
  const speakTest = async () => {
    const sp = speaker.current
    sp.stop()
    sp.engine = s.tts === 'browser' ? 'browser' : 'server'
    sp.rate = s.rate
    sp.onError = (m) => enqueueSnackbar(t('Giọng máy chủ lỗi, dùng giọng của trình duyệt: {error}', { error: m }), { variant: 'warning' })
    setTesting('speak')
    sp.say(t('Xin chào, mình là trợ lý của bạn. Đây là giọng đọc bạn vừa chọn.'))
    await sp.drained()
    setTesting('')
  }
  const micTest = async () => {
    const m = new Mic()
    try { await m.open() } catch (e) {
      enqueueSnackbar(e instanceof MicError ? t(e.message) : (e as Error).message, { variant: 'error' }); m.close(); return
    }
    setHeard('')
    setTesting('mic')
    m.start(false)
    await new Promise((r) => setTimeout(r, 4000))
    const audio = m.stop()
    m.close()
    setTesting('mic-working')
    try {
      if (!audio || o.active_ear === 'browser') setHeard(t('(Thử micro cần bộ nhận giọng nói trên máy chủ)'))
      else setHeard((await transcribe(audio)).text || t('(không nghe thấy lời nào)'))
    } catch (e) { setHeard((e as Error).message) } finally { setTesting('') }
  }

  const voices = s.tts === 'openai' ? o.voices.openai : s.tts === 'elevenlabs' ? o.voices.elevenlabs : o.voices.edge
  const saveEleven = async (body: { api_key?: string; model?: string }) => {
    try {
      const r = await api.put<VoiceOptions>('/voice/elevenlabs', body)
      qc.setQueryData(['voice-options'], r)
      if (body.api_key !== undefined) setElevenKey('')
      if (body.api_key) enqueueSnackbar(t('Đã lưu khoá ElevenLabs, tìm thấy {n} giọng', { n: r.voices.elevenlabs.length }), { variant: 'success' })
    } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) }
  }
  const [stateLabel, stateColor] = LOCAL_STATE[o.local.state] ?? LOCAL_STATE.missing

  return (
    <MainCard title={t('Giọng nói')}>
      <Alert severity={o.active_ear === 'browser' && !browserCanRecognize() ? 'warning' : 'info'} sx={{ mb: 1 }}>{earNote(o)}</Alert>
      <Row title={t('Nhận giọng nói bằng')} text={t('Tự chọn: dịch vụ đám mây có khoá (nhanh hơn), không có thì Whisper trên máy.')}>
        <TextField select size="small" value={s.ear} onChange={(e) => save({ ear: e.target.value as VoiceSettings['ear'] })} sx={{ minWidth: 200 }}>
          {Object.keys(EAR_LABEL).map((k) => {
            const missing = k !== 'auto' && k !== 'browser' && !o.ears.some((e) => e.id === k)
            return <MenuItem key={k} value={k} disabled={missing}>{t(EAR_LABEL[k])}{missing ? ` · ${k === 'local' ? t('chưa cài') : t('chưa có khoá')}` : ''}</MenuItem>
          })}
        </TextField>
      </Row>
      <Divider />
      <Row title={t('Bạn nói tiếng')} text={t('Chọn đúng ngôn ngữ thì chép lời chính xác hơn với câu ngắn.')}>
        <TextField select size="small" value={s.lang} onChange={(e) => save({ lang: e.target.value as VoiceSettings['lang'] })} sx={{ minWidth: 200 }}>
          <MenuItem value="vi">{t('Tiếng Việt')}</MenuItem><MenuItem value="en">{t('Tiếng Anh')}</MenuItem><MenuItem value="auto">{t('Tự nhận (kém hơn với câu ngắn)')}</MenuItem>
        </TextField>
      </Row>
      <Divider />
      <Row title={t('Whisper trên máy này')} text={<>
        {t('Nhận giọng nói ngay trên máy, âm thanh không rời khỏi máy. Chạy bằng CPU, câu 5 giây mất khoảng 2–4 giây.')}
        {o.local.error && <Typography variant="caption" color="error" component="div" sx={{ mt: 0.5, whiteSpace: 'pre-wrap' }}>{o.local.error}</Typography>}
      </>}>
        <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
          <SoftChip label={t(stateLabel)} color={stateColor} />
          <TextField select size="small" value={s.local_model} onChange={(e) => save({ local_model: e.target.value })} disabled={busy} sx={{ minWidth: 120 }}
            slotProps={{ select: { renderValue: (v) => String(v) } }}>
            {o.models.map((m) => <MenuItem key={m} value={m}><Box><Typography>{m}</Typography><Typography variant="caption">{t(MODEL_SIZE[m] ?? '')}</Typography></Box></MenuItem>)}
          </TextField>
          {o.local.state !== 'ready' && (
            <Button variant="outlined" onClick={install} disabled={busy} startIcon={busy ? <CircularProgress size={14} /> : undefined}>
              {o.local.installed ? t('Tải model') : t('Cài đặt::install')}
            </Button>
          )}
        </Stack>
      </Row>
      <Divider />
      <Row title={t('Giọng đọc')} text={t('Edge miễn phí, có giọng Việt. OpenAI và ElevenLabs cần khoá API; lỗi thì tự chuyển sang Edge.')}>
        <TextField select size="small" value={s.tts} onChange={(e) => save({ tts: e.target.value as VoiceSettings['tts'], voice: 'auto' })} sx={{ minWidth: 200 }}>
          <MenuItem value="edge">{t('Microsoft Edge (miễn phí)')}</MenuItem>
          <MenuItem value="openai" disabled={!o.keys.openai}>OpenAI{!o.keys.openai ? ` · ${t('chưa có khoá')}` : ''}</MenuItem>
          <MenuItem value="elevenlabs" disabled={!o.keys.elevenlabs}>ElevenLabs{!o.keys.elevenlabs ? ` · ${t('chưa có khoá')}` : ''}</MenuItem>
          <MenuItem value="browser">{t('Giọng của trình duyệt')}</MenuItem>
        </TextField>
      </Row>
      <Row title="ElevenLabs" text={o.keys.elevenlabs
        ? t('Đã có khoá · {n} giọng, gồm cả giọng bạn tự tạo hay nhân bản trên ElevenLabs.', { n: o.voices.elevenlabs.length })
        : t('Giọng rất tự nhiên, đọc được tiếng Việt. Tạo khoá API ở elevenlabs.io › Developers › API Keys, cho quyền Text to Speech và Voices (đọc).')}>
        <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
          {o.keys.elevenlabs ? (
            <>
              <TextField select size="small" value={o.eleven_model} onChange={(e) => saveEleven({ model: e.target.value })} sx={{ minWidth: 200 }}>
                {o.eleven_models.map((m) => <MenuItem key={m.id} value={m.id}>{m.id}{m.vi ? '' : ` · ${t('không có tiếng Việt')}`}</MenuItem>)}
              </TextField>
              <Button color="error" onClick={() => saveEleven({ api_key: '' })}>{t('Xoá khoá')}</Button>
            </>
          ) : (
            <>
              <TextField size="small" type="password" placeholder={t('Khoá API')} value={elevenKey} onChange={(e) => setElevenKey(e.target.value)}
                autoComplete="off" sx={{ minWidth: 200 }} />
              <Button variant="outlined" disabled={!elevenKey.trim()} onClick={() => saveEleven({ api_key: elevenKey })}>{t('Lưu')}</Button>
            </>
          )}
        </Stack>
      </Row>
      <Divider />
      {s.tts !== 'browser' && (
        <Row title={t('Giọng')} text={s.voice === 'auto' ? t('Tự đổi giọng Việt hoặc Anh theo câu trả lời.') : undefined}>
          <Stack direction="row" spacing={1}>
            <TextField select size="small" value={s.voice} onChange={(e) => save({ voice: e.target.value })} sx={{ minWidth: 200 }}>
              <MenuItem value="auto">{t('Tự theo ngôn ngữ')}</MenuItem>
              {voices.map((v) => <MenuItem key={v.id} value={v.id}>{v.name} · {t(v.gender === 'female' ? 'nữ' : 'nam')}{v.lang === 'vi' ? ` · ${t('tiếng Việt')}` : v.lang === 'multi' ? ` · ${t('đa ngôn ngữ')}` : ''}</MenuItem>)}
            </TextField>
            {s.voice === 'auto' && (
              <TextField select size="small" value={s.gender} onChange={(e) => save({ gender: e.target.value as VoiceSettings['gender'] })}>
                <MenuItem value="female">{t('Nữ')}</MenuItem><MenuItem value="male">{t('Nam')}</MenuItem>
              </TextField>
            )}
          </Stack>
        </Row>
      )}
      <Row title={t('Tốc độ đọc')}>
        <Slider size="small" min={0.7} max={1.6} step={0.05} value={s.rate} valueLabelDisplay="auto" valueLabelFormat={(v) => `${v.toFixed(2)}×`}
          onChange={(_, v) => qc.setQueryData<VoiceOptions>(['voice-options'], { ...o, settings: { ...s, rate: v as number } })}
          onChangeCommitted={(_, v) => save({ rate: v as number })} sx={{ width: 200 }} />
      </Row>
      <Stack direction="row" spacing={1} useFlexGap sx={{ py: 1, flexWrap: 'wrap', alignItems: 'center' }}>
        <Button variant="outlined" startIcon={testing === 'speak' ? <CircularProgress size={14} /> : <VolumeHigh size={16} color="currentColor" />} onClick={testing === 'speak' ? () => { speaker.current.stop(); setTesting('') } : speakTest} disabled={testing.startsWith('mic')}>
          {testing === 'speak' ? t('Dừng') : t('Nghe thử')}
        </Button>
        <Button variant="outlined" startIcon={testing.startsWith('mic') ? <CircularProgress size={14} /> : <Microphone2 size={16} color="currentColor" />} onClick={micTest} disabled={!!testing}>
          {testing === 'mic' ? t('Đang nghe 4 giây, hãy nói…') : testing === 'mic-working' ? t('Đang chép lời…') : t('Thử micro')}
        </Button>
        {heard && <Typography variant="body2" sx={{ flex: 1, minWidth: 200 }}>{t('Nghe được: {text}', { text: heard })}</Typography>}
      </Stack>
      <Divider />
      <Row title={t('Gửi ngay khi nói xong')} text={t('Bấm micro, nói, bấm dừng là gửi luôn, không cần sửa.')}>
        <Switch checked={s.auto_send} onChange={(e) => save({ auto_send: e.target.checked })} />
      </Row>
      <Divider />
      <Row title={t('Trả lời tin thoại Telegram bằng giọng nói')} text={t('Bạn gửi tin thoại cho bot Telegram thì nhận lại cả chữ lẫn tin thoại.')}>
        <Switch checked={s.telegram_reply} onChange={(e) => save({ telegram_reply: e.target.checked })} />
      </Row>
      <Divider />
      <Row title={t('Kiểu cuộc gọi thoại')} text={t('Gọi trực tiếp dùng model nói chuyện thời gian thực: trả lời gần như tức thì, ngắt lời tự nhiên, việc thật thì nhờ AgentX làm. Cần khoá API OpenAI hoặc Gemini, tính tiền theo phút nói.')}>
        <TextField select size="small" value={s.call_mode} onChange={(e) => save({ call_mode: e.target.value as VoiceSettings['call_mode'] })} sx={{ minWidth: 200 }}>
          <MenuItem value="turns">{t('Từng lượt (model chat)')}</MenuItem>
          <MenuItem value="realtime" disabled={!o.realtime.some((r) => r.ready)}>{t('Gọi trực tiếp')}{!o.realtime.some((r) => r.ready) ? ` · ${t('chưa có khoá')}` : ''}</MenuItem>
        </TextField>
      </Row>
      {s.call_mode === 'realtime' && (() => {
        const rt = o.realtime.find((r) => r.id === s.rt_provider) ?? o.realtime[0]
        const modelKey = `rt_model_${rt.id}` as const
        const voiceKey = `rt_voice_${rt.id}` as const
        return (
          <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1.5} sx={{ pb: 1.5 }}>
            <TextField select size="small" label={t('Nhà cung cấp')} value={rt.id} onChange={(e) => save({ rt_provider: e.target.value as VoiceSettings['rt_provider'] })} sx={{ minWidth: 180 }}>
              {o.realtime.map((r) => <MenuItem key={r.id} value={r.id} disabled={!r.ready}>{r.name}{!r.ready ? ` · ${t('chưa có khoá')}` : ''}</MenuItem>)}
            </TextField>
            <TextField select size="small" label="Model" value={s[modelKey] || rt.models[0]} onChange={(e) => save({ [modelKey]: e.target.value })} sx={{ minWidth: 240 }}>
              {rt.models.map((m) => <MenuItem key={m} value={m}>{m}</MenuItem>)}
            </TextField>
            <TextField select size="small" label={t('Giọng')} value={s[voiceKey]} onChange={(e) => save({ [voiceKey]: e.target.value })} sx={{ minWidth: 140 }}>
              {rt.voices.map((v) => <MenuItem key={v} value={v}>{v}</MenuItem>)}
            </TextField>
          </Stack>
        )
      })()}
    </MainCard>
  )
}
