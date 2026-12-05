// Account › two-step login: turn on with a QR code, backup codes, turn off.
import { Alert, Box, Button, Chip, Stack, TextField, Typography } from '@mui/material'
import { ShieldTick } from 'iconsax-react'
import QRCode from 'qrcode'
import { useSnackbar } from 'notistack'
import { useEffect, useState } from 'react'
import { api } from '../api/client'
import type { User } from '../api/types'
import { useAuth } from '../hooks/auth'
import { t } from '../i18n'
import { MainCard } from './ui'

function Codes({ codes, onDone }: { codes: string[]; onDone: () => void }) {
  const text = codes.join('\n')
  return (
    <Stack spacing={1.5}>
      <Alert severity="warning">{t('Lưu các mã dự phòng này ở nơi an toàn. Mỗi mã dùng được một lần khi bạn mất điện thoại. Chúng chỉ hiện lần này.')}</Alert>
      <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: 1, fontFamily: 'ui-monospace, Consolas, monospace', fontSize: 15, p: 2, bgcolor: 'background.default', borderRadius: 2 }}>
        {codes.map((c) => <span key={c}>{c}</span>)}
      </Box>
      <Stack direction="row" spacing={1}>
        <Button variant="outlined" onClick={() => navigator.clipboard.writeText(text)}>{t('Chép')}</Button>
        <Button variant="outlined" onClick={() => {
          const a = document.createElement('a')
          a.href = URL.createObjectURL(new Blob([text + '\n'], { type: 'text/plain' }))
          a.download = 'agentx-backup-codes.txt'
          a.click()
        }}>{t('Tải xuống')}</Button>
        <Button variant="contained" onClick={onDone}>{t('Đã lưu xong')}</Button>
      </Stack>
    </Stack>
  )
}

export function TwoFactor({ user }: { user: User }) {
  const { refresh } = useAuth()
  const { enqueueSnackbar } = useSnackbar()
  const [setup, setSetup] = useState<{ secret: string; uri: string } | null>(null)
  const [qr, setQr] = useState('')
  const [code, setCode] = useState('')
  const [codes, setCodes] = useState<string[] | null>(null)
  const [confirm, setConfirm] = useState<'disable' | 'codes' | null>(null)
  const [pw, setPw] = useState('')
  const [err, setErr] = useState('')

  useEffect(() => {
    if (setup) QRCode.toDataURL(setup.uri, { margin: 1, width: 200 }).then(setQr)
  }, [setup])

  const start = async () => { setErr(''); setCode(''); setSetup(await api.post('/auth/2fa/setup')) }
  const enable = async () => {
    setErr('')
    try {
      const r = await api.post<{ backup_codes: string[] }>('/auth/2fa/enable', { code })
      setSetup(null); setCodes(r.backup_codes); await refresh()
    } catch (e) { setErr((e as Error).message) }
  }
  const confirmed = async () => {
    setErr('')
    try {
      if (confirm === 'disable') {
        await api.post('/auth/2fa/disable', { password: pw, code })
        enqueueSnackbar(t('Đã tắt đăng nhập 2 bước'), { variant: 'success' })
      } else {
        const r = await api.post<{ backup_codes: string[] }>('/auth/2fa/backup-codes', { password: pw, code })
        setCodes(r.backup_codes)
      }
      setConfirm(null); setPw(''); setCode(''); await refresh()
    } catch (e) { setErr((e as Error).message) }
  }

  return (
    <MainCard title={<Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}><ShieldTick size={20} color="currentColor" /><span>{t('Đăng nhập 2 bước')}</span>
      {user.two_factor && <Chip size="small" color="success" label={t('Đang bật')} />}</Stack>}>
      {codes ? <Codes codes={codes} onDone={() => setCodes(null)} /> : setup ? (
        <Stack spacing={2}>
          <Typography color="text.secondary">{t('Quét mã bằng ứng dụng xác thực (Google Authenticator, Microsoft Authenticator, 1Password…), rồi nhập mã 6 số nó hiện ra.')}</Typography>
          <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2} sx={{ alignItems: 'center' }}>
            {qr && <Box component="img" src={qr} alt={t('Mã QR đăng nhập 2 bước')} sx={{ width: 180, height: 180, bgcolor: '#fff', p: 1, borderRadius: 2 }} />}
            <Stack spacing={1} sx={{ minWidth: 0 }}>
              <Typography sx={{ fontSize: 13, color: 'text.secondary' }}>{t('Không quét được? Nhập khoá này vào ứng dụng:')}</Typography>
              <Typography sx={{ fontFamily: 'ui-monospace, Consolas, monospace', wordBreak: 'break-all', fontSize: 14 }}>{setup.secret.replace(/(.{4})/g, '$1 ').trim()}</Typography>
            </Stack>
          </Stack>
          <TextField label={t('Mã 6 số')} value={code} onChange={(e) => setCode(e.target.value)} autoComplete="one-time-code" sx={{ maxWidth: 220 }}
            onKeyDown={(e) => e.key === 'Enter' && enable()} slotProps={{ htmlInput: { inputMode: 'numeric', maxLength: 6 } }} />
          {err && <Alert severity="error">{err}</Alert>}
          <Stack direction="row" spacing={1}>
            <Button variant="contained" disabled={code.replace(/\D/g, '').length !== 6} onClick={enable}>{t('Bật')}</Button>
            <Button onClick={() => setSetup(null)}>{t('Huỷ')}</Button>
          </Stack>
        </Stack>
      ) : confirm ? (
        <Stack spacing={2}>
          <Typography color="text.secondary">{confirm === 'disable' ? t('Nhập mật khẩu và một mã hiện tại để tắt đăng nhập 2 bước.') : t('Nhập mật khẩu và một mã hiện tại để tạo bộ mã dự phòng mới. Bộ cũ sẽ hết hiệu lực.')}</Typography>
          <TextField size="small" label={t('Mật khẩu')} type="password" autoComplete="current-password" value={pw} onChange={(e) => setPw(e.target.value)} />
          <TextField size="small" label={t('Mã xác thực')} autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} />
          {err && <Alert severity="error">{err}</Alert>}
          <Stack direction="row" spacing={1}>
            <Button variant="contained" color={confirm === 'disable' ? 'error' : 'primary'} disabled={!pw || !code} onClick={confirmed}>{confirm === 'disable' ? t('Tắt') : t('Tạo mã mới')}</Button>
            <Button onClick={() => { setConfirm(null); setErr('') }}>{t('Huỷ')}</Button>
          </Stack>
        </Stack>
      ) : user.two_factor ? (
        <Stack spacing={1.5}>
          <Typography color="text.secondary">{t('Mỗi lần đăng nhập cần thêm mã từ ứng dụng xác thực. Còn {n} mã dự phòng.', { n: user.backup_left ?? 0 })}</Typography>
          <Stack direction="row" spacing={1}>
            <Button variant="outlined" onClick={() => { setConfirm('codes'); setErr('') }}>{t('Tạo mã dự phòng mới')}</Button>
            <Button color="error" variant="outlined" onClick={() => { setConfirm('disable'); setErr('') }}>{t('Tắt')}</Button>
          </Stack>
        </Stack>
      ) : (
        <Stack spacing={1.5}>
          <Typography color="text.secondary">{t('Ngoài mật khẩu, mỗi lần đăng nhập cần thêm mã 6 số từ điện thoại. Nên bật nếu bạn mở AgentX ra Internet.')}</Typography>
          <Button variant="contained" sx={{ alignSelf: 'flex-start' }} onClick={start}>{t('Bật đăng nhập 2 bước')}</Button>
        </Stack>
      )}
    </MainCard>
  )
}
