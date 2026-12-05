import { Grid, Table, TableBody, TableCell, TableHead, TableRow, TextField, MenuItem, useTheme } from '@mui/material'
import { useQuery } from '@tanstack/react-query'
import { Activity, Coin1, MessageText1, Timer1 } from 'iconsax-react'
import { useState } from 'react'
import Chart from 'react-apexcharts'
import { api } from '../api/client'
import type { UsageDay } from '../api/types'
import { PlanCard } from '../components/PlanMeter'
import { EmptyState, MainCard, PageHeader, StatCard, fmtNumber } from '../components/ui'
import { t } from '../i18n'

interface UsageResp {
  by_day: UsageDay[]
  by_provider: { provider: string; model: string; input_tokens: number; output_tokens: number; cost_usd: number; turns: number }[]
  by_source: { source: string; tokens: number; turns: number }[]
  totals: { input_tokens: number; output_tokens: number; cost_usd: number; turns: number }
}
const SOURCE: Record<string, string> = { chat: 'Trò chuyện', task: 'Nhiệm vụ', schedule: 'Lịch', learn: 'Tự học', telegram: 'Telegram', workflow: 'Quy trình', webhook: 'Webhook' }

export default function Usage() {
  const theme = useTheme()
  const [days, setDays] = useState(30)
  const { data } = useQuery({ queryKey: ['usage', days], queryFn: () => api.get<UsageResp>(`/usage?days=${days}`) })
  if (!data) return null
  const totals = data.totals
  const grid = theme.palette.divider

  return (
    <>
      <PageHeader title={t('Mức dùng')} crumbs={[t('Hệ thống')]} subtitle={t('Token và chi phí ước tính. Với gói CLI, chi phí là con số tham khảo do CLI báo, không phải tiền thật bị trừ.')}
        actions={<TextField select size="small" value={days} onChange={(e) => setDays(Number(e.target.value))} sx={{ minWidth: 140 }}>
          {[7, 30, 90].map((d) => <MenuItem key={d} value={d}>{t('{n} ngày', { n: d })}</MenuItem>)}
        </TextField>} />
      <Grid container spacing={3} sx={{ mb: 3 }}>
        <Grid size={{ xs: 12, sm: 6, lg: 3 }}><StatCard title={t('Lượt chạy')} value={fmtNumber(totals.turns)} color="#4680FF" icon={<Activity size={22} color="currentColor" variant="Bulk" />} bars={data.by_day.map((d) => d.turns)} /></Grid>
        <Grid size={{ xs: 12, sm: 6, lg: 3 }}><StatCard title={t('Token vào')} value={fmtNumber(totals.input_tokens)} color="#2CA87F" icon={<MessageText1 size={22} color="currentColor" variant="Bulk" />} bars={data.by_day.map((d) => d.input_tokens)} /></Grid>
        <Grid size={{ xs: 12, sm: 6, lg: 3 }}><StatCard title={t('Token ra')} value={fmtNumber(totals.output_tokens)} color="#E58A00" icon={<Timer1 size={22} color="currentColor" variant="Bulk" />} bars={data.by_day.map((d) => d.output_tokens)} /></Grid>
        <Grid size={{ xs: 12, sm: 6, lg: 3 }}><StatCard title={t('Chi phí ước tính')} value={`$${totals.cost_usd.toFixed(2)}`} color="#DC2626" icon={<Coin1 size={22} color="currentColor" variant="Bulk" />} bars={data.by_day.map((d) => d.cost_usd)} /></Grid>
      </Grid>
      <Grid container spacing={3}>
        <Grid size={{ xs: 12, lg: 8 }}>
          <MainCard title={t('Token theo ngày')}>
            {data.by_day.length === 0 ? <EmptyState title={t('Chưa có dữ liệu')} text={t('Trò chuyện vài câu để thấy biểu đồ.')} /> : (
              <Chart type="bar" height={320} series={[{ name: t('Vào'), data: data.by_day.map((d) => d.input_tokens) }, { name: t('Ra'), data: data.by_day.map((d) => d.output_tokens) }]}
                options={{
                  chart: { stacked: true, toolbar: { show: false }, fontFamily: 'Inter', background: 'transparent' },
                  colors: ['#4680FF', '#B36AF7'], dataLabels: { enabled: false }, legend: { position: 'top', horizontalAlign: 'right' },
                  plotOptions: { bar: { columnWidth: '45%', borderRadius: 4 } }, grid: { borderColor: grid, strokeDashArray: 4 },
                  xaxis: { categories: data.by_day.map((d) => d.day.slice(5)) }, yaxis: { labels: { formatter: (v) => fmtNumber(v) } },
                  theme: { mode: theme.palette.mode },
                }} />
            )}
          </MainCard>
        </Grid>
        <Grid size={{ xs: 12, lg: 4 }}>
          <MainCard title={t('Theo nguồn')}>
            {data.by_source.length === 0 ? <EmptyState title={t('Chưa có dữ liệu')} /> : (
              <Chart type="donut" height={320} series={data.by_source.map((s) => s.tokens)}
                options={{ labels: data.by_source.map((s) => (SOURCE[s.source] ? t(SOURCE[s.source]) : s.source)), legend: { position: 'bottom' }, chart: { fontFamily: 'Inter', background: 'transparent' },
                  colors: ['#4680FF', '#B36AF7', '#2CA87F', '#E58A00', '#3EC9D6', '#DC2626', '#5B6B79'], theme: { mode: theme.palette.mode }, stroke: { width: 0 } }} />
            )}
          </MainCard>
        </Grid>
        <Grid size={{ xs: 12, lg: 4 }}><PlanCard /></Grid>
        <Grid size={{ xs: 12, lg: 8 }}>
          <MainCard title={t('Theo model')} content={false}>
            <Table>
              <TableHead><TableRow><TableCell>{t('Nhà cung cấp')}</TableCell><TableCell>Model</TableCell><TableCell align="right">{t('Lượt')}</TableCell><TableCell align="right">{t('Token vào')}</TableCell><TableCell align="right">{t('Token ra')}</TableCell><TableCell align="right">{t('Chi phí')}</TableCell></TableRow></TableHead>
              <TableBody>
                {data.by_provider.map((r) => (
                  <TableRow key={r.provider + r.model} hover>
                    <TableCell>{r.provider}</TableCell><TableCell>{r.model}</TableCell><TableCell align="right">{r.turns}</TableCell>
                    <TableCell align="right">{fmtNumber(r.input_tokens)}</TableCell><TableCell align="right">{fmtNumber(r.output_tokens)}</TableCell><TableCell align="right">${r.cost_usd.toFixed(3)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </MainCard>
        </Grid>
      </Grid>
    </>
  )
}
