// Other people who can log in to this AgentX. They share the same brains, agents and channels; only the owner
// (the first account) adds or removes them.
import { Alert, Avatar, Button, IconButton, Stack, TextField, Tooltip, Typography } from '@mui/material'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useSnackbar } from 'notistack'
import { Trash } from 'iconsax-react'
import { useState } from 'react'
import { api } from '../api/client'
import { t } from '../i18n'
import { MainCard, SoftChip, useConfirm } from './ui'

type Person = { id: number; username: string; display_name: string; created_at: number; two_factor: boolean; owner: boolean; me: boolean }

export function UsersCard() {
  const qc = useQueryClient()
  const { enqueueSnackbar } = useSnackbar()
  const { confirm, dialog } = useConfirm()
  const q = useQuery({ queryKey: ['users'], queryFn: () => api.get<Person[]>('/auth/users') })
  const [form, setForm] = useState({ username: '', password: '', display_name: '' })
  const amOwner = !!q.data?.find((u) => u.me)?.owner

  const add = async () => {
    try {
      await api.post('/auth/users', form)
      setForm({ username: '', password: '', display_name: '' })
      qc.invalidateQueries({ queryKey: ['users'] })
      enqueueSnackbar(t('Đã thêm người dùng'), { variant: 'success' })
    } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) }
  }
  const remove = async (u: Person) => {
    if (!(await confirm(t('Xoá tài khoản {name}?', { name: u.display_name || u.username }), t('Người này bị đăng xuất ngay và không vào được AgentX nữa. Dữ liệu chung vẫn giữ nguyên.')))) return
    try { await api.del(`/auth/users/${u.id}`); qc.invalidateQueries({ queryKey: ['users'] }) } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) }
  }

  return (
    <MainCard title={t('Người dùng')}>
      {dialog}
      <Stack spacing={1.5}>
        <Typography color="text.secondary">{t('Mọi người có tài khoản dùng chung bộ não, trợ lý và kênh của AgentX này. Cần không gian riêng cho từng người thì chạy mỗi người một AgentX (xem hướng dẫn cài lên máy chủ).')}</Typography>
        {q.data?.map((u) => (
          <Stack key={u.id} direction="row" spacing={1.5} sx={{ alignItems: 'center' }}>
            <Avatar sx={{ width: 34, height: 34, fontSize: 15 }}>{(u.display_name || u.username)[0].toUpperCase()}</Avatar>
            <Stack sx={{ flex: 1, minWidth: 0 }}>
              <Typography noWrap sx={{ fontWeight: 600 }}>{u.display_name || u.username}{u.me ? ` (${t('bạn')})` : ''}</Typography>
              <Typography variant="caption" color="text.secondary">@{u.username}{u.two_factor ? ` · ${t('Xác thực 2 bước')}` : ''}</Typography>
            </Stack>
            {u.owner && <SoftChip label={t('Chủ sở hữu')} color="#4680FF" />}
            {amOwner && !u.owner && <Tooltip title={t('Xoá')}><IconButton size="small" aria-label={t('Xoá')} onClick={() => remove(u)}><Trash size={16} color="currentColor" /></IconButton></Tooltip>}
          </Stack>
        ))}
        {amOwner && (
          <Stack spacing={1.25} sx={{ pt: 1 }}>
            <Typography variant="subtitle2">{t('Thêm người dùng')}</Typography>
            <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1}>
              <TextField size="small" label={t('Tên hiển thị')} value={form.display_name} onChange={(e) => setForm({ ...form, display_name: e.target.value })} fullWidth />
              <TextField size="small" label={t('Tên đăng nhập')} value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} fullWidth />
            </Stack>
            <TextField size="small" type="password" autoComplete="new-password" label={t('Mật khẩu (ít nhất 8 ký tự)')} value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
            <Button variant="contained" sx={{ alignSelf: 'flex-start' }} disabled={form.username.trim().length < 2 || form.password.length < 8} onClick={add}>{t('Thêm')}</Button>
          </Stack>
        )}
        {!amOwner && q.data && <Alert severity="info">{t('Chỉ chủ sở hữu mới thêm hoặc xoá người dùng.')}</Alert>}
      </Stack>
    </MainCard>
  )
}
