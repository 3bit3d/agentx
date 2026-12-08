import { Alert, Box, Button, Card, CardContent, Stack, TextField, Typography } from '@mui/material'
import { useState, type FormEvent } from 'react'
import { api } from '../api/client'
import { XMark } from '../components/Logo'
import { useAuth } from '../hooks/auth'
import { t } from '../i18n'

export default function Login({ needsSetup, needsToken = false }: { needsSetup: boolean; needsToken?: boolean }) {
  const { refresh } = useAuth()
  const [form, setForm] = useState({ username: '', password: '', display_name: '', setup_token: '' })
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [ticket, setTicket] = useState('')
  const [code, setCode] = useState('')

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setError('')
    setBusy(true)
    try {
      if (ticket) {
        await api.post('/auth/login/2fa', { ticket, code })
      } else {
        const r = await api.post<{ need_2fa?: boolean; ticket?: string }>(needsSetup ? '/auth/setup' : '/auth/login', form)
        if (r.need_2fa && r.ticket) { setTicket(r.ticket); return }
      }
      await refresh()
    } catch (err) {
      setError((err as Error).message)
      if (ticket && /hết hạn|expired/i.test((err as Error).message)) { setTicket(''); setCode('') }
    } finally {
      setBusy(false)
    }
  }

  return (
    <Box sx={{ minHeight: '100vh', display: 'grid', placeItems: 'center', p: 2, background: (t) => t.palette.mode === 'dark' ? '#131920' : 'radial-gradient(1200px 600px at 10% -10%, #EDE4FF 0%, transparent 60%), radial-gradient(900px 500px at 110% 110%, #E1E8FF 0%, transparent 55%), #F8F9FA' }}>
      <Card sx={{ width: '100%', maxWidth: 440, boxShadow: '0 20px 60px rgba(27,46,94,.08)' }}>
        <CardContent sx={{ p: { xs: 3, sm: 4.5 } }}>
          <Stack spacing={1.5} sx={{ alignItems: 'center', mb: 3.5 }}>
            <XMark size={64} />
            <Typography variant="h3" sx={{ background: 'linear-gradient(90deg,#B36AF7,#5B6CFF)', WebkitBackgroundClip: 'text', WebkitTextFillColor: 'transparent' }}>AgentX</Typography>
            <Typography color="text.secondary" sx={{ textAlign: "center" }}>
              {needsSetup ? t('Tạo tài khoản quản trị để bắt đầu. Chỉ bạn mới điều khiển được AgentX.') : t('Đăng nhập để tiếp tục')}
            </Typography>
          </Stack>
          <Box component="form" onSubmit={submit}>
            <Stack spacing={2}>
              {ticket && <>
                <Typography color="text.secondary">{t('Nhập mã 6 số trong ứng dụng xác thực, hoặc một mã dự phòng.')}</Typography>
                <TextField label={t('Mã xác thực')} autoComplete="one-time-code" required autoFocus value={code} onChange={(e) => setCode(e.target.value)} fullWidth
                  slotProps={{ htmlInput: { inputMode: 'text', maxLength: 12 } }} />
              </>}
              {!ticket && needsSetup && needsToken && (
                <TextField label={t('Mã cài đặt')} required value={form.setup_token} onChange={(e) => setForm({ ...form, setup_token: e.target.value })} fullWidth
                  helperText={t('Giá trị AGENTX_SETUP_TOKEN bạn đặt khi chạy AgentX trên máy chủ')} />
              )}
              {!ticket && needsSetup && (
                <TextField label={t('Tên hiển thị')} value={form.display_name} onChange={(e) => setForm({ ...form, display_name: e.target.value })} fullWidth />
              )}
              {!ticket && <TextField label={t('Tên đăng nhập')} autoComplete="username" required value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} fullWidth autoFocus />}
              {!ticket && <TextField label={t('Mật khẩu')} type="password" autoComplete={needsSetup ? 'new-password' : 'current-password'} required value={form.password}
                onChange={(e) => setForm({ ...form, password: e.target.value })} fullWidth helperText={needsSetup ? t('Ít nhất 8 ký tự') : undefined} />}
              {error && <Alert severity="error">{error}</Alert>}
              <Button type="submit" variant="contained" size="large" disabled={busy} fullWidth sx={{ py: 1.2 }}>
                {needsSetup ? t('Tạo tài khoản') : ticket ? t('Xác nhận') : t('Đăng nhập')}
              </Button>
              {ticket && <Button onClick={() => { setTicket(''); setCode(''); setError('') }}>{t('Quay lại')}</Button>}
            </Stack>
          </Box>
        </CardContent>
      </Card>
    </Box>
  )
}
