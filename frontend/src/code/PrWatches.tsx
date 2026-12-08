// Pull requests AgentX keeps an eye on: CI state, fix a red CI, merge a green one.
import { Alert, Box, Button, Checkbox, Chip, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, IconButton, Link, MenuItem, Stack, TextField, Tooltip, Typography } from '@mui/material'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Eye, Refresh, Trash } from 'iconsax-react'
import { useSnackbar } from 'notistack'
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api/client'
import { timeAgo } from '../components/ui'
import { t } from '../i18n'
import { P } from './api'

interface Check { name: string; state: string; url: string }
interface Watch {
  id: string; number: number; title: string; url: string; head: string; state: string; checks: Check[]
  auto_fix: boolean; auto_merge: boolean; method: string; fixes: number; max_fixes: number; note: string; chat: string; checked: number; busy: boolean
}
const STATE: Record<string, [string, string]> = {
  success: ['CI xanh', '#2CA87F'], failure: ['CI lỗi', '#DC2626'], pending: ['CI đang chạy', '#E58A00'], none: ['Không có CI', '#8996A4'], '': ['Chưa kiểm tra', '#8996A4'],
}
const METHOD: Record<string, string> = { squash: 'Squash', merge: 'Merge commit', rebase: 'Rebase' }

export function PrWatches({ pid }: { pid: string }) {
  const qc = useQueryClient()
  const navigate = useNavigate()
  const { enqueueSnackbar } = useSnackbar()
  const [adding, setAdding] = useState(false)
  const watches = useQuery({ queryKey: ['code-watches', pid], queryFn: () => api.get<Watch[]>(`${P(pid)}/watches`), refetchInterval: 30_000 })
  const refresh = () => qc.invalidateQueries({ queryKey: ['code-watches', pid] })
  const fail = (e: unknown) => enqueueSnackbar((e as Error).message, { variant: 'error' })
  const patch = async (w: Watch, body: Partial<Watch>) => { try { await api.patch(`/code/watches/${w.id}`, body); refresh() } catch (e) { fail(e) } }
  const check = async (w: Watch) => { try { await api.post(`/code/watches/${w.id}/check`); refresh() } catch (e) { fail(e) } }
  const remove = async (w: Watch) => { try { await api.del(`/code/watches/${w.id}`); refresh() } catch (e) { fail(e) } }

  return (
    <Box sx={{ mt: 2 }}>
      <Stack direction="row" sx={{ alignItems: 'center', mb: 0.5 }}>
        <Typography variant="overline" sx={{ flex: 1, color: 'text.secondary' }}>{t('Theo dõi CI')}</Typography>
        <Button size="small" startIcon={<Eye size={14} color="currentColor" />} onClick={() => setAdding(true)}>{t('Theo dõi PR')}</Button>
      </Stack>
      {!watches.data?.length && <Typography sx={{ fontSize: 12.5, color: 'text.secondary', px: 0.5 }}>{t('AgentX xem CI của pull request vài phút một lần, báo khi đỏ hay xanh, có thể tự sửa và tự gộp.')}</Typography>}
      {(watches.data ?? []).map((w) => {
        const [label, color] = STATE[w.state] ?? STATE['']
        return (
          <Box key={w.id} sx={{ border: 1, borderColor: 'divider', borderRadius: 2, p: 1, mb: 1 }}>
            <Stack direction="row" spacing={0.5} sx={{ alignItems: 'center' }}>
              <Link href={w.url} target="_blank" rel="noopener" noWrap sx={{ flex: 1, fontSize: 13, fontWeight: 600 }}>#{w.number} {w.title}</Link>
              <Tooltip title={t('Kiểm tra ngay')}><IconButton size="small" aria-label={t('Kiểm tra ngay')} onClick={() => check(w)}><Refresh size={13} color="currentColor" /></IconButton></Tooltip>
              <Tooltip title={t('Thôi theo dõi')}><IconButton size="small" aria-label={t('Thôi theo dõi')} onClick={() => remove(w)}><Trash size={13} color="currentColor" /></IconButton></Tooltip>
            </Stack>
            <Stack direction="row" spacing={0.75} useFlexGap sx={{ alignItems: 'center', flexWrap: 'wrap', mt: 0.5 }}>
              <Chip size="small" label={w.busy ? t('Đang xử lý…') : t(label)} sx={{ bgcolor: color, color: '#fff', height: 20, fontSize: 11 }} />
              {w.checked > 0 && <Typography sx={{ fontSize: 11, color: 'text.secondary' }}>{timeAgo(w.checked)}</Typography>}
              {w.fixes > 0 && <Typography sx={{ fontSize: 11, color: 'text.secondary' }}>{t('đã sửa {n}/{max} lần', { n: w.fixes, max: w.max_fixes })}</Typography>}
            </Stack>
            {w.checks.filter((c) => c.state === 'failure').slice(0, 4).map((c) => (
              <Typography key={c.name} noWrap sx={{ fontSize: 11.5, color: '#DC2626' }}>✕ {c.url ? <Link href={c.url} target="_blank" rel="noopener" color="inherit">{c.name}</Link> : c.name}</Typography>
            ))}
            {w.note && <Typography sx={{ fontSize: 11.5, color: 'text.secondary', mt: 0.25 }}>{w.note}</Typography>}
            <Stack direction="row" spacing={1} sx={{ mt: 0.25 }}>
              <FormControlLabel control={<Checkbox size="small" sx={{ p: 0.25 }} checked={w.auto_fix} onChange={(e) => patch(w, { auto_fix: e.target.checked })} />} label={<Typography sx={{ fontSize: 12 }}>{t('Tự sửa')}</Typography>} />
              <FormControlLabel control={<Checkbox size="small" sx={{ p: 0.25 }} checked={w.auto_merge} onChange={(e) => patch(w, { auto_merge: e.target.checked })} />} label={<Typography sx={{ fontSize: 12 }}>{t('Tự gộp')}</Typography>} />
              {w.chat && <Button size="small" sx={{ ml: 'auto', minWidth: 0, fontSize: 12 }} onClick={() => navigate(`/chat/${w.chat}`)}>{t('Xem lần sửa')}</Button>}
            </Stack>
          </Box>
        )
      })}
      {adding && <AddWatch pid={pid} onClose={() => setAdding(false)} onAdded={refresh} />}
    </Box>
  )
}

