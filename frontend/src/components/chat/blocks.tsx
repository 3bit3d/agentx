// Interactive blocks the model may put in an answer (see backend services/cards.py):
//   <!-- AGENTX_ASK: {"question", "options": [{"label", "desc"}]} -->           choice buttons
//   <!-- AGENTX_CARD: {"type": "chart" | "stats" | "buttons", ...} -->          chart, number tiles, reply buttons
// Everything inside is model output: strings are capped, numbers coerced, and a button only sends a chat message.
import { Box, Button, Paper, Stack, Typography, useTheme } from '@mui/material'
import { lazy, Suspense } from 'react'
import { locale } from '../../i18n'

const Chart = lazy(() => import('react-apexcharts'))
const RE = /<!--\s*AGENTX_(ASK|CARD):\s*([\s\S]*?)\s*-->/g
const MAX_TEXT = 80

export type Block =
  | { kind: 'ask'; question: string; options: { label: string; desc?: string }[] }
  | { kind: 'chart'; title: string; chart: 'bar' | 'line'; labels: string[]; series: { name: string; data: number[] }[] }
  | { kind: 'stats'; title: string; items: { label: string; value: string; delta?: string }[] }
  | { kind: 'buttons'; title: string; buttons: { label: string; reply: string }[] }

const txt = (v: unknown, max = MAX_TEXT) => {
  const s = String(v ?? '').replace(/\s+/g, ' ').trim()
  return s.length > max ? s.slice(0, max - 1) + '…' : s
}
const num = (v: unknown) => {
  const n = typeof v === 'number' ? v : parseFloat(String(v ?? '').replace(/[^\d.-]/g, ''))
  return Number.isFinite(n) ? n : 0
}
const arr = (v: unknown): Record<string, unknown>[] => (Array.isArray(v) ? v.filter((x) => x && typeof x === 'object') : [])

function toBlock(kind: string, raw: string): Block | null {
  let o: Record<string, unknown>
  try { o = JSON.parse(raw) } catch { return null }
  if (!o || typeof o !== 'object') return null
  if (kind === 'ASK') {
    const options = arr(o.options).slice(0, 4).map((x) => ({ label: txt(x.label), desc: x.desc ? txt(x.desc, 140) : undefined })).filter((x) => x.label)
    return options.length ? { kind: 'ask', question: txt(o.question, 200), options } : null
  }
  const title = txt(o.title)
  if (o.type === 'chart') {
    const labels = (Array.isArray(o.labels) ? o.labels : []).slice(0, 24).map((l) => txt(l, 24))
    const series = arr(o.series).slice(0, 3).map((s) => ({ name: txt(s.name, 30), data: (Array.isArray(s.data) ? s.data : []).slice(0, 24).map(num) }))
    return labels.length && series.length ? { kind: 'chart', title, chart: o.kind === 'line' ? 'line' : 'bar', labels, series } : null
  }
  if (o.type === 'stats') {
    const items = arr(o.items).slice(0, 6).map((x) => ({ label: txt(x.label, 40), value: txt(x.value, 24), delta: x.delta ? txt(x.delta, 16) : undefined }))
    return items.length ? { kind: 'stats', title, items } : null
  }
  if (o.type === 'buttons') {
    const buttons = arr(o.buttons).slice(0, 4).map((x) => ({ label: txt(x.label, 40), reply: txt(x.reply ?? x.label, 500) })).filter((x) => x.label)
    return buttons.length ? { kind: 'buttons', title, buttons } : null
  }
  return null
}

/** Split an answer into its markdown text and the blocks to draw under it. Broken blocks vanish. */
export function parseBlocks(content: string): { text: string; blocks: Block[] } {
  const blocks: Block[] = []
  const text = content.replace(RE, (_m, kind: string, raw: string) => {
    const b = toBlock(kind, raw)
    if (b) blocks.push(b)
    return ''
  })
  // a block still being streamed (no closing -->) must not flash as raw text
  return { text: text.replace(/<!--\s*AGENTX_[\s\S]*$/, '').trim(), blocks }
}

const fmt = (v: string) => (/^-?\d+(\.\d+)?$/.test(v) ? Number(v).toLocaleString(locale()) : v)

export function Blocks({ blocks, onReply, disabled }: { blocks: Block[]; onReply: (text: string) => void; disabled?: boolean }) {
  const theme = useTheme()
  if (!blocks.length) return null
  return (
    <Stack spacing={1.25} sx={{ mt: 1.25 }}>
      {blocks.map((b, i) => (
        <Paper key={i} variant="outlined" sx={{ p: 1.75, borderRadius: 2.5 }}>
          {b.kind === 'ask' && (
            <>
              <Typography variant="h6" sx={{ mb: 1 }}>{b.question}</Typography>
              <Stack spacing={0.75}>
                {b.options.map((o, j) => (
                  <Button key={j} variant="outlined" disabled={disabled} onClick={() => onReply(o.label)}
                    sx={{ justifyContent: 'flex-start', textAlign: 'left', textTransform: 'none', borderColor: 'divider', color: 'text.primary', py: 1 }}>
                    <Box><Typography sx={{ fontWeight: 600 }}>{j + 1}. {o.label}</Typography>{o.desc && <Typography variant="caption">{o.desc}</Typography>}</Box>
                  </Button>
                ))}
              </Stack>
            </>
          )}
          {b.kind !== 'ask' && b.title && <Typography variant="h6" sx={{ mb: 1 }}>{b.title}</Typography>}
          {b.kind === 'chart' && (
            <Suspense fallback={<Box sx={{ height: 220 }} />}>
              <Chart type={b.chart} height={230} series={b.series}
                options={{
                  chart: { toolbar: { show: false }, fontFamily: 'Inter', background: 'transparent' }, theme: { mode: theme.palette.mode },
                  colors: ['#4680FF', '#B36AF7', '#2CA87F'], dataLabels: { enabled: false }, stroke: { width: b.chart === 'line' ? 3 : 0, curve: 'smooth' },
                  plotOptions: { bar: { borderRadius: 4, columnWidth: '50%' } }, grid: { borderColor: theme.palette.divider, strokeDashArray: 4 },
                  xaxis: { categories: b.labels }, legend: { show: b.series.length > 1 },
                }} />
            </Suspense>
          )}
          {b.kind === 'stats' && (
            <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(140px, 1fr))', gap: 1 }}>
              {b.items.map((it, j) => (
                <Box key={j} sx={{ bgcolor: 'background.default', borderRadius: 2, p: 1.25 }}>
                  <Typography variant="caption">{it.label}</Typography>
                  <Typography variant="h4">{fmt(it.value)}</Typography>
                  {it.delta && <Typography variant="caption" sx={{ color: it.delta.trim().startsWith('-') ? 'error.main' : 'success.main', fontWeight: 600 }}>{it.delta}</Typography>}
                </Box>
              ))}
            </Box>
          )}
          {b.kind === 'buttons' && (
            <Stack direction="row" spacing={1} useFlexGap sx={{ flexWrap: 'wrap' }}>
              {b.buttons.map((x, j) => <Button key={j} size="small" variant="outlined" disabled={disabled} onClick={() => onReply(x.reply)}>{x.label}</Button>)}
            </Stack>
          )}
        </Paper>
      ))}
    </Stack>
  )
}
