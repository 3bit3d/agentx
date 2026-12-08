// Inbox numbers in a dialog: messages per channel and per day, time to answer, share the bot handled alone.
import {
  Box, Dialog, DialogContent, DialogTitle, Grid, IconButton, LinearProgress, Stack, Table, TableBody, TableCell, TableHead,
  TableRow, ToggleButton, ToggleButtonGroup, Tooltip, Typography,
} from '@mui/material'
import { useTheme } from '@mui/material/styles'
import { useQuery } from '@tanstack/react-query'
import { CloseCircle } from 'iconsax-react'
import { lazy, Suspense, useState } from 'react'
import { api } from '../../api/client'
import { t } from '../../i18n'
import { ChannelBadge, channelDef, useCatalog } from './common'

const Chart = lazy(() => import('react-apexcharts'))

type ChannelRow = { channel: string; conversations: number; customer: number; ai: number; human: number; median_wait: number | null }
export type InboxStatsData = {
  days: number; customer_messages: number; replies: { ai: number; human: number }; conversations: number
  bot_only: number; bot_share: number | null; unanswered: number; median_wait: number | null
  median_wait_ai: number | null; median_wait_human: number | null; within_5min: number | null
  channels: ChannelRow[]; series: { day: string; customer: number; ai: number; human: number }[]
}

/** 42 giây, 3 phút, 1,5 giờ: a wait in words. */
export function fmtWait(s: number | null | undefined) {
  if (s == null) return '-'
  if (s < 90) return t('{n} giây', { n: Math.round(s) })
  if (s < 5400) return t('{n} phút', { n: Math.round(s / 60) })
  return t('{n} giờ', { n: (s / 3600).toLocaleString(undefined, { maximumFractionDigits: 1 }) })
}

function Tile({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <Box sx={{ p: 2, border: 1, borderColor: 'divider', borderRadius: 2, height: '100%' }}>
      <Typography variant="caption" color="text.secondary">{label}</Typography>
      <Typography variant="h3" sx={{ mt: 0.5 }}>{value}</Typography>
      {hint && <Typography variant="caption" color="text.secondary">{hint}</Typography>}
    </Box>
  )
}

