import { Box, Chip, LinearProgress, Stack, Tooltip, Typography } from '@mui/material'
import { useQuery } from '@tanstack/react-query'
import { api } from '../api/client'
import type { PlanMeters, PlanWindow } from '../api/types'
import { locale, t } from '../i18n'
import { MainCard } from './ui'

const PROVIDER: Record<string, string> = { 'codex-cli': 'ChatGPT (Codex)', 'claude-cli': 'Claude (Claude Code)' }

export function usePlan() {
  return useQuery({ queryKey: ['plan'], queryFn: () => api.get<PlanMeters>('/plan'), staleTime: 60_000, refetchInterval: 5 * 60_000 })
}

const windowName = (w: PlanWindow) => w.minutes <= 300 ? t('5 giờ') : w.minutes >= 10080 ? t('7 ngày') : t('{n} phút', { n: w.minutes })
const color = (used: number) => used >= 90 ? 'error' : used >= 70 ? 'warning' : 'primary'

function resets(w: PlanWindow): string {
  if (!w.resets_at) return ''
  return t('đặt lại {x}', { x: new Date(w.resets_at * 1000).toLocaleString(locale(), { weekday: 'short', hour: '2-digit', minute: '2-digit' }) })
}

/** A small chip in the chat composer: the fullest subscription window, with the rest in its tooltip. */
export function PlanChip() {
  const { data } = usePlan()
  const snaps = Object.values(data ?? {}).filter((s) => s.windows.length)
  if (!snaps.length) return null
  const top = snaps.flatMap((s) => s.windows).reduce((a, b) => (b.used > a.used ? b : a))
  return (
    <Tooltip title={<Box>{snaps.map((s) => (
      <Box key={s.provider} sx={{ mb: 0.5 }}>
        <b>{PROVIDER[s.provider] ?? s.provider}</b>
        {s.windows.map((w, i) => <div key={i}>{windowName(w)}: {Math.round(w.used)}% {resets(w) && `· ${resets(w)}`}</div>)}
      </Box>
    ))}</Box>}>
      <Chip size="small" variant="outlined" color={color(top.used) === 'primary' ? 'default' : color(top.used)} label={t('Gói: {n}%', { n: Math.round(top.used) })} />
    </Tooltip>
  )
}

/** Usage page card: every window of every subscription plan seen. */
export function PlanCard() {
  const { data } = usePlan()
  const snaps = Object.values(data ?? {})
  return (
    <MainCard title={t('Hạn mức gói đăng ký')}>
      {snaps.length === 0 ? (
        <Typography color="text.secondary">{t('Chưa có số liệu. Sau lượt chat đầu tiên bằng Codex hoặc Claude Code, hạn mức 5 giờ và 7 ngày của gói sẽ hiện ở đây.')}</Typography>
      ) : snaps.map((s) => (
        <Box key={s.provider} sx={{ mb: 2 }}>
          <Typography variant="h6" sx={{ mb: 1 }}>{PROVIDER[s.provider] ?? s.provider}</Typography>
          {s.windows.map((w, i) => (
            <Box key={i} sx={{ mb: 1.25 }}>
              <Stack direction="row" sx={{ justifyContent: 'space-between', mb: 0.5 }}>
                <Typography variant="body2">{windowName(w)}</Typography>
                <Typography variant="body2" color="text.secondary">{Math.round(w.used)}%{resets(w) && ` · ${resets(w)}`}</Typography>
              </Stack>
              <LinearProgress variant="determinate" value={Math.min(100, w.used)} color={color(w.used)} sx={{ height: 6, borderRadius: 3 }} />
            </Box>
          ))}
        </Box>
      ))}
      <Typography variant="caption">{t('Đọc từ nhật ký của CLI, không dùng mật khẩu hay token của bạn.')}</Typography>
    </MainCard>
  )
}
