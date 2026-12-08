// Recent rounds of learning on its own (memories, lessons), each undone in one click.
import { Box, Button, Stack, Tooltip, Typography } from '@mui/material'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useSnackbar } from 'notistack'
import { RotateLeft } from 'iconsax-react'
import { api } from '../api/client'
import { t } from '../i18n'
import { MainCard, SoftChip, timeAgo, useConfirm } from './ui'

type Round = {
  id: number; kind: 'memory' | 'lesson'; title: string; ref: string; created_at: number; undone_at: number | null
  files: { rel: string; change: 'added' | 'changed' | 'removed' }[]
}
const KIND: Record<string, [string, string]> = { memory: ['Ký ức', '#B36AF7'], lesson: ['Bài học', '#2CA87F'] }

export function LearnRounds() {
  const qc = useQueryClient()
  const { enqueueSnackbar } = useSnackbar()
  const { confirm, dialog } = useConfirm()
  const rounds = useQuery({ queryKey: ['learn-rounds'], queryFn: () => api.get<Round[]>('/learn/rounds') })

  const undo = async (r: Round) => {
    if (!(await confirm(t('Hoàn tác lượt học này?'), t('Các tệp nó đã đổi sẽ trở về như trước lượt học: {files}', { files: r.files.map((f) => f.rel).join(', ') })))) return
    try {
      await api.post(`/learn/rounds/${r.id}/undo`)
    } catch (e) {
      const msg = (e as Error).message
      if (!msg.includes('ghi đè') || !(await confirm(t('Tệp đã bị sửa sau lượt học'), msg))) {
        if (!msg.includes('ghi đè')) enqueueSnackbar(msg, { variant: 'error' })
        return
      }
      await api.post(`/learn/rounds/${r.id}/undo`, undefined, { force: true })
    }
    enqueueSnackbar(t('Đã hoàn tác lượt học'), { variant: 'success' })
    for (const k of ['learn-rounds', 'memory', 'agents', 'lessons']) qc.invalidateQueries({ queryKey: [k] })
  }

  const rows = rounds.data ?? []
  return (
    <MainCard title={t('Các lượt tự học')}>
      {dialog}
      <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>{t('Mỗi lần AgentX tự học (ký ức, bài học của trợ lý) là một lượt. Hoàn tác là trả các tệp về như trước lượt đó.')}</Typography>
      {!rows.length ? <Typography color="text.secondary">{t('Chưa có lượt tự học nào.')}</Typography> : (
        <Stack spacing={1.25} sx={{ maxHeight: 420, overflow: 'auto' }}>
          {rows.map((r) => {
            const [label, color] = KIND[r.kind] ?? [r.kind, '#5B6B79']
            return (
              <Stack key={r.id} direction="row" spacing={1} sx={{ alignItems: 'flex-start', opacity: r.undone_at ? 0.55 : 1 }}>
                <Box sx={{ flex: 1, minWidth: 0 }}>
                  <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
                    <SoftChip label={t(label)} color={color} />
                    <Typography variant="caption">{timeAgo(r.created_at)}</Typography>
                  </Stack>
                  <Typography variant="body2" sx={{ mt: 0.5, display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical', overflow: 'hidden' }}>{r.title}</Typography>
                </Box>
                {r.undone_at ? <Typography variant="caption" sx={{ pt: 0.5 }}>{t('Đã hoàn tác')}</Typography> : (
                  <Tooltip title={t('Hoàn tác')}>
                    <Button size="small" color="secondary" startIcon={<RotateLeft size={15} color="currentColor" />} onClick={() => undo(r)}>{t('Hoàn tác')}</Button>
                  </Tooltip>
                )}
              </Stack>
            )
          })}
        </Stack>
      )}
    </MainCard>
  )
}