export function InboxStats({ open, onClose }: { open: boolean; onClose: () => void }) {
  const theme = useTheme()
  const catalog = useCatalog()
  const [days, setDays] = useState(7)
  const q = useQuery({ queryKey: ['inbox-stats', days], queryFn: () => api.get<InboxStatsData>('/inbox/stats', { days }), enabled: open })
  const s = q.data
  return (
    <Dialog open={open} onClose={onClose} maxWidth="md" fullWidth>
      <DialogTitle component="div">
        <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
          <Typography variant="h4" sx={{ flex: 1 }}>{t('Thống kê hộp thư')}</Typography>
          <ToggleButtonGroup size="small" exclusive value={days} onChange={(_, v) => v && setDays(v)}>
            {[7, 30, 90].map((d) => <ToggleButton key={d} value={d} sx={{ px: 1.5 }}>{t('{n} ngày', { n: d })}</ToggleButton>)}
          </ToggleButtonGroup>
          <IconButton onClick={onClose} aria-label={t('Đóng')}><CloseCircle size={20} color="currentColor" /></IconButton>
        </Stack>
      </DialogTitle>
      <DialogContent>
        {!s ? <LinearProgress /> : (
          <Stack spacing={2.5}>
            <Grid container spacing={1.5}>
              <Grid size={{ xs: 6, md: 3 }}><Tile label={t('Tin khách gửi')} value={String(s.customer_messages)}
                hint={t('{n} cuộc trò chuyện', { n: s.conversations })} /></Grid>
              <Grid size={{ xs: 6, md: 3 }}><Tile label={t('Bot tự xử lý')} value={s.bot_share == null ? '-' : `${s.bot_share}%`}
                hint={t('{n} cuộc không cần bạn', { n: s.bot_only })} /></Grid>
              <Grid size={{ xs: 6, md: 3 }}><Tile label={t('Thời gian trả lời')} value={fmtWait(s.median_wait)}
                hint={s.within_5min == null ? undefined : t('{n}% trong 5 phút', { n: s.within_5min })} /></Grid>
              <Grid size={{ xs: 6, md: 3 }}><Tile label={t('Đang chờ trả lời')} value={String(s.unanswered)}
                hint={t('Bot {a} · Bạn {b}', { a: fmtWait(s.median_wait_ai), b: fmtWait(s.median_wait_human) })} /></Grid>
            </Grid>
            <Suspense fallback={<LinearProgress />}>
              <Chart type="bar" height={220}
                series={[{ name: t('Khách'), data: s.series.map((d) => d.customer) }, { name: t('Bot'), data: s.series.map((d) => d.ai) },
                  { name: t('Bạn'), data: s.series.map((d) => d.human) }]}
                options={{
                  chart: { toolbar: { show: false }, fontFamily: 'Inter', background: 'transparent' },
                  colors: ['#4680FF', '#2CA87F', '#E58A00'], dataLabels: { enabled: false },
                  legend: { position: 'top', horizontalAlign: 'right' },
                  plotOptions: { bar: { columnWidth: days > 30 ? '80%' : '55%', borderRadius: 3 } },
                  grid: { borderColor: theme.palette.divider, strokeDashArray: 4 },
                  xaxis: { categories: s.series.map((d) => d.day.slice(8) + '/' + d.day.slice(5, 7)), labels: { hideOverlappingLabels: true, rotate: 0 } },
                  yaxis: { labels: { formatter: (v) => String(Math.round(v)) } }, theme: { mode: theme.palette.mode },
                }} />
            </Suspense>
            <Box>
              <Typography variant="subtitle1" sx={{ mb: 1 }}>{t('Theo kênh')}</Typography>
              {s.channels.length === 0 ? <Typography color="text.secondary">{t('Chưa có tin nhắn nào trong khoảng này.')}</Typography> : (
                <Table size="small">
                  <TableHead><TableRow>
                    <TableCell>{t('Kênh')}</TableCell><TableCell align="right">{t('Cuộc')}</TableCell>
                    <TableCell align="right">{t('Tin khách')}</TableCell><TableCell align="right">{t('Bot trả lời')}</TableCell>
                    <TableCell align="right">{t('Bạn trả lời')}</TableCell><TableCell align="right">{t('Trả lời sau')}</TableCell>
                  </TableRow></TableHead>
                  <TableBody>
                    {s.channels.map((c) => {
                      const def = channelDef(catalog.data, c.channel)
                      return (
                        <TableRow key={c.channel}>
                          <TableCell><Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
                            <ChannelBadge channel={c.channel} catalog={catalog.data} /><span>{def ? t(def.name) : c.channel}</span></Stack></TableCell>
                          <TableCell align="right">{c.conversations}</TableCell>
                          <TableCell align="right">{c.customer}</TableCell>
                          <TableCell align="right">{c.ai}</TableCell>
                          <TableCell align="right">{c.human}</TableCell>
                          <TableCell align="right"><Tooltip title={t('Trung vị: một nửa số lần khách được trả lời nhanh hơn mức này')}><span>{fmtWait(c.median_wait)}</span></Tooltip></TableCell>
                        </TableRow>
                      )
                    })}
                  </TableBody>
                </Table>
              )}
            </Box>
            <Typography variant="caption" color="text.secondary">
              {t('Thời gian trả lời tính từ tin đầu tiên khách gửi tới lúc bot hoặc bạn trả lời. "Bot tự xử lý" là cuộc khách có nhắn mà không cần bạn trả lời hay chuyển cho nhân viên. Không tính chat của chính bạn.')}
            </Typography>
          </Stack>
        )}
      </DialogContent>
    </Dialog>
  )
}
