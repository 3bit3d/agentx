import { Alert, Avatar, Button, Grid, Stack, TextField, Typography } from '@mui/material'
import { useQueryClient } from '@tanstack/react-query'
import { useSnackbar } from 'notistack'
import { useState } from 'react'
import { api } from '../api/client'
import { MainCard, PageHeader } from '../components/ui'
import { TwoFactor } from '../components/TwoFactor'
import { UsersCard } from '../components/UsersCard'
import { useAuth } from '../hooks/auth'
import { t } from '../i18n'

/** No account yet: AgentX is open on this machine. The owner can add an account (and a password) any time. */
function CreateAccount() {
  const { refresh } = useAuth()
  const { enqueueSnackbar } = useSnackbar()
  const [form, setForm] = useState({ display_name: '', username: '', password: '', again: '' })
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) => setForm({ ...form, [k]: e.target.value })

  const create = async () => {
    setErr('')
    if (form.password.length < 8) return setErr(t('Mật khẩu cần ít nhất 8 ký tự'))
    if (form.password !== form.again) return setErr(t('Hai lần nhập không khớp'))
    setBusy(true)
    try {
      await api.post('/auth/setup', { username: form.username.trim(), password: form.password, display_name: form.display_name.trim() })
      enqueueSnackbar(t('Đã tạo tài khoản. Từ giờ AgentX cần đăng nhập.'), { variant: 'success' })
      await refresh()
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }

  return (
    <Grid container spacing={3}>
      <Grid size={{ xs: 12, md: 5 }}>
        <MainCard>
          <Stack spacing={1.5} sx={{ alignItems: 'center', py: 2, textAlign: 'center' }}>
            <Avatar sx={{ width: 72, height: 72, fontSize: 28, bgcolor: 'primary.main' }}>{t('Bạn')[0]}</Avatar>
            <Typography variant="h4">{t('Đang dùng không cần đăng nhập')}</Typography>
            <Typography color="text.secondary">{t('Chưa có tài khoản nên AgentX mở thẳng, không hỏi mật khẩu. Chế độ này chỉ dùng được ngay trên máy đang chạy AgentX; máy khác trong mạng sẽ bị chặn.')}</Typography>
          </Stack>
        </MainCard>
      </Grid>
      <Grid size={{ xs: 12, md: 7 }}>
        <MainCard title={t('Tạo tài khoản')}>
          <Stack spacing={2} component="form" onSubmit={(e: React.FormEvent) => { e.preventDefault(); create() }}>
            <Alert severity="info">{t('Tạo tài khoản khi bạn muốn đặt mật khẩu, hoặc muốn mở AgentX từ điện thoại hay máy khác. Sau khi tạo, mọi lần mở đều cần đăng nhập.')}</Alert>
            <TextField label={t('Tên hiển thị')} value={form.display_name} onChange={set('display_name')} />
            <TextField label={t('Tên đăng nhập')} autoComplete="username" required value={form.username} onChange={set('username')} />
            <TextField label={t('Mật khẩu')} type="password" autoComplete="new-password" required value={form.password} onChange={set('password')} helperText={t('Ít nhất 8 ký tự')} />
            <TextField label={t('Nhập lại mật khẩu')} type="password" autoComplete="new-password" required value={form.again} onChange={set('again')} />
            {err && <Alert severity="error">{err}</Alert>}
            <Button type="submit" variant="contained" sx={{ alignSelf: 'flex-start' }} disabled={busy || form.username.trim().length < 2 || !form.password}>{t('Tạo tài khoản')}</Button>
          </Stack>
        </MainCard>
      </Grid>
    </Grid>
  )
}

