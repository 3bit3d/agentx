import { Alert, Box, Button, Card, CardContent, Dialog, DialogActions, DialogContent, DialogTitle, Grid, IconButton, MenuItem, Stack, Switch, TextField, Typography } from '@mui/material'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useSnackbar } from 'notistack'
import { Add, Lamp, Magicpen, Trash } from 'iconsax-react'
import { useState } from 'react'
import { api } from '../api/client'
import type { Memory } from '../api/types'
import { LearnRounds } from '../components/LearnRounds'
import { EmptyState, MainCard, PageHeader, SoftChip, timeAgo, useConfirm } from '../components/ui'
import { t } from '../i18n'

const TYPE_COLOR: Record<string, string> = { fact: '#4680FF', preference: '#B36AF7', project: '#2CA87F' }
const TYPE_LABEL: Record<string, string> = { fact: 'Sự thật', preference: 'Sở thích', project: 'Dự án' }

export default function MemoryPage() {
  const qc = useQueryClient()
  const { enqueueSnackbar } = useSnackbar()
  const { confirm, dialog } = useConfirm()
  const [form, setForm] = useState<{ title: string; body: string; type: string } | null>(null)
  const memories = useQuery({ queryKey: ['memory'], queryFn: () => api.get<Memory[]>('/memory') })
  const status = useQuery({ queryKey: ['learn'], queryFn: () => api.get<{ auto: boolean; last_run: { at: number; saved: number } | null }>('/learn/status') })
  const learn = useMutation({
    mutationFn: () => api.post<{ saved: { title: string }[]; note: string }>('/learn/run', undefined, { hours: 24 }),
    onSuccess: (r) => { enqueueSnackbar(r.note, { variant: r.saved.length ? 'success' : 'info' }); qc.invalidateQueries({ queryKey: ['memory'] }); qc.invalidateQueries({ queryKey: ['learn'] }); qc.invalidateQueries({ queryKey: ['learn-rounds'] }) },
    onError: (e) => enqueueSnackbar((e as Error).message, { variant: 'error' }),
  })

  const save = async () => {
    if (!form?.title.trim() || !form.body.trim()) return
    await api.post('/memory', form)
    setForm(null)
    qc.invalidateQueries({ queryKey: ['memory'] })
  }
  const remove = async (m: Memory) => {
    if (!(await confirm(t('Quên ký ức này?'), m.title))) return
    await api.del(`/memory/${m.slug}`)
    qc.invalidateQueries({ queryKey: ['memory'] })
  }
  const toggleAuto = async (enabled: boolean) => {
    await api.put('/learn/auto', { enabled })
    qc.invalidateQueries({ queryKey: ['learn'] })
  }

  return (
    <>
      {dialog}
      <PageHeader title={t('Trí nhớ & Tự học')} crumbs={[t('Bộ não')]} subtitle={t('Những gì AgentX nhớ về bạn. Mỗi ký ức là một file markdown, sửa hoặc xoá lúc nào cũng được.')}
        actions={<Button variant="contained" startIcon={<Add size={18} color="currentColor" />} onClick={() => setForm({ title: '', body: '', type: 'fact' })}>{t('Thêm ký ức')}</Button>} />
      <Grid container spacing={3}>
        <Grid size={{ xs: 12, md: 4 }}>
          <MainCard title={t('Tự học')}>
            <Stack spacing={2}>
              <Typography color="text.secondary">{t('AgentX đọc các cuộc trò chuyện gần đây và rút ra tối đa 5 ký ức mới mỗi lần (dùng model nền, chế độ chỉ đọc).')}</Typography>
              <Stack direction="row" sx={{ alignItems: 'center', justifyContent: 'space-between' }}>
                <Box><Typography variant="h6">{t('Tự động mỗi 6 giờ')}</Typography><Typography variant="caption">{t('Chạy trong nền khi bật')}</Typography></Box>
                <Switch checked={!!status.data?.auto} onChange={(e) => toggleAuto(e.target.checked)} />
              </Stack>
              <Button variant="contained" startIcon={<Magicpen size={18} color="currentColor" />} disabled={learn.isPending} onClick={() => learn.mutate()}>
                {learn.isPending ? t('Đang học…') : t('Học ngay từ 24 giờ qua')}
              </Button>
              {status.data?.last_run && <Alert severity="info" icon={<Lamp size={18} color="currentColor" />}>{t('Lần gần nhất {ago}: lưu {n} ký ức.', { ago: timeAgo(status.data.last_run.at), n: status.data.last_run.saved })}</Alert>}
            </Stack>
          </MainCard>
          <Box sx={{ mt: 3 }}><LearnRounds /></Box>
        </Grid>
        <Grid size={{ xs: 12, md: 8 }}>
          <Grid container spacing={2}>
            {(memories.data ?? []).map((m) => (
              <Grid key={m.slug} size={{ xs: 12, sm: 6 }}>
                <Card sx={{ height: '100%' }}>
                  <CardContent>
                    <Stack direction="row" spacing={1} sx={{ alignItems: 'center', mb: 1 }}>
                      <SoftChip label={TYPE_LABEL[m.type] ? t(TYPE_LABEL[m.type]) : m.type} color={TYPE_COLOR[m.type] ?? '#5B6B79'} />
                      <Typography variant="caption" sx={{ flex: 1 }}>{m.created}</Typography>
                      <IconButton size="small" aria-label={t('Quên ký ức')} onClick={() => remove(m)}><Trash size={15} color="currentColor" /></IconButton>
                    </Stack>
                    <Typography variant="h5" sx={{ mb: 0.5 }}>{m.title}</Typography>
                    <Typography color="text.secondary" sx={{ whiteSpace: 'pre-wrap' }}>{m.body}</Typography>
                  </CardContent>
                </Card>
              </Grid>
            ))}
            {memories.data?.length === 0 && <Grid size={12}><MainCard><EmptyState icon={<Lamp size={26} color="currentColor" />} title={t('Chưa có ký ức')} text={t('Nói với AgentX “hãy nhớ rằng…” hoặc bấm Học ngay.')} /></MainCard></Grid>}
          </Grid>
        </Grid>
      </Grid>
      <Dialog open={!!form} onClose={() => setForm(null)} fullWidth maxWidth="sm">
        <DialogTitle>{t('Thêm ký ức')}</DialogTitle>
        <DialogContent>
          <Stack spacing={2} sx={{ mt: 1 }}>
            <TextField label={t('Tiêu đề')} value={form?.title ?? ''} onChange={(e) => form && setForm({ ...form, title: e.target.value })} autoFocus />
            <TextField select label={t('Loại')} value={form?.type ?? 'fact'} onChange={(e) => form && setForm({ ...form, type: e.target.value })}>
              {Object.entries(TYPE_LABEL).map(([k, v]) => <MenuItem key={k} value={k}>{t(v)}</MenuItem>)}
            </TextField>
            <TextField label={t('Nội dung')} multiline minRows={4} value={form?.body ?? ''} onChange={(e) => form && setForm({ ...form, body: e.target.value })} />
          </Stack>
        </DialogContent>
        <DialogActions sx={{ px: 3, pb: 2 }}><Button color="secondary" onClick={() => setForm(null)}>{t('Huỷ')}</Button><Button variant="contained" onClick={save}>{t('Lưu')}</Button></DialogActions>
      </Dialog>
    </>
  )
}
