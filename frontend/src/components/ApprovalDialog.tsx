// The assistant (Claude Code) wants to run something outside its allow list: ask the owner, on whatever page they are.
import { Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, Stack, Typography } from '@mui/material'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ShieldTick } from 'iconsax-react'
import { api } from '../api/client'
import { t } from '../i18n'

type Pending = { id: string; tool: string; key: string; summary: string; brain: string; at: number }

const TOOL_LABEL: Record<string, string> = {
  Bash: 'Chạy lệnh', PowerShell: 'Chạy lệnh', Write: 'Ghi tệp', Edit: 'Sửa tệp', MultiEdit: 'Sửa tệp',
  WebFetch: 'Mở trang web', WebSearch: 'Tìm trên web', NotebookEdit: 'Sửa notebook',
}

export function ApprovalDialog({ enabled }: { enabled: boolean }) {
  const qc = useQueryClient()
  const { data } = useQuery({
    queryKey: ['approvals'], enabled, refetchInterval: 15000,
    queryFn: () => api.get<{ pending: Pending[]; always: string[] }>('/chat/approvals'),
  })
  const answer = useMutation({
    mutationFn: (v: { id: string; allow: boolean; always?: boolean }) =>
      api.post(`/chat/approvals/${v.id}`, { allow: v.allow, always: !!v.always }),
    onSettled: () => qc.invalidateQueries({ queryKey: ['approvals'] }),
  })
  const p = data?.pending?.[0]
  if (!p) return null
  const shell = p.key.includes(':')
  const what = shell ? p.key.split(':')[1] : p.tool
  const more = (data?.pending.length ?? 1) - 1
  return (
    <Dialog open maxWidth="sm" fullWidth>
      <DialogTitle sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
        <ShieldTick size={22} color="currentColor" variant="Bulk" />
        {t('Trợ lý xin phép: {action}', { action: t(TOOL_LABEL[p.tool] ?? p.tool) })}
      </DialogTitle>
      <DialogContent>
        <Stack spacing={1.5}>
          <Typography variant="body2" color="text.secondary">
            {t('Trợ lý đang chờ bạn duyệt rồi mới làm tiếp. Không trả lời trong 5 phút thì việc này bị bỏ qua.')}
          </Typography>
          <Box component="pre" sx={{ m: 0, p: 1.5, borderRadius: 1.5, bgcolor: 'action.hover', fontSize: 13, whiteSpace: 'pre-wrap', wordBreak: 'break-all', maxHeight: 240, overflow: 'auto' }}>
            {p.summary}
          </Box>
          {more > 0 && <Typography variant="caption" color="text.secondary">{t('Còn {n} yêu cầu khác đang chờ.', { n: more })}</Typography>}
        </Stack>
      </DialogContent>
      <DialogActions sx={{ flexWrap: 'wrap', gap: 1 }}>
        <Button color="error" disabled={answer.isPending} onClick={() => answer.mutate({ id: p.id, allow: false })}>{t('Từ chối')}</Button>
        <Box sx={{ flex: 1 }} />
        <Button variant="outlined" disabled={answer.isPending} onClick={() => answer.mutate({ id: p.id, allow: true, always: true })}>
          {shell ? t('Luôn cho phép lệnh “{what}”', { what }) : t('Luôn cho phép {what}', { what })}
        </Button>
        <Button variant="contained" disabled={answer.isPending} onClick={() => answer.mutate({ id: p.id, allow: true })}>{t('Cho phép')}</Button>
      </DialogActions>
    </Dialog>
  )
}
