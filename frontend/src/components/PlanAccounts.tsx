// Extra plan accounts for Claude Code or Codex: when one is used up, AgentX moves the turn to the next.
import {
  Alert, Box, Button, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, IconButton, Stack, TextField, Tooltip, Typography,
} from '@mui/material'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useSnackbar } from 'notistack'
import { Login, Trash } from 'iconsax-react'
import { useState } from 'react'
import { api } from '../api/client'
import type { Provider } from '../api/types'
import { t } from '../i18n'
import CliLogin from './CliLogin'
import { SoftChip, useConfirm } from './ui'

type Account = { id: string; name: string; home: string; resting_until: number; installed: boolean; logged_in: boolean | null; detail?: string }

export function PlanAccounts({ provider, onClose }: { provider: Provider; onClose: () => void }) {
  const qc = useQueryClient()
  const { enqueueSnackbar } = useSnackbar()
  const { confirm, dialog } = useConfirm()
  const [name, setName] = useState('')
  const [login, setLogin] = useState<Account | null>(null)
  const key = ['plan-accounts', provider.id]
  const q = useQuery({ queryKey: key, queryFn: () => api.get<Account[]>(`/models/providers/${provider.id}/accounts`) })
  const refresh = () => { qc.invalidateQueries({ queryKey: key }); qc.invalidateQueries({ queryKey: ['models'] }) }

  const add = async () => {
    try {
      const acc = await api.post<Account>(`/models/providers/${provider.id}/accounts`, { name })
      setName('')
      refresh()
      setLogin({ ...acc, home: '', resting_until: 0, installed: true, logged_in: false })
    } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) }
  }
  const remove = async (a: Account) => {
    if (!(await confirm(t('Gỡ tài khoản {name}?', { name: a.name }), t('AgentX xoá thư mục đăng nhập của tài khoản này trên máy. Tài khoản gói của bạn không bị ảnh hưởng.')))) return
    await api.del(`/models/providers/${provider.id}/accounts/${encodeURIComponent(a.id)}`)
    refresh()
  }

  const state = (a: Account): [string, string] => {
    if (a.resting_until) return [t('Hết hạn mức, nghỉ tới {time}', { time: new Date(a.resting_until * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) }), '#E58A00']
    if (a.logged_in === false) return [t('Chưa đăng nhập'), '#DC2626']
    return [a.detail ? t('Đã đăng nhập · {plan}', { plan: a.detail }) : t('Đã đăng nhập'), '#2CA87F']
  }

  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="sm">
      {dialog}
      <DialogTitle>{t('Tài khoản gói của {name}', { name: t(provider.name) })}</DialogTitle>
      <DialogContent>
        <Typography color="text.secondary" sx={{ mb: 2 }}>
          {t('Thêm tài khoản gói khác. Khi tài khoản đang dùng hết hạn mức, AgentX tự chạy lại lượt đó bằng tài khoản kế tiếp và để tài khoản kia nghỉ tới lúc được làm mới.')}
        </Typography>
        {!q.data ? <CircularProgress size={22} /> : (
          <Stack spacing={1.5}>
            {q.data.map((a) => {
              const [label, color] = state(a)
              return (
                <Stack key={a.id} direction="row" spacing={1.5} sx={{ alignItems: 'center' }}>
                  <Box sx={{ flex: 1, minWidth: 0 }}>
                    <Typography sx={{ fontWeight: 600 }}>{a.id === 'main' ? t('Tài khoản chính') : a.name}</Typography>
                    <SoftChip label={label} color={color} />
                  </Box>
                  <Button size="small" variant={a.logged_in === false ? 'contained' : 'outlined'} startIcon={<Login size={15} color="currentColor" />} onClick={() => setLogin(a)}>
                    {a.logged_in === false ? t('Đăng nhập') : t('Đăng nhập lại')}
                  </Button>
                  {a.id !== 'main' && <Tooltip title={t('Gỡ')}><IconButton size="small" onClick={() => remove(a)}><Trash size={16} color="currentColor" /></IconButton></Tooltip>}
                </Stack>
              )
            })}
          </Stack>
        )}
        <Stack direction="row" spacing={1} sx={{ mt: 3 }}>
          <TextField size="small" fullWidth value={name} onChange={(e) => setName(e.target.value)} placeholder={t('Tên tài khoản, ví dụ: Gói công ty')}
            onKeyDown={(e) => { if (e.key === 'Enter' && name.trim()) add() }} />
          <Button variant="contained" disabled={!name.trim()} onClick={add} sx={{ whiteSpace: 'nowrap' }}>{t('Thêm tài khoản')}</Button>
        </Stack>
        {provider.id === 'claude-cli' && <Alert severity="info" sx={{ mt: 2 }}>{t('Khi đăng nhập tài khoản phụ, hãy chọn đúng tài khoản Claude khác trên trang đăng nhập (đăng xuất claude.ai trong trình duyệt trước nếu cần).')}</Alert>}
      </DialogContent>
      <DialogActions sx={{ px: 3, pb: 2 }}><Button onClick={onClose}>{t('Đóng')}</Button></DialogActions>
      {login && <CliLogin provider={provider} account={login} onClose={() => setLogin(null)} onDone={refresh} />}
    </Dialog>
  )
}
