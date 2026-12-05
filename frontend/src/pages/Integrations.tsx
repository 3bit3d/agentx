import { Alert, Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, IconButton, MenuItem, Stack, Table, TableBody, TableCell, TableHead, TableRow, TextField, Typography } from '@mui/material'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useSnackbar } from 'notistack'
import { Add, Copy, Link21, Trash } from 'iconsax-react'
import { useState } from 'react'
import { api } from '../api/client'
import type { Agent } from '../api/types'
import { EmptyState, MainCard, PageHeader, timeAgo, useConfirm } from '../components/ui'
import { t } from '../i18n'

interface Hook { id: string; name: string; prompt: string; agent: string | null; enabled: boolean; last_called_at: number | null; created_at: number }

export default function Integrations() {
  const qc = useQueryClient()
  const { enqueueSnackbar } = useSnackbar()
  const { confirm, dialog } = useConfirm()
  const [form, setForm] = useState<{ name: string; prompt: string; agent: string } | null>(null)
  const [created, setCreated] = useState<(Hook & { token: string; url: string }) | null>(null)
  const hooks = useQuery({ queryKey: ['webhooks'], queryFn: () => api.get<Hook[]>('/webhooks') })
  const agents = useQuery({ queryKey: ['agents'], queryFn: () => api.get<Agent[]>('/agents') })
  const copy = (text: string) => { navigator.clipboard.writeText(text); enqueueSnackbar(t('Đã chép'), { variant: 'success' }) }

  const create = async () => {
    if (!form?.name || !form.prompt) return
    const res = await api.post<Hook & { token: string; url: string }>('/webhooks', { ...form, agent: form.agent || null })
    setForm(null)
    setCreated(res)
    qc.invalidateQueries({ queryKey: ['webhooks'] })
  }
  const remove = async (h: Hook) => {
    if (!(await confirm(t('Xoá webhook?'), t('Ứng dụng đang gọi link này sẽ nhận lỗi 401.')))) return
    await api.del(`/webhooks/${h.id}`)
    qc.invalidateQueries({ queryKey: ['webhooks'] })
  }
  const base = `${location.origin}/hooks/`

  return (
    <>
      {dialog}
      <PageHeader title={t('Webhook')} crumbs={[t('Công việc')]} subtitle={t('Cho ứng dụng khác (shop, form, n8n, Zapier…) gọi AgentX. Mỗi lần gọi tạo một nhiệm vụ nền.')}
        actions={<Button variant="contained" startIcon={<Add size={18} color="currentColor" />} onClick={() => setForm({ name: '', prompt: '', agent: '' })}>{t('Webhook mới')}</Button>} />
      <MainCard content={false}>
        {hooks.data?.length === 0 ? <EmptyState icon={<Link21 size={26} color="currentColor" />} title={t('Chưa có webhook')} text={t('Ví dụ: đơn hàng mới → AgentX kiểm tra tồn kho và soạn tin nhắn xác nhận.')} /> : (
          <Table>
            <TableHead><TableRow><TableCell>{t('Tên')}</TableCell><TableCell>{t('Link')}</TableCell><TableCell>{t('Gọi gần nhất')}</TableCell><TableCell /></TableRow></TableHead>
            <TableBody>
              {(hooks.data ?? []).map((h) => (
                <TableRow key={h.id} hover>
                  <TableCell><Typography variant="h6">{h.name}</Typography><Typography variant="caption">{h.prompt.slice(0, 80)}</Typography></TableCell>
                  <TableCell><Stack direction="row" sx={{ alignItems: 'center' }}><Typography sx={{ fontFamily: 'monospace', fontSize: 12.5 }}>{base}{h.id}</Typography><IconButton size="small" aria-label={t('Sao chép')} onClick={() => copy(base + h.id)}><Copy size={14} color="currentColor" /></IconButton></Stack></TableCell>
                  <TableCell sx={{ whiteSpace: 'nowrap' }}>{timeAgo(h.last_called_at)}</TableCell>
                  <TableCell align="right"><IconButton aria-label={t('Xoá')} onClick={() => remove(h)}><Trash size={16} color="currentColor" /></IconButton></TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </MainCard>

      <Dialog open={!!form} onClose={() => setForm(null)} fullWidth maxWidth="sm">
        <DialogTitle>{t('Webhook mới')}</DialogTitle>
        {form && (
          <DialogContent><Stack spacing={2} sx={{ mt: 1 }}>
            <TextField label={t('Tên')} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} autoFocus />
            <TextField label={t('AgentX làm gì với dữ liệu nhận được?')} multiline minRows={4} value={form.prompt} onChange={(e) => setForm({ ...form, prompt: e.target.value })} />
            <TextField select label={t('Trợ lý')} value={form.agent} onChange={(e) => setForm({ ...form, agent: e.target.value })}>
              <MenuItem value="">AgentX</MenuItem>{(agents.data ?? []).map((a) => <MenuItem key={a.slug} value={a.slug}>{a.name}</MenuItem>)}
            </TextField>
          </Stack></DialogContent>
        )}
        <DialogActions sx={{ px: 3, pb: 2 }}><Button color="secondary" onClick={() => setForm(null)}>{t('Huỷ')}</Button><Button variant="contained" onClick={create}>{t('Tạo')}</Button></DialogActions>
      </Dialog>

      <Dialog open={!!created} onClose={() => setCreated(null)} fullWidth maxWidth="sm">
        <DialogTitle>{t('Webhook đã sẵn sàng')}</DialogTitle>
        {created && (
          <DialogContent>
            <Alert severity="warning" sx={{ mb: 2 }}>{t('Chép token ngay: vì lý do bảo mật nó chỉ hiện một lần.')}</Alert>
            <Stack spacing={1.5}>
              {[['Link (POST)', created.url], ['Token', created.token]].map(([k, v]) => (
                <Box key={k}><Typography variant="overline">{k}</Typography>
                  <Stack direction="row" sx={{ alignItems: 'center', bgcolor: 'background.default', borderRadius: 2, px: 1.5, py: 1 }}>
                    <Typography sx={{ fontFamily: 'monospace', fontSize: 13, flex: 1, wordBreak: 'break-all' }}>{v}</Typography>
                    <IconButton size="small" onClick={() => copy(v)}><Copy size={16} color="currentColor" /></IconButton>
                  </Stack></Box>
              ))}
              <Typography variant="overline">{t('Thử bằng lệnh')}</Typography>
              <Box component="pre" sx={{ m: 0, p: 1.5, bgcolor: '#131920', color: '#E7EAEE', borderRadius: 2, fontSize: 12, whiteSpace: 'pre-wrap' }}>
                {`curl -X POST "${created.url}" -H "Authorization: Bearer ${created.token}" -d '{"hello":"world"}'`}
              </Box>
            </Stack>
          </DialogContent>
        )}
        <DialogActions sx={{ px: 3, pb: 2 }}><Button variant="contained" onClick={() => setCreated(null)}>{t('Xong')}</Button></DialogActions>
      </Dialog>
    </>
  )
}
