// Ways back to earlier parts of a long chat: a thin rail of ticks (one per question, gold for pinned answers)
// beside the messages, and a bar of pinned answers under the header.
import { Box, Chip, Stack, Tooltip, Typography } from '@mui/material'
import type { ChatMessage } from '../../api/types'
import { preview } from './Message'
import { t } from '../../i18n'

export const jumpTo = (id: number) => {
  const el = document.getElementById(`msg-${id}`)
  if (!el) return
  el.scrollIntoView({ behavior: 'smooth', block: 'start' })
  el.animate([{ background: 'rgba(70,128,255,.18)' }, { background: 'transparent' }], { duration: 1400 })
}

export function MarksRail({ messages }: { messages: ChatMessage[] }) {
  const marks = messages.map((m, i) => ({ m, i })).filter(({ m }) => m.role === 'user' || m.pinned)
  if (messages.length < 6 || marks.length < 2) return null
  return (
    <Box sx={{ position: 'absolute', right: 6, top: 16, bottom: 16, width: 14, zIndex: 1, display: { xs: 'none', md: 'block' } }}>
      <Box sx={{ position: 'absolute', left: 6, top: 0, bottom: 0, width: 2, bgcolor: 'divider', borderRadius: 1 }} />
      {marks.map(({ m, i }) => (
        <Tooltip key={m.id} placement="left" title={<><b>{m.role === 'user' ? t('Bạn hỏi') : `📌 ${t('Đã ghim')}`}</b><br />{preview(m)}</>}>
          <Box onClick={() => jumpTo(m.id)} sx={{
            position: 'absolute', top: `${(i / Math.max(1, messages.length - 1)) * 100}%`, left: m.pinned ? 2 : 3, cursor: 'pointer',
            width: m.pinned ? 10 : 8, height: m.pinned ? 10 : 4, borderRadius: m.pinned ? '50%' : 1,
            bgcolor: m.pinned ? 'warning.main' : 'primary.main', opacity: m.pinned ? 1 : 0.55, transform: 'translateY(-50%)',
            '&:hover': { opacity: 1, transform: 'translateY(-50%) scale(1.4)' }, transition: '.12s',
          }} />
        </Tooltip>
      ))}
    </Box>
  )
}

export function PinBar({ messages }: { messages: ChatMessage[] }) {
  const pinned = messages.filter((m) => m.pinned)
  if (!pinned.length) return null
  return (
    <Stack direction="row" spacing={1} sx={{ alignItems: 'center', px: 2.5, py: 0.75, borderBottom: 1, borderColor: 'divider', overflowX: 'auto', bgcolor: 'background.paper' }}>
      <Typography variant="caption" sx={{ fontWeight: 600, flexShrink: 0 }}>📌 {t('Đã ghim')}</Typography>
      {pinned.map((m) => <Chip key={m.id} size="small" variant="outlined" label={preview(m, 48)} onClick={() => jumpTo(m.id)} sx={{ borderColor: 'warning.light', maxWidth: 280 }} />)}
    </Stack>
  )
}
