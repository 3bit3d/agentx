import { Box, Button, Divider, Grid, List, ListItem, ListItemText, MenuItem, Stack, Switch, TextField, Typography } from '@mui/material'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useSnackbar } from 'notistack'
import { useEffect, useState } from 'react'
import { api } from '../api/client'
import { BackupCard } from '../components/BackupCard'
import { SharesCard } from '../components/share/SharesCard'
import { MainCard, PageHeader, SoftChip } from '../components/ui'
import { VoiceSettings } from '../components/voice/VoiceSettings'
import { useColorMode } from '../theme/ColorMode'
import { t } from '../i18n'

interface Brain { name: string; active: boolean; notes: number; memories: number }

function Row({ title, text, children }: { title: string; text: string; children: React.ReactNode }) {
  return (
    <Stack direction={{ xs: 'column', sm: 'row' }} spacing={{ xs: 1, sm: 2 }} sx={{ alignItems: { xs: 'stretch', sm: 'center' }, py: 1.5 }}>
      <Box sx={{ flex: 1, minWidth: 0 }}><Typography variant="h6">{title}</Typography><Typography variant="caption">{text}</Typography></Box>
      {children}
    </Stack>
  )
}

export default function Settings() {
  const qc = useQueryClient()
  const { enqueueSnackbar } = useSnackbar()
  const { mode, toggle } = useColorMode()
  const settings = useQuery({ queryKey: ['settings'], queryFn: () => api.get<Record<string, unknown>>('/settings') })
  const brains = useQuery({ queryKey: ['brains'], queryFn: () => api.get<Brain[]>('/brains') })
  const [name, setName] = useState('')
  const [newBrain, setNewBrain] = useState('')
  useEffect(() => { if (settings.data) setName(String(settings.data.assistant_name ?? '')) }, [settings.data])
  const s = settings.data ?? {}

  const patch = async (values: Record<string, unknown>) => {
    await api.patch('/settings', { values })
    qc.invalidateQueries({ queryKey: ['settings'] })
    qc.invalidateQueries({ queryKey: ['auth'] })
    enqueueSnackbar(t('Đã lưu'), { variant: 'success' })
  }
  const activate = async (b: string) => {
    await api.post('/brains/active', { name: b })
    qc.invalidateQueries()
    enqueueSnackbar(t('Đang dùng bộ não “{name}”', { name: b }), { variant: 'success' })
  }
  const createBrain = async () => {
    if (!newBrain.trim()) return
    await api.post('/brains', { name: newBrain.trim() })
    setNewBrain('')
    qc.invalidateQueries({ queryKey: ['brains'] })
  }

  return (
    <>
      <PageHeader title={t('Cài đặt')} crumbs={[t('Hệ thống')]} />
      <Grid container spacing={3}>
        <Grid size={{ xs: 12, lg: 6 }}>
          <MainCard title={t('Chung')}>
            <Row title={t('Tên trợ lý')} text={t('Tên AgentX tự xưng khi trò chuyện')}>
              <Stack direction="row" spacing={1}>
                <TextField size="small" value={name} onChange={(e) => setName(e.target.value)} />
                <Button variant="outlined" disabled={!name.trim() || name === s.assistant_name} onClick={() => patch({ assistant_name: name.trim() })}>{t('Lưu')}</Button>
              </Stack>
            </Row>
            <Divider />
            <Row title={t('Ngôn ngữ trả lời')} text={t('Ngôn ngữ AgentX dùng để trả lời bạn (khác với ngôn ngữ giao diện)')}>
              <TextField select size="small" value={String(s.language ?? 'vi')} onChange={(e) => patch({ language: e.target.value })} sx={{ minWidth: 140 }}>
                <MenuItem value="vi">{t('Tiếng Việt')}</MenuItem><MenuItem value="en">{t('Tiếng Anh')}</MenuItem>
              </TextField>
            </Row>
            <Divider />
            <Row title={t('Giao diện tối')} text={t('Lưu trên trình duyệt này')}><Switch checked={mode === 'dark'} onChange={toggle} /></Row>
            <Divider />
            <Row title={t('Tự chạy nhiệm vụ')} text={t('Nhiệm vụ ở cột “Chờ chạy” được nhận và chạy nền tự động')}><Switch checked={!!s['tasks.auto_dispatch']} onChange={(e) => patch({ 'tasks.auto_dispatch': e.target.checked })} /></Row>
            <Divider />
            <Row title={t('Tự học sau mỗi cuộc trò chuyện')} text={t('Model nền đọc lại và ghi những điều đáng nhớ vào trí nhớ')}><Switch checked={!!s['learning.auto']} onChange={(e) => patch({ 'learning.auto': e.target.checked })} /></Row>
            <Divider />
            <Row title={t('Gợi ý câu tiếp theo')} text={t('Sau mỗi câu trả lời, gợi ý điều bạn có thể hỏi tiếp (Tab để dùng)')}><Switch checked={s['chat.suggest_next'] !== false} onChange={(e) => patch({ 'chat.suggest_next': e.target.checked })} /></Row>
          </MainCard>
        </Grid>
        <Grid size={{ xs: 12, lg: 6 }}>
          <MainCard title={t('Bộ não')}>
            <Typography color="text.secondary" sx={{ mb: 1 }}>{t('Mỗi bộ não là một thư mục ghi chú, trí nhớ, kỹ năng và trợ lý riêng. Ví dụ tách “Công việc” và “Cá nhân”.')}</Typography>
            <List disablePadding>
              {(brains.data ?? []).map((b) => (
                <ListItem key={b.name} divider secondaryAction={b.active ? <SoftChip label={t('Đang dùng')} color="#2CA87F" /> : <Button size="small" onClick={() => activate(b.name)}>{t('Dùng')}</Button>}>
                  <ListItemText primary={b.name} secondary={t('{notes} ghi chú · {memories} trí nhớ', { notes: b.notes, memories: b.memories })} />
                </ListItem>
              ))}
            </List>
            <Stack direction="row" spacing={1} sx={{ mt: 2 }}>
              <TextField size="small" fullWidth placeholder={t('Tên bộ não mới')} value={newBrain} onChange={(e) => setNewBrain(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && createBrain()} />
              <Button variant="contained" onClick={createBrain} disabled={!newBrain.trim()}>{t('Tạo')}</Button>
            </Stack>
          </MainCard>
        </Grid>
        <Grid size={{ xs: 12, lg: 6 }}>
          <VoiceSettings />
        </Grid>
        <Grid size={{ xs: 12, lg: 6 }}>
          <BackupCard />
        </Grid>
        <Grid size={{ xs: 12, lg: 6 }}>
          <SharesCard />
        </Grid>
      </Grid>
    </>
  )
}
