import { Alert, Box, Button, Card, CardContent, Grid, IconButton, MenuItem, Stack, Switch, TextField, Tooltip, Typography } from '@mui/material'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useSnackbar } from 'notistack'
import { Moon, Send2, Trash, UserTick } from 'iconsax-react'
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api/client'
import PushCard from '../components/PushCard'
import { IconBox, PageHeader, SoftChip } from '../components/ui'
import { t } from '../i18n'

interface ChannelsResp { telegram: { token: string; allowed_chat_ids: string[]; enabled: boolean; status: string } }
interface OwnerContact { key: string; name: string; account_name: string; channel: string; notify: boolean; account_enabled: boolean }
interface Quiet { enabled: boolean; start: string; end: string; offset_min: number; reminders: boolean }
interface OwnerResp { contacts: OwnerContact[]; quiet: Quiet; quiet_now: boolean; held: number; machine_offset_min: number }

const CHANNEL_NAMES: Record<string, string> = {
  zalo_personal: 'Zalo cá nhân', zalo_bot: 'Zalo Bot', zalo_oa: 'Zalo OA', messenger: 'Messenger', instagram: 'Instagram', whatsapp: 'WhatsApp',
  telegram: 'Telegram bot', discord: 'Discord', slack: 'Slack', lark: 'Lark', threads: 'Threads', wechat: 'WeChat', web: 'Website',
}
// UTC offsets in use around the world, in minutes
const OFFSETS = [-720, -660, -600, -540, -480, -420, -360, -300, -240, -210, -180, -120, -60, 0, 60, 120, 180, 210, 240, 270, 300,
  330, 345, 360, 390, 420, 480, 525, 540, 570, 600, 630, 660, 720, 765, 780, 840]
const utc = (m: number) => `UTC${m < 0 ? '−' : '+'}${Math.floor(Math.abs(m) / 60)}${Math.abs(m) % 60 ? ':' + String(Math.abs(m) % 60).padStart(2, '0') : ''}`

