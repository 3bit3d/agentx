import { Alert, Box, Button, Card, CardContent, Grid, Stack, Switch, TextField, Typography } from '@mui/material'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useSnackbar } from 'notistack'
import { Send2 } from 'iconsax-react'
import { useEffect, useState } from 'react'
import { api } from '../api/client'
import { IconBox, PageHeader, SoftChip } from '../components/ui'
import { t } from '../i18n'

interface ChannelsResp { telegram: { token: string; allowed_chat_ids: string[]; enabled: boolean; status: string } }

export default function Channels() {
  const qc = useQueryClient()
  const { enqueueSnackbar } = useSnackbar()
  const { data } = useQuery({ queryKey: ['channels'], queryFn: () => api.get<ChannelsResp>('/channels'), refetchInterval: 10_000 })
  const [tg, setTg] = useState({ token: '', ids: '', enabled: false })
  useEffect(() => {
    if (data) setTg({ token: data.telegram.token ?? '', ids: (data.telegram.allowed_chat_ids ?? []).join(', '), enabled: !!data.telegram.enabled })
  }, [data])

  const save = async () => {
    await api.put('/channels/telegram', { token: tg.token, allowed_chat_ids: tg.ids.split(/[,\s]+/).filter(Boolean), enabled: tg.enabled })
    enqueueSnackbar(t('Đã lưu'), { variant: 'success' })
    qc.invalidateQueries({ queryKey: ['channels'] })
  }
  const test = async () => {
    const r = await api.post<{ ok: boolean; bot?: string; sent?: number; error?: string }>('/channels/telegram/test')
    enqueueSnackbar(r.ok ? t('Bot @{bot} hoạt động, đã gửi {n} tin thử', { bot: r.bot ?? '', n: r.sent ?? 0 }) : r.error, { variant: r.ok ? 'success' : 'error' })
  }
  const status = data?.telegram.status ?? 'off'

  return (
    <>
      <PageHeader title={t('Kênh của bạn')} crumbs={[t('Kết nối')]} subtitle={t('Nói chuyện với AgentX qua app chat quen thuộc. Mỗi kênh dùng chung bộ não, công cụ và lịch sử.')} />
      <Grid container spacing={3}>
        <Grid size={{ xs: 12, lg: 7 }}>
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
        </Grid>
        <Grid size={{ xs: 12, lg: 5 }}>
          <Alert severity="info" sx={{ mb: 2 }}>
            <b>{t('Lệnh trong Telegram')}</b><br />{t('/new hoặc /reset: bắt đầu cuộc trò chuyện mới. Mọi tin khác được AgentX trả lời bằng model chính, có đủ công cụ ở chế độ Tự động.')}
          </Alert>
          <Alert severity="success">{t('Người lạ nhắn bot sẽ bị từ chối và chỉ nhận lại chat ID của họ, để bạn tự quyết có thêm vào danh sách hay không.')}</Alert>
        </Grid>
      </Grid>
    </>
  )
}