export default function Account() {
  const { status, refresh, logout } = useAuth()
  const qc = useQueryClient()
  const { enqueueSnackbar } = useSnackbar()
  const user = status?.user
  const [name, setName] = useState(user?.display_name ?? '')
  const [pw, setPw] = useState({ old: '', next: '', again: '' })
  const [err, setErr] = useState('')
  const [removePw, setRemovePw] = useState('')
  const [removeErr, setRemoveErr] = useState('')
  const [removeCode, setRemoveCode] = useState('')

  if (user?.guest) {
    return (
      <>
        <PageHeader title={t('Tài khoản')} crumbs={[t('Hệ thống')]} />
        <CreateAccount />
      </>
    )
  }

  const saveProfile = async () => {
    await api.put('/auth/profile', { display_name: name.trim() })
    await refresh()
    enqueueSnackbar(t('Đã lưu'), { variant: 'success' })
  }
  const changePassword = async () => {
    setErr('')
    if (pw.next.length < 8) return setErr(t('Mật khẩu mới cần ít nhất 8 ký tự'))
    if (pw.next !== pw.again) return setErr(t('Hai lần nhập không khớp'))
    try {
      await api.post('/auth/password', { old_password: pw.old, new_password: pw.next })
      enqueueSnackbar(t('Đã đổi mật khẩu. Vui lòng đăng nhập lại.'), { variant: 'success' })
      await refresh()
    } catch (e) { setErr((e as Error).message) }
  }
  const removeAccount = async () => {
    setRemoveErr('')
    try {
      await api.post('/auth/remove', { password: removePw, code: removeCode })
      enqueueSnackbar(t('Đã bỏ tài khoản'), { variant: 'success' })
      qc.clear()
      await refresh()
    } catch (e) { setRemoveErr((e as Error).message) }
  }

  return (
    <>
      <PageHeader title={t('Tài khoản')} crumbs={[t('Hệ thống')]} />
      <Grid container spacing={3}>
        <Grid size={{ xs: 12, md: 5 }}>
          <Stack spacing={3}>
            <MainCard>
              <Stack spacing={1.5} sx={{ alignItems: 'center', py: 2 }}>
                <Avatar sx={{ width: 72, height: 72, fontSize: 28, bgcolor: 'primary.main' }}>{(user?.display_name || user?.username || '?')[0].toUpperCase()}</Avatar>
                <Typography variant="h4">{user?.display_name}</Typography>
                <Typography color="text.secondary">@{user?.username}</Typography>
              </Stack>
              <Stack spacing={2} sx={{ mt: 2 }}>
                <TextField label={t('Tên hiển thị')} value={name} onChange={(e) => setName(e.target.value)} />
                <Stack direction="row" spacing={1}>
                  <Button variant="contained" disabled={!name.trim() || name === user?.display_name} onClick={saveProfile}>{t('Lưu')}</Button>
                  <Button color="error" variant="outlined" onClick={logout}>{t('Đăng xuất')}</Button>
                </Stack>
              </Stack>
            </MainCard>
            <MainCard title={t('Bỏ tài khoản')}>
              <Stack spacing={2}>
                <Typography color="text.secondary">{t('Xoá tài khoản và quay lại dùng không cần đăng nhập (chỉ trên máy này). Dữ liệu, bộ não và cuộc trò chuyện vẫn giữ nguyên.')}</Typography>
                <TextField size="small" label={t('Nhập mật khẩu để xác nhận')} type="password" autoComplete="current-password" value={removePw} onChange={(e) => setRemovePw(e.target.value)} />
                {user?.two_factor && <TextField size="small" label={t('Mã xác thực')} autoComplete="one-time-code" value={removeCode} onChange={(e) => setRemoveCode(e.target.value)} />}
                {removeErr && <Alert severity="error">{removeErr}</Alert>}
                <Button color="error" variant="outlined" sx={{ alignSelf: 'flex-start' }} disabled={!removePw} onClick={removeAccount}>{t('Bỏ tài khoản')}</Button>
              </Stack>
            </MainCard>
          </Stack>
        </Grid>
        <Grid size={{ xs: 12, md: 7 }}>
          <Stack spacing={3}>
          {user && <TwoFactor user={user} />}
          {user && <UsersCard />}
          <MainCard title={t('Đổi mật khẩu')}>
            <Stack spacing={2}>
              <TextField label={t('Mật khẩu hiện tại')} type="password" autoComplete="current-password" value={pw.old} onChange={(e) => setPw({ ...pw, old: e.target.value })} />
              <TextField label={t('Mật khẩu mới')} type="password" autoComplete="new-password" value={pw.next} onChange={(e) => setPw({ ...pw, next: e.target.value })} />
              <TextField label={t('Nhập lại mật khẩu mới')} type="password" autoComplete="new-password" value={pw.again} onChange={(e) => setPw({ ...pw, again: e.target.value })} />
              {err && <Alert severity="error">{err}</Alert>}
              <Alert severity="info">{t('Đổi mật khẩu sẽ đăng xuất mọi thiết bị khác.')}</Alert>
              <Button variant="contained" sx={{ alignSelf: 'flex-start' }} onClick={changePassword}>{t('Đổi mật khẩu')}</Button>
            </Stack>
          </MainCard>
          </Stack>
        </Grid>
      </Grid>
    </>
  )
}
