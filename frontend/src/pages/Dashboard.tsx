import { Box, Button, Card, CardContent, Grid, LinearProgress, List, ListItemButton, ListItemText, Stack, Typography } from '@mui/material'
import { useTheme } from '@mui/material/styles'
import { useQuery } from '@tanstack/react-query'
import { Calendar1, Cpu, DocumentText, MessageText1 } from 'iconsax-react'
import Chart from 'react-apexcharts'
import { useNavigate } from 'react-router-dom'
import { api } from '../api/client'
import type { Overview } from '../api/types'
import { XMark } from '../components/Logo'
import { EmptyState, MainCard, SoftChip, StatCard, fmtNumber, timeAgo } from '../components/ui'
import { t } from '../i18n'

const STATUS_COLOR: Record<string, string> = { queued: '#4680FF', running: '#E58A00', review: '#3EC9D6', done: '#2CA87F', failed: '#DC2626', backlog: '#5B6B79' }
const STATUS_LABEL: Record<string, string> = { queued: 'Chờ chạy', running: 'Đang chạy', review: 'Chờ duyệt', done: 'Xong', failed: 'Lỗi', backlog: 'Để sau' }

export default function Dashboard() {
  const theme = useTheme()
  const navigate = useNavigate()
  const { data: o } = useQuery({ queryKey: ['overview'], queryFn: () => api.get<Overview>('/overview'), refetchInterval: 30_000 })
  if (!o) return <LinearProgress />

  const days = o.usage_by_day
  const tokenBars = days.map((d) => d.input_tokens + d.output_tokens)
  const taskTotal = Object.values(o.tasks).reduce((a, b) => a + b, 0)
  const done = o.tasks.done

  return (
    <Box sx={{ pt: 2 }}>
      <Card sx={{ mb: 3, border: 'none', color: '#fff', position: 'relative', overflow: 'hidden', background: 'linear-gradient(120deg, #5B6CFF 0%, #4680FF 55%, #7D9CFF 100%)' }}>
        <CardContent sx={{ p: { xs: 3, md: 5 }, position: 'relative', zIndex: 1 }}>
          <Typography variant="h2" sx={{ color: '#fff', mb: 1, fontSize: { xs: '1.5rem', md: '1.875rem' }, maxWidth: { md: 'calc(100% - 300px)' } }}>{t('Xin chào, {name} đã sẵn sàng', { name: o.assistant_name })}</Typography>
          <Typography sx={{ opacity: 0.9, maxWidth: 560, mb: 2.5 }}>
            {t('Bộ não “{brain}” có {notes} ghi chú và {memories} ký ức. Model chính: {model} · {modelId}.', {
              brain: o.brain.name, notes: o.brain.notes, memories: o.brain.memories, model: o.model_name, modelId: o.model.model || t('mặc định'),
            })}
          </Typography>
          <Stack direction="row" spacing={1.5} useFlexGap sx={{ flexWrap: 'wrap' }}>
            <Button variant="outlined" onClick={() => navigate('/chat')} sx={{ whiteSpace: 'nowrap', color: '#fff', borderColor: 'rgba(255,255,255,.7)', '&:hover': { borderColor: '#fff', bgcolor: 'rgba(255,255,255,.08)' } }}>{t('Bắt đầu trò chuyện')}</Button>
            <Button variant="text" onClick={() => navigate('/brain')} sx={{ whiteSpace: 'nowrap', color: '#fff' }}>{t('Xem quả cầu nơ-ron →')}</Button>
          </Stack>
        </CardContent>
        <Box sx={{ display: { xs: 'none', sm: 'block' }, position: 'absolute', right: { sm: -40, md: 60 }, top: '50%', transform: 'translateY(-50%)', opacity: 0.95, filter: 'drop-shadow(0 12px 30px rgba(0,0,0,.25))' }}>
          <XMark size={200} color="rgba(255,255,255,.92)" />
        </Box>
        <Box sx={{ position: 'absolute', inset: 0, background: 'radial-gradient(600px 300px at 85% 120%, rgba(255,255,255,.18), transparent 60%)' }} />
      </Card>

      <Grid container spacing={3}>
        <Grid size={{ xs: 12, sm: 6, lg: 3 }}>
          <StatCard title={t('Cuộc trò chuyện')} value={o.chat.sessions} foot={t('{n} tin nhắn', { n: o.chat.messages })} color="#4680FF" icon={<MessageText1 size={20} color="currentColor" variant="Bulk" />} bars={tokenBars.slice(-10)} />
        </Grid>
        <Grid size={{ xs: 12, sm: 6, lg: 3 }}>
          <StatCard title={t('Ghi chú trong bộ não')} value={o.brain.notes} foot={t('{wiki} wiki · {sources} nguồn', { wiki: o.brain.wiki, sources: o.brain.sources })} color="#E58A00" icon={<DocumentText size={20} color="currentColor" variant="Bulk" />} />
        </Grid>
        <Grid size={{ xs: 12, sm: 6, lg: 3 }}>
          <StatCard title={t('Nhiệm vụ')} value={taskTotal} foot={t('{done} xong · {review} chờ duyệt · {running} đang chạy', { done, review: o.tasks.review, running: o.tasks.running })} color="#2CA87F" icon={<Calendar1 size={20} color="currentColor" variant="Bulk" />} bars={Object.values(o.tasks)} />
        </Grid>
        <Grid size={{ xs: 12, sm: 6, lg: 3 }}>
          <StatCard title={t('Token đã dùng')} value={fmtNumber(o.usage.input_tokens + o.usage.output_tokens)} foot={t('{n} lượt · ${cost}', { n: o.usage.turns, cost: o.usage.cost_usd.toFixed(2) })} color="#DC2626" icon={<Cpu size={20} color="currentColor" variant="Bulk" />} bars={tokenBars} />
        </Grid>

        <Grid size={{ xs: 12, lg: 8 }}>
          <MainCard title={t('Mức dùng token 14 ngày')} action={<Button size="small" onClick={() => navigate('/usage')}>{t('Chi tiết')}</Button>}>
            {days.length ? (
              <Chart type="area" height={290}
                series={[{ name: t('Đầu vào'), data: days.map((d) => d.input_tokens) }, { name: t('Đầu ra'), data: days.map((d) => d.output_tokens) }]}
                options={{
                  chart: { toolbar: { show: false }, fontFamily: 'Inter', background: 'transparent' },
                  theme: { mode: theme.palette.mode },
                  colors: ['#4680FF', '#B36AF7'], dataLabels: { enabled: false }, stroke: { curve: 'smooth', width: 2 },
                  fill: { type: 'gradient', gradient: { opacityFrom: 0.35, opacityTo: 0 } },
                  xaxis: { categories: days.map((d) => d.day.slice(5)) }, grid: { borderColor: theme.palette.divider, strokeDashArray: 4 },
                  legend: { position: 'top', horizontalAlign: 'right' },
                }} />
            ) : <EmptyState title={t('Chưa có dữ liệu')} text={t('Số liệu sẽ xuất hiện sau cuộc trò chuyện đầu tiên.')} />}
          </MainCard>
        </Grid>
        <Grid size={{ xs: 12, lg: 4 }}>
          <MainCard title={t('Tiến độ nhiệm vụ')} action={<Button size="small" onClick={() => navigate('/tasks')}>{t('Mở')}</Button>}>
            <Stack spacing={1} sx={{ mb: 2 }}>
              <Stack direction="row" sx={{ justifyContent: 'space-between' }}><Typography variant="h6">{t('Hoàn thành')}</Typography><Typography variant="h6">{taskTotal ? Math.round((done / taskTotal) * 100) : 0}%</Typography></Stack>
              <LinearProgress variant="determinate" value={taskTotal ? (done / taskTotal) * 100 : 0} />
            </Stack>
            <Stack spacing={1.25}>
              {Object.entries(o.tasks).map(([k, v]) => (
                <Stack key={k} direction="row" spacing={1.25} sx={{ alignItems: 'center' }}>
                  <Box sx={{ width: 8, height: 8, borderRadius: '50%', bgcolor: STATUS_COLOR[k] }} />
                  <Typography sx={{ flex: 1 }}>{STATUS_LABEL[k] ? t(STATUS_LABEL[k]) : k}</Typography>
                  <SoftChip label={v} color={STATUS_COLOR[k]} />
                </Stack>
              ))}
            </Stack>
          </MainCard>
        </Grid>

        <Grid size={{ xs: 12, md: 6 }}>
          <MainCard title={t('Trò chuyện gần đây')} content={false} action={<Button size="small" onClick={() => navigate('/chat')}>{t('Xem tất cả')}</Button>}>
            {o.recent_sessions.length ? (
              <List disablePadding>
                {o.recent_sessions.map((s) => (
                  <ListItemButton key={s.id} onClick={() => navigate(`/chat/${s.id}`)} sx={{ px: 2.5, borderRadius: 0, borderBottom: 1, borderColor: 'divider' }}>
                    <ListItemText primary={s.title || t('Cuộc trò chuyện mới')} secondary={t('{n} tin nhắn · {ago}', { n: s.message_count ?? 0, ago: timeAgo(s.updated_at) })} />
                  </ListItemButton>
                ))}
              </List>
            ) : <EmptyState title={t('Chưa có cuộc trò chuyện')} action={<Button variant="contained" onClick={() => navigate('/chat')}>{t('Trò chuyện ngay')}</Button>} />}
          </MainCard>
        </Grid>
        <Grid size={{ xs: 12, md: 6 }}>
          <MainCard title={t('Nhiệm vụ gần đây')} content={false} action={<Button size="small" onClick={() => navigate('/tasks')}>{t('Xem tất cả')}</Button>}>
            {o.recent_tasks.length ? (
              <List disablePadding>
                {o.recent_tasks.map((task) => (
                  <ListItemButton key={task.id} onClick={() => navigate('/tasks')} sx={{ px: 2.5, borderRadius: 0, borderBottom: 1, borderColor: 'divider' }}>
                    <ListItemText primary={task.title} secondary={timeAgo(task.created_at)} />
                    <SoftChip label={STATUS_LABEL[task.status] ? t(STATUS_LABEL[task.status]) : task.status} color={STATUS_COLOR[task.status]} />
                  </ListItemButton>
                ))}
              </List>
            ) : <EmptyState title={t('Chưa có nhiệm vụ')} text={t('Giao một mục tiêu, AgentX sẽ tự làm ở chế độ nền.')} action={<Button variant="contained" onClick={() => navigate('/tasks')}>{t('Giao việc')}</Button>} />}
          </MainCard>
        </Grid>
      </Grid>
    </Box>
  )
}
