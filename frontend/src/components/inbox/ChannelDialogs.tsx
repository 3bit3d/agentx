// Connect a channel account, and talk to a bot before letting it loose on customers.
import {
  Alert, Box, Button, Card, CardActionArea, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, Drawer,
  Grid, IconButton, MenuItem, Stack, TextField, Typography,
} from '@mui/material'
import { alpha } from '@mui/material/styles'
import { CloseCircle, Send2 } from 'iconsax-react'
import { useEffect, useState } from 'react'
import { api } from '../../api/client'
import type { ChannelAccount, ChannelDef, Chatbot } from '../../api/types'
import { ChannelBadge, type Catalog } from './common'
import { t } from '../../i18n'

const KIND: Record<ChannelDef['kind'], [string, string]> = {
  web: ['Khung chat trên website', '#2CA87F'],
  listen: ['Không cần địa chỉ công khai', '#2CA87F'],
  webhook: ['Cần địa chỉ HTTPS công khai', '#E58A00'],
}

// the internal API is called by your own software, usually on this computer: no public address needed
const kindOf = (c: ChannelDef): [string, string] => (c.id === 'api' ? KIND.listen : KIND[c.kind])

export function ConnectDialog({ catalog, bots, account, onClose, onSaved }: {
  catalog: Catalog; bots: Chatbot[]; account?: ChannelAccount; onClose: () => void; onSaved: () => void
}) {
  const [def, setDef] = useState<ChannelDef | undefined>(account ? catalog.channels.find((c) => c.id === account.channel) : undefined)
  const [name, setName] = useState(account?.name ?? '')
  const [botId, setBotId] = useState<number | ''>(account?.bot_id ?? bots[0]?.id ?? '')
  const [values, setValues] = useState<Record<string, string>>(() => {
    const out: Record<string, string> = {}
    for (const [k, val] of Object.entries(account?.secrets ?? {})) out[k] = val
    for (const [k, val] of Object.entries(account?.config ?? {})) if (typeof val === 'string') out[k] = val
    return out
  })
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const [qr, setQr] = useState(false)
  const personal = def?.id === 'zalo_personal'

  const save = async () => {
    if (!def) return
    setErr('')
    setBusy(true)
    // the server keeps secret fields encrypted and the rest (App ID, title…) in plain config
    const secrets: Record<string, string> = {}
    for (const f of def.fields) secrets[f.key] = values[f.key] ?? (f.options[0] ?? '')
    const config = { greeting: values.greeting ?? '' }
    const body = { channel: def.id, name, bot_id: botId || null, enabled: account?.enabled ?? true, secrets, config }
    try {
      if (account) await api.put(`/inbox/accounts/${account.id}`, body)
      else await api.post('/inbox/accounts', body)
      onSaved()
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }

  return (
    <Dialog open onClose={onClose} maxWidth="md" fullWidth>
      <DialogTitle>{account ? t('Sửa kênh {name}', { name: account.name }) : def ? t('Kết nối {name}', { name: t(def.name) }) : t('Chọn kênh để kết nối')}</DialogTitle>
      <DialogContent dividers>
        {!def ? (
          <Grid container spacing={1.5}>
            {catalog.channels.map((c) => (
              <Grid key={c.id} size={{ xs: 12, sm: 6, md: 4 }}>
                <Card variant="outlined"><CardActionArea onClick={() => setDef(c)} sx={{ p: 2 }}>
                  <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center' }}>
                    <ChannelBadge channel={c.id} catalog={catalog} size={36} />
                    <Box sx={{ minWidth: 0 }}>
                      <Typography variant="subtitle1">{t(c.name)}</Typography>
                      <Typography variant="caption" sx={{ color: kindOf(c)[1] }}>{t(kindOf(c)[0])}</Typography>
                    </Box>
                  </Stack>
                </CardActionArea></Card>
              </Grid>
            ))}
          </Grid>
        ) : (
          <Grid container spacing={3}>
            <Grid size={{ xs: 12, md: 5 }}>
              <Typography variant="subtitle2" sx={{ mb: 1 }}>{t('Các bước')}</Typography>
              <Stack spacing={1.25} component="ol" sx={{ pl: 2.5, m: 0 }}>
                {def.setup.map((s) => <Typography key={s} component="li" variant="body2">{t(s)}</Typography>)}
              </Stack>
              {def.kind === 'webhook' && def.id !== 'api' && !catalog.public_url && (
                <Alert severity="warning" sx={{ mt: 2 }}>{t('Bạn chưa điền địa chỉ công khai ở trang Chatbot & Kênh, nên AgentX chưa có Callback URL để đưa cho nền tảng.')}</Alert>
              )}
            </Grid>
            <Grid size={{ xs: 12, md: 7 }}>
              <Stack spacing={2}>
                <TextField label={t('Tên hiển thị')} value={name} onChange={(e) => setName(e.target.value)}
                  helperText={t('Để trống thì AgentX lấy tên bot hoặc tên trang từ nền tảng')} />
                {personal && (
                  <Alert severity="warning">{t('Zalo cá nhân dùng cách không chính thức: Zalo có thể khoá tài khoản. Nên dùng một nick bán hàng riêng.')}</Alert>
                )}
                {def.fields.filter((f) => !(personal && f.key === 'session')).map((f) => f.options.length ? (
                  <TextField key={f.key} select label={t(f.label)} helperText={t(f.help)} value={values[f.key] ?? f.options[0]}
                    onChange={(e) => setValues({ ...values, [f.key]: e.target.value })}>
                    {f.options.map((o) => <MenuItem key={o} value={o}>{t(o)}</MenuItem>)}
                  </TextField>
                ) : (
                  <TextField key={f.key} label={t(f.label)} required={f.required} type={f.secret ? 'password' : 'text'} helperText={t(f.help)}
                    value={values[f.key] ?? ''} onChange={(e) => setValues({ ...values, [f.key]: e.target.value })}
                    autoComplete="off" />
                ))}
                {def.id === 'web' && (
                  <TextField label={t('Lời chào')} value={values.greeting ?? ''} onChange={(e) => setValues({ ...values, greeting: e.target.value })}
                    helperText={t('Để trống thì dùng lời chào của chatbot')} />
                )}
                <TextField select label={t('Chatbot trả lời ở kênh này')} value={botId} onChange={(e) => setBotId(e.target.value === '' ? '' : Number(e.target.value))}
                  helperText={t('Không chọn bot thì tin nhắn vẫn được lưu vào hộp thư để bạn trả lời')}>
                  <MenuItem value="">{t('Không gắn bot')}</MenuItem>
                  {bots.map((b) => <MenuItem key={b.id} value={b.id}>{b.name}{b.enabled ? '' : ` (${t('đang tắt')})`}</MenuItem>)}
                </TextField>
                {account && !personal && <Typography variant="caption">{t('Mã đã lưu được che đi. Chỉ điền lại ô nào bạn muốn đổi.')}</Typography>}
                {personal && account && <Button variant="outlined" onClick={() => setQr(true)} sx={{ alignSelf: 'flex-start' }}>{t('Đăng nhập lại bằng mã QR')}</Button>}
              </Stack>
            </Grid>
          </Grid>
        )}
        {err && <Alert severity="error" sx={{ mt: 2 }}>{err}</Alert>}
      </DialogContent>
      <DialogActions sx={{ px: 3, py: 2 }}>
        {def && !account && <Button color="secondary" onClick={() => setDef(undefined)} sx={{ mr: 'auto' }}>{t('Chọn kênh khác')}</Button>}
        <Button color="secondary" onClick={onClose}>{t('Huỷ')}</Button>
        {def && personal && !account ? <Button variant="contained" onClick={() => setQr(true)}>{t('Quét mã QR')}</Button>
          : def && <Button variant="contained" onClick={save} disabled={busy} startIcon={busy ? <CircularProgress size={14} /> : undefined}>
          {busy ? t('Đang kiểm tra…') : account ? t('Lưu') : t('Kiểm tra và kết nối')}
        </Button>}
      </DialogActions>
      {qr && <ZaloQr body={{ bot_id: botId || null, name, account_id: account?.id ?? null, reply_scope: values.reply_scope ?? '' }}
        onClose={() => setQr(false)} onDone={() => { setQr(false); onSaved() }} />}
    </Dialog>
  )
}

interface QrState { state: string; qr: string; name: string; error: string; account: number | null }
const QR_TEXT: Record<string, string> = {
  starting: 'Đang mở Zalo…',
  installing: 'Lần đầu: đang cài thư viện Zalo (khoảng nửa phút)…',
  qr: 'Mở Zalo trên điện thoại › biểu tượng mã QR › quét mã này.',
  scanned: 'Đã quét. Bấm Đăng nhập trên điện thoại để xác nhận.',
  expired: 'Mã QR đã hết hạn.',
  declined: 'Bạn đã từ chối đăng nhập trên điện thoại.',
  cancelled: 'Đã huỷ.',
}

/** Personal Zalo login: the server runs the login, this shows its QR code and waits for the phone. */
function ZaloQr({ body, onClose, onDone }: { body: Record<string, unknown>; onClose: () => void; onDone: () => void }) {
  const [sid, setSid] = useState('')
  const [st, setSt] = useState<QrState>({ state: 'starting', qr: '', name: '', error: '', account: null })
  const start = async () => {
    setSt({ state: 'starting', qr: '', name: '', error: '', account: null })
    try { setSid((await api.post<{ sid: string }>('/inbox/zalo-personal/login', body)).sid) }
    catch (e) { setSt((s) => ({ ...s, state: 'error', error: (e as Error).message })) }
  }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { start() }, [])
  useEffect(() => {
    if (!sid) return
    let stop = false
    const tick = async () => {
      try {
        const s = await api.get<QrState>(`/inbox/zalo-personal/login/${sid}`)
        if (stop) return
        setSt(s)
        if (s.state === 'ok') { onDone(); return }
        if (['error', 'expired', 'declined', 'cancelled'].includes(s.state)) return
      } catch (e) { if (!stop) setSt((s) => ({ ...s, state: 'error', error: (e as Error).message })); return }
      setTimeout(tick, 1500)
    }
    tick()
    return () => { stop = true }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sid])
  const close = () => { if (sid && !['ok', 'error', 'expired', 'declined'].includes(st.state)) api.del(`/inbox/zalo-personal/login/${sid}`).catch(() => {}); onClose() }
  const ended = ['error', 'expired', 'declined', 'cancelled'].includes(st.state)
  return (
    <Dialog open onClose={close} maxWidth="xs" fullWidth>
      <DialogTitle>{t('Đăng nhập Zalo cá nhân')}</DialogTitle>
      <DialogContent>
        <Stack spacing={2} sx={{ alignItems: 'center', py: 1 }}>
          <Box sx={{ width: 240, height: 240, display: 'grid', placeItems: 'center', borderRadius: 2, border: 1, borderColor: 'divider', bgcolor: '#fff', overflow: 'hidden' }}>
            {st.qr ? <Box component="img" src={st.qr} alt={t('Mã QR đăng nhập Zalo')} sx={{ width: 232, height: 232, opacity: st.state === 'scanned' ? 0.25 : 1 }} />
              : ended ? <CloseCircle size={48} color="#DC2626" /> : <CircularProgress />}
          </Box>
          {st.state === 'scanned' && st.name && <Typography variant="h6">{st.name}</Typography>}
          {st.state === 'error' ? <Alert severity="error" sx={{ width: '100%' }}>{st.error}</Alert>
            : <Typography variant="body2" sx={{ textAlign: 'center' }}>{t(QR_TEXT[st.state] ?? st.state)}</Typography>}
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button color="secondary" onClick={close}>{t('Đóng')}</Button>
        {ended && <Button variant="contained" onClick={start}>{t('Lấy mã mới')}</Button>}
      </DialogActions>
    </Dialog>
  )
}

