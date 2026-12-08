// Sign in to Claude Code or Codex from the Models page: AgentX runs the CLI's own login, which opens the vendor's
// page in this computer's browser. Claude may show a code at the end; it is pasted here and handed to the CLI.
import { Alert, Box, Button, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, Link, Stack, TextField, Typography } from '@mui/material'
import { useEffect, useState } from 'react'
import { api } from '../api/client'
import type { Provider } from '../api/types'
import { t } from '../i18n'

interface LoginState { state: 'idle' | 'waiting' | 'ok' | 'error'; url?: string; error?: string; accepts_code?: boolean }

export default function CliLogin({ provider, account, onClose, onDone }: {
  provider: Provider; account?: { id: string; name: string }; onClose: () => void; onDone: () => void
}) {
  const [s, setS] = useState<LoginState | null>(null)
  const [code, setCode] = useState('')
  const [sending, setSending] = useState(false)
  const base = `/models/providers/${provider.id}/login`
  const q = account && account.id !== 'main' ? `?account=${encodeURIComponent(account.id)}` : ''
  const path = base + q

  const start = async () => {
    setS(null); setCode('')
    setS(await api.post<LoginState>(path))
  }
  useEffect(() => { start() }, []) // eslint-disable-line react-hooks/exhaustive-deps

  // the browser page usually finishes the login by itself: keep asking until the CLI says so
  useEffect(() => {
    if (s?.state !== 'waiting') return
    const timer = setInterval(async () => {
      const next = await api.get<LoginState>(path)
      setS((cur) => (cur?.state === 'waiting' ? next : cur))
    }, 2000)
    return () => clearInterval(timer)
  }, [s?.state, path])

  useEffect(() => { if (s?.state === 'ok') onDone() }, [s?.state]) // eslint-disable-line react-hooks/exhaustive-deps

  const send = async () => {
    setSending(true)
    try { setS(await api.post<LoginState>(`${base}/code${q}`, { code })) } finally { setSending(false) }
  }
  const close = () => {
    if (s?.state === 'waiting') api.del(path)
    onClose()
  }
  const plan = provider.id === 'claude-cli' ? t('gói Claude Pro/Max') : t('gói ChatGPT')

  return (
    <Dialog open onClose={close} fullWidth maxWidth="sm">
      <DialogTitle>{t('Đăng nhập {name}', { name: t(provider.name) })}{account && account.id !== 'main' ? ` · ${account.name}` : ''}</DialogTitle>
      <DialogContent>
        {!s && <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center', py: 2 }}><CircularProgress size={20} /><Typography>{t('Đang mở trang đăng nhập…')}</Typography></Stack>}
        {s?.state === 'waiting' && (
          <Stack spacing={2} sx={{ mt: 0.5 }}>
            <Typography>{t('Trang đăng nhập chính chủ đã mở trong trình duyệt. Đăng nhập bằng tài khoản dùng {plan}, rồi quay lại đây.', { plan })}</Typography>
            {s.url && <Typography variant="body2">{t('Không thấy trang mở ra?')} <Link href={s.url} target="_blank" rel="noreferrer">{t('Bấm vào đây để mở')}</Link></Typography>}
            {s.accepts_code && (
              <Box>
                <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>{t('Nếu trang hiện một mã (Authentication Code), chép và dán vào đây:')}</Typography>
                <Stack direction="row" spacing={1}>
                  <TextField fullWidth size="small" value={code} onChange={(e) => setCode(e.target.value)} placeholder={t('Dán mã')}
                    onKeyDown={(e) => { if (e.key === 'Enter' && code.trim()) send() }} />
                  <Button variant="contained" disabled={!code.trim() || sending} onClick={send}>{t('Gửi')}</Button>
                </Stack>
              </Box>
            )}
            {s.error && <Alert severity="error">{s.error}</Alert>}
            <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}><CircularProgress size={14} /><Typography variant="caption">{t('Đang chờ bạn đăng nhập…')}</Typography></Stack>
          </Stack>
        )}
        {s?.state === 'ok' && <Alert severity="success">{t('Đã đăng nhập {name}. AgentX dùng được ngay.', { name: t(provider.name) })}</Alert>}
        {s?.state === 'error' && <Alert severity="error">{s.error}</Alert>}
      </DialogContent>
      <DialogActions sx={{ px: 3, pb: 2 }}>
        {s?.state === 'error' && <Button onClick={start}>{t('Thử lại')}</Button>}
        <Button variant={s?.state === 'ok' ? 'contained' : 'text'} color={s?.state === 'ok' ? 'primary' : 'secondary'} onClick={close}>{s?.state === 'ok' ? t('Xong') : t('Đóng')}</Button>
      </DialogActions>
    </Dialog>
  )
}
