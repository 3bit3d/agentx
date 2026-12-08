// Python tool plugins from the plugins folder: turn each on after reading it; a changed file turns itself off.
import { Alert, Box, Button, Stack, Switch, Tooltip, Typography } from '@mui/material'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useSnackbar } from 'notistack'
import { Code1, Refresh } from 'iconsax-react'
import { api } from '../api/client'
import { t } from '../i18n'
import { MainCard, SoftChip, useConfirm } from './ui'

type Plugin = { name: string; file: string; description: string; tools: string[]; state: 'off' | 'on' | 'changed' | 'error'; error: string }
const STATE: Record<Plugin['state'], [string, string]> = {
  off: ['Đang tắt', '#5B6B79'], on: ['Đang bật', '#2CA87F'], changed: ['Tệp đã đổi, đã tắt', '#E58A00'], error: ['Lỗi', '#DC2626'],
}

export function PluginsCard() {
  const qc = useQueryClient()
  const { enqueueSnackbar } = useSnackbar()
  const { confirm, dialog } = useConfirm()
  const q = useQuery({ queryKey: ['plugins'], queryFn: () => api.get<{ folder: string; plugins: Plugin[] }>('/plugins') })
  const set = (data: { folder: string; plugins: Plugin[] }) => {
    qc.setQueryData(['plugins'], data)
    qc.invalidateQueries({ queryKey: ['tools'] })
  }
  const toggle = async (p: Plugin, enabled: boolean) => {
    if (enabled && !(await confirm(t('Bật plugin {name}?', { name: p.name }),
      t('Plugin là mã Python chạy trên máy này với quyền của AgentX. Chỉ bật khi bạn đã đọc tệp hoặc tin người viết: {file}', { file: p.file })))) return
    try { set(await api.put(`/plugins/${encodeURIComponent(p.name)}/enabled`, { enabled })) } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) }
  }
  const reload = async () => set(await api.post('/plugins/reload'))
  const data = q.data
  return (
    <MainCard title={t('Plugin Python')} action={<Button size="small" color="secondary" startIcon={<Refresh size={16} color="currentColor" />} onClick={reload}>{t('Quét lại')}</Button>}>
      {dialog}
      <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
        {t('Thả một tệp .py vào thư mục dưới đây là thêm công cụ cho mọi model. Xem README.md trong thư mục để biết cách viết.')}
      </Typography>
      {data && <Typography variant="body2" sx={{ fontFamily: 'monospace', mb: 1.5, wordBreak: 'break-all' }}>{data.folder}</Typography>}
      {data && !data.plugins.length && <Typography color="text.secondary">{t('Chưa có plugin nào trong thư mục.')}</Typography>}
      <Stack spacing={1.5}>
        {data?.plugins.map((p) => {
          const [label, color] = STATE[p.state]
          return (
            <Box key={p.name}>
              <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center' }}>
                <Code1 size={20} color="currentColor" />
                <Box sx={{ flex: 1, minWidth: 0 }}>
                  <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
                    <Typography sx={{ fontWeight: 600 }}>{p.name}</Typography>
                    <SoftChip label={t(label)} color={color} />
                  </Stack>
                  <Typography variant="body2" color="text.secondary">
                    {p.description}{p.description && p.tools.length ? ' · ' : ''}{p.tools.length ? t('Công cụ: {list}', { list: p.tools.join(', ') }) : ''}
                  </Typography>
                </Box>
                <Tooltip title={p.state === 'changed' ? t('Đọc lại tệp rồi bật lại') : ''}>
                  <Switch checked={p.state === 'on' || p.state === 'error'} onChange={(e) => toggle(p, e.target.checked)} />
                </Tooltip>
              </Stack>
              {p.error && <Alert severity="error" sx={{ mt: 1, whiteSpace: 'pre-wrap', fontFamily: 'monospace', fontSize: 12 }}>{p.error}</Alert>}
            </Box>
          )
        })}
      </Stack>
    </MainCard>
  )
}