export default function Channels() {
  const qc = useQueryClient()
  const navigate = useNavigate()
  const { enqueueSnackbar } = useSnackbar()
  const { data } = useQuery({ queryKey: ['channels'], queryFn: () => api.get<ChannelsResp>('/channels'), refetchInterval: 10_000 })
  const owner = useQuery({ queryKey: ['owner'], queryFn: () => api.get<OwnerResp>('/owner'), refetchInterval: 30_000 })
  const [tg, setTg] = useState({ token: '', ids: '', enabled: false })
  const [quiet, setQuiet] = useState<Quiet | null>(null)
  useEffect(() => {
    if (data) setTg({ token: data.telegram.token ?? '', ids: (data.telegram.allowed_chat_ids ?? []).join(', '), enabled: !!data.telegram.enabled })
  }, [data])
  useEffect(() => { if (owner.data && !quiet) setQuiet(owner.data.quiet) }, [owner.data, quiet])

  const fail = (e: unknown) => enqueueSnackbar((e as Error).message, { variant: 'error' })
  const save = async () => {
    await api.put('/channels/telegram', { token: tg.token, allowed_chat_ids: tg.ids.split(/[,\s]+/).filter(Boolean), enabled: tg.enabled })
    enqueueSnackbar(t('Đã lưu'), { variant: 'success' })
    qc.invalidateQueries({ queryKey: ['channels'] })
  }
  const test = async () => {
    const r = await api.post<{ ok: boolean; bot?: string; sent?: number; error?: string }>('/channels/telegram/test')
    enqueueSnackbar(r.ok ? t('Bot @{bot} hoạt động, đã gửi {n} tin thử', { bot: r.bot ?? '', n: r.sent ?? 0 }) : r.error, { variant: r.ok ? 'success' : 'error' })
  }
  const saveQuiet = async () => {
    if (!quiet) return
    try {
      setQuiet(await api.put<Quiet>('/owner/quiet', quiet))
      enqueueSnackbar(t('Đã lưu'), { variant: 'success' })
      qc.invalidateQueries({ queryKey: ['owner'] })
    } catch (e) { fail(e) }
  }
  const setNotify = async (c: OwnerContact, notify: boolean) => {
    try { await api.put(`/owner/contacts/${encodeURIComponent(c.key)}`, { notify }); qc.invalidateQueries({ queryKey: ['owner'] }) } catch (e) { fail(e) }
  }
  const removeContact = async (c: OwnerContact) => {
    try { await api.del(`/owner/contacts/${encodeURIComponent(c.key)}`); qc.invalidateQueries({ queryKey: ['owner'] }) } catch (e) { fail(e) }
  }
  const testAll = async () => {
    try {
      const r = await api.post<{ sent: number }>('/owner/test')
      enqueueSnackbar(t('Đã gửi tin thử tới {n} nơi', { n: r.sent }), { variant: 'success' })
    } catch (e) { fail(e) }
  }
  const status = data?.telegram.status ?? 'off'
  const contacts = owner.data?.contacts ?? []
  const offsets = quiet && !OFFSETS.includes(quiet.offset_min) ? [...OFFSETS, quiet.offset_min].sort((a, b) => a - b) : OFFSETS

  return (
    <>
      <PageHeader title={t('Kênh của bạn')} crumbs={[t('Kết nối')]} subtitle={t('Nói chuyện với AgentX qua app chat quen thuộc. Mỗi kênh dùng chung bộ não, công cụ và lịch sử.')}
        actions={<Button variant="outlined" startIcon={<Send2 size={16} color="currentColor" />} onClick={testAll}>{t('Gửi thông báo thử')}</Button>} />
      <Grid container spacing={3}>
        <Grid size={{ xs: 12, lg: 7 }}>
          <Stack spacing={3}>
            <Card>
              <CardContent>
                <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center', mb: 2.5 }}>
                  <IconBox color="#229ED9"><Send2 size={20} color="currentColor" variant="Bulk" /></IconBox>
                  <Box sx={{ flex: 1 }}><Typography variant="h5">Telegram</Typography><Typography variant="caption">{t('Long polling: không cần tên miền hay mở cổng')}</Typography></Box>
                  <SoftChip label={status === 'connected' ? t('Đang chạy') : status === 'off' ? t('Tắt') : status} color={status === 'connected' ? '#2CA87F' : status === 'off' ? '#5B6B79' : '#DC2626'} />
                </Stack>
                <Stack spacing={2}>
                  <TextField label="Bot token" type="password" value={tg.token} onChange={(e) => setTg({ ...tg, token: e.target.value })} helperText={t('Tạo bot với @BotFather rồi dán token vào đây (được mã hoá)')} />
                  <TextField label={t('Chat ID được phép')} value={tg.ids} onChange={(e) => setTg({ ...tg, ids: e.target.value })} helperText={t('Ngăn cách bằng dấu phẩy. Nhắn bot một tin, bot sẽ trả lời chat ID của bạn.')} />
                  <Stack direction="row" sx={{ alignItems: 'center' }}><Switch checked={tg.enabled} onChange={(e) => setTg({ ...tg, enabled: e.target.checked })} /><Typography>{t('Bật kênh Telegram')}</Typography></Stack>
                  <Stack direction="row" spacing={1}><Button variant="contained" onClick={save}>{t('Lưu')}</Button><Button variant="outlined" onClick={test}>{t('Gửi tin thử')}</Button></Stack>
                </Stack>
              </CardContent>
            </Card>

            <Card>
              <CardContent>
                <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center', mb: 2 }}>
                  <IconBox color="#7C5CFC"><UserTick size={20} color="currentColor" variant="Bulk" /></IconBox>
                  <Box sx={{ flex: 1 }}>
                    <Typography variant="h5">{t('Chat của bạn trên Zalo, Slack, WhatsApp…')}</Typography>
                    <Typography variant="caption">{t('Nhắn từ các chat này là ra lệnh cho AgentX, chatbot không chen vào. Thông báo cũng gửi về đây.')}</Typography>
                  </Box>
                </Stack>
                {contacts.length === 0
                  ? (
                    <Alert severity="info" action={<Button color="inherit" size="small" onClick={() => navigate('/inbox')}>{t('Mở hộp thư')}</Button>}>
                      {t('Nhắn một tin cho kênh của bạn (ví dụ tài khoản Zalo đang nối với AgentX) từ tài khoản cá nhân, rồi mở cuộc trò chuyện đó trong Hộp thư khách và bấm "Đây là tôi".')}
                    </Alert>
                  )
                  : (
                    <Stack spacing={1}>
                      {contacts.map((c) => (
                        <Stack key={c.key} direction="row" spacing={1.5} sx={{ alignItems: 'center', p: 1.25, border: 1, borderColor: 'divider', borderRadius: 2 }}>
                          <Box sx={{ flex: 1, minWidth: 0 }}>
                            <Typography noWrap sx={{ fontWeight: 600 }}>{c.name}</Typography>
                            <Typography variant="caption" color="text.secondary" noWrap component="div">
                              {(CHANNEL_NAMES[c.channel] ?? c.channel)} · {c.account_name}{!c.account_enabled && ` · ${t('kênh đang tắt')}`}
                            </Typography>
                          </Box>
                          <Tooltip title={t('Nhận thông báo ở chat này')}>
                            <Stack direction="row" sx={{ alignItems: 'center' }}>
                              <Typography variant="caption" color="text.secondary">{t('Thông báo')}</Typography>
                              <Switch size="small" checked={c.notify} onChange={(e) => setNotify(c, e.target.checked)} />
                            </Stack>
                          </Tooltip>
                          <Tooltip title={t('Bỏ đánh dấu')}><IconButton size="small" aria-label={t('Bỏ đánh dấu')} onClick={() => removeContact(c)}><Trash size={16} color="currentColor" /></IconButton></Tooltip>
                        </Stack>
                      ))}
                      <Typography variant="caption" color="text.secondary">{t('Gõ /new trong chat để bắt đầu cuộc trò chuyện mới.')}</Typography>
                    </Stack>
                  )}
              </CardContent>
            </Card>
          </Stack>
        </Grid>

        <Grid size={{ xs: 12, lg: 5 }}>
          <PushCard />
          <Card sx={{ mb: 3 }}>
            <CardContent>
              <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center', mb: 2 }}>
                <IconBox color="#5B6B79"><Moon size={20} color="currentColor" variant="Bulk" /></IconBox>
                <Box sx={{ flex: 1 }}>
                  <Typography variant="h5">{t('Giờ yên lặng')}</Typography>
                  <Typography variant="caption">{t('Giữ thông báo lại, hết giờ gửi một bản tóm tắt')}</Typography>
                </Box>
                {owner.data?.quiet_now && <SoftChip label={t('Đang yên lặng')} color="#5B6B79" />}
              </Stack>
              {quiet && (
                <Stack spacing={2}>
                  <Stack direction="row" sx={{ alignItems: 'center' }}><Switch checked={quiet.enabled} onChange={(e) => setQuiet({ ...quiet, enabled: e.target.checked })} /><Typography>{t('Bật giờ yên lặng')}</Typography></Stack>
                  <Stack direction="row" spacing={1.5}>
                    <TextField type="time" label={t('Từ')} value={quiet.start} onChange={(e) => setQuiet({ ...quiet, start: e.target.value })} fullWidth slotProps={{ inputLabel: { shrink: true } }} />
                    <TextField type="time" label={t('Đến')} value={quiet.end} onChange={(e) => setQuiet({ ...quiet, end: e.target.value })} fullWidth slotProps={{ inputLabel: { shrink: true } }} />
                  </Stack>
                  <TextField select label={t('Múi giờ')} value={quiet.offset_min} onChange={(e) => setQuiet({ ...quiet, offset_min: Number(e.target.value) })}
                    helperText={owner.data && t('Máy này đang ở {tz}', { tz: utc(owner.data.machine_offset_min) })}>
                    {offsets.map((m) => <MenuItem key={m} value={m}>{utc(m)}{m === 420 ? ' · Việt Nam' : ''}</MenuItem>)}
                  </TextField>
                  <Stack direction="row" sx={{ alignItems: 'center' }}><Switch checked={quiet.reminders} onChange={(e) => setQuiet({ ...quiet, reminders: e.target.checked })} /><Typography>{t('Lời nhắc bạn tự đặt vẫn gửi ngay')}</Typography></Stack>
                  {!!owner.data?.held && <Alert severity="info">{t('Đang giữ {n} thông báo, sẽ gửi tóm tắt khi hết giờ yên lặng.', { n: owner.data.held })}</Alert>}
                  <Box><Button variant="contained" onClick={saveQuiet}>{t('Lưu')}</Button></Box>
                </Stack>
              )}
            </CardContent>
          </Card>
          <Alert severity="info" sx={{ mb: 2 }}>
            <b>{t('Lệnh trong Telegram')}</b><br />{t('/new hoặc /reset: bắt đầu cuộc trò chuyện mới. Mọi tin khác được AgentX trả lời bằng model chính, có đủ công cụ ở chế độ Tự động.')}
          </Alert>
          <Alert severity="success">{t('Người lạ nhắn bot sẽ bị từ chối và chỉ nhận lại chat ID của họ, để bạn tự quyết có thêm vào danh sách hay không.')}</Alert>
        </Grid>
      </Grid>
    </>
  )
}