function AddWatch({ pid, onClose, onAdded }: { pid: string; onClose: () => void; onAdded: () => void }) {
  const { enqueueSnackbar } = useSnackbar()
  const pulls = useQuery({ queryKey: ['code-pulls', pid], queryFn: () => api.get<{ github: boolean; pulls: { number: number; title: string; head: string; draft: boolean }[] }>(`${P(pid)}/pulls`) })
  const [number, setNumber] = useState<number | ''>('')
  const [autoFix, setAutoFix] = useState(false)
  const [autoMerge, setAutoMerge] = useState(false)
  const [method, setMethod] = useState('squash')
  const [busy, setBusy] = useState(false)
  const submit = async () => {
    setBusy(true)
    try {
      await api.post(`${P(pid)}/watches`, { number, auto_fix: autoFix, auto_merge: autoMerge, method })
      onAdded(); onClose()
    } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) } finally { setBusy(false) }
  }
  return (
    <Dialog open onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle>{t('Theo dõi CI của pull request')}</DialogTitle>
      <DialogContent>
        <Stack spacing={2} sx={{ mt: 1 }}>
          {pulls.error && <Alert severity="error">{(pulls.error as Error).message}</Alert>}
          <TextField select label={t('Pull request đang mở')} value={number} onChange={(e) => setNumber(Number(e.target.value))}>
            {(pulls.data?.pulls ?? []).map((p) => <MenuItem key={p.number} value={p.number}>#{p.number} {p.title} · {p.head}</MenuItem>)}
            {pulls.data && !pulls.data.pulls.length && <MenuItem disabled value="">{t('Không có pull request nào đang mở')}</MenuItem>}
          </TextField>
          <FormControlLabel control={<Checkbox checked={autoFix} onChange={(e) => setAutoFix(e.target.checked)} />}
            label={<Box><Typography>{t('Tự sửa khi CI lỗi')}</Typography><Typography variant="caption" color="text.secondary">{t('AI đọc log lỗi, sửa trên một thư mục riêng của nhánh PR, commit rồi AgentX đẩy lên. Tối đa 3 lần cho mỗi PR.')}</Typography></Box>} />
          <FormControlLabel control={<Checkbox checked={autoMerge} onChange={(e) => setAutoMerge(e.target.checked)} />}
            label={<Box><Typography>{t('Tự gộp khi CI xanh')}</Typography><Typography variant="caption" color="text.secondary">{t('Chỉ gộp khi mọi kiểm tra đều qua, PR không phải bản nháp và không xung đột. Quy tắc bảo vệ nhánh trên GitHub vẫn được giữ.')}</Typography></Box>} />
          {autoMerge && (
            <TextField select size="small" label={t('Cách gộp')} value={method} onChange={(e) => setMethod(e.target.value)} sx={{ maxWidth: 220 }}>
              {Object.entries(METHOD).map(([k, v]) => <MenuItem key={k} value={k}>{v}</MenuItem>)}
            </TextField>
          )}
        </Stack>
      </DialogContent>
      <DialogActions><Button onClick={onClose}>{t('Huỷ')}</Button><Button variant="contained" disabled={!number || busy} onClick={submit}>{t('Theo dõi')}</Button></DialogActions>
    </Dialog>
  )
}