interface TryTurn { role: 'user' | 'bot'; text: string; sources?: string[]; handoff?: string | null; error?: string }

export function TryBot({ bot, onClose }: { bot: Chatbot; onClose: () => void }) {
  const [turns, setTurns] = useState<TryTurn[]>([])
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [outside, setOutside] = useState(false)
  const send = async () => {
    if (!text.trim() || busy) return
    const next: TryTurn[] = [...turns, { role: 'user', text: text.trim() }]
    setTurns(next)
    setText('')
    setBusy(true)
    try {
      const r = await api.post<{ ok: boolean; reply?: string; handoff?: string | null; silent?: boolean; sources?: string[]; in_hours?: boolean; error?: string }>(
        `/inbox/bots/${bot.id}/try`, { messages: next.map((m) => ({ role: m.role, text: m.text })) })
      setOutside(r.in_hours === false)
      setTurns([...next, r.ok
        ? { role: 'bot', text: r.silent ? t('(bot im lặng: tin này không cần trả lời)') : r.reply ?? '', sources: r.sources, handoff: r.handoff }
        : { role: 'bot', text: '', error: r.error }])
    } catch (e) { setTurns([...next, { role: 'bot', text: '', error: (e as Error).message }]) }
    setBusy(false)
  }
  return (
    <Drawer anchor="right" open onClose={onClose} slotProps={{ paper: { sx: { width: { xs: '100%', sm: 440 }, display: 'flex' } } }}>
      <Stack direction="row" sx={{ p: 2, alignItems: 'center', borderBottom: 1, borderColor: 'divider' }}>
        <Box sx={{ flex: 1 }}>
          <Typography variant="h5">{t('Thử {name}', { name: bot.name })}</Typography>
          <Typography variant="caption">{t('Bạn đóng vai khách. Không gửi đi đâu, không lưu lại.')}</Typography>
        </Box>
        <IconButton onClick={onClose}><CloseCircle size={20} color="currentColor" /></IconButton>
      </Stack>
      {outside && <Alert severity="info" sx={{ borderRadius: 0 }}>{t('Hiện đang ngoài giờ làm việc của bot: khách thật sẽ nhận tin báo vắng.')}</Alert>}
      <Stack spacing={1.25} sx={{ flex: 1, overflowY: 'auto', p: 2, bgcolor: 'background.default' }}>
        {!turns.length && <Typography variant="body2" color="text.secondary">{t('Hỏi thử như một khách: giá, phí ship, đổi trả… rồi xem bot trả lời từ tài liệu nào.')}</Typography>}
        {turns.map((m, i) => (
          <Box key={i} sx={{ alignSelf: m.role === 'user' ? 'flex-end' : 'flex-start', maxWidth: '85%' }}>
            {m.error ? <Alert severity="error">{m.error}</Alert> : (
              <Box sx={{ px: 1.5, py: 1, borderRadius: 2.5, whiteSpace: 'pre-wrap', fontSize: 14,
                ...(m.role === 'user' ? { bgcolor: 'primary.main', color: 'primary.contrastText' } : { bgcolor: (th) => alpha('#7C3AED', th.palette.mode === 'dark' ? 0.25 : 0.1) }) }}>{m.text}</Box>
            )}
            {m.handoff && <Chip size="small" color="warning" sx={{ mt: 0.5 }} label={t('Sẽ chuyển cho nhân viên: {why}', { why: m.handoff })} />}
            {m.role === 'bot' && !m.error && (
              <Typography variant="caption" component="div" sx={{ mt: 0.25 }}>
                {m.sources?.length ? t('Dựa trên: {list}', { list: m.sources.join(', ') }) : t('Không tìm thấy tài liệu liên quan')}
              </Typography>
            )}
          </Box>
        ))}
        {busy && <CircularProgress size={18} sx={{ alignSelf: 'flex-start' }} />}
      </Stack>
      <Stack direction="row" spacing={1} sx={{ p: 1.5, borderTop: 1, borderColor: 'divider' }}>
        <TextField fullWidth size="small" value={text} onChange={(e) => setText(e.target.value)} placeholder={t('Nhắn như khách…')}
          onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send() } }} autoFocus />
        <IconButton color="primary" onClick={send} disabled={busy || !text.trim()}><Send2 size={20} color="currentColor" variant="Bold" /></IconButton>
      </Stack>
      {!!turns.length && <Button size="small" onClick={() => setTurns([])} sx={{ mb: 1 }}>{t('Bắt đầu lại')}</Button>}
    </Drawer>
  )
}
