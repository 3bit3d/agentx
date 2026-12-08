// Push notifications on this browser or phone (Web Push): AgentX notifications arrive even with no AgentX tab open.
import { Alert, Box, Button, Card, CardContent, IconButton, Stack, Tooltip, Typography } from '@mui/material'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useSnackbar } from 'notistack'
import { Notification as BellIcon, Trash } from 'iconsax-react'
import { useState } from 'react'
import { api } from '../api/client'
import { t } from '../i18n'
import { IconBox, SoftChip } from './ui'

type Device = { id: string; name: string; created: number; service: string }
type PushInfo = { public_key: string; devices: Device[] }

function keyBytes(b64: string): Uint8Array {
  const s = atob(b64.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat((4 - (b64.length % 4)) % 4))
  return Uint8Array.from(s, (ch) => ch.charCodeAt(0))
}

function deviceName(): string {
  const ua = navigator.userAgent
  const os = /Android/.test(ua) ? 'Android' : /iPhone|iPad/.test(ua) ? 'iPhone' : /Mac/.test(ua) ? 'Mac' : /Windows/.test(ua) ? 'Windows' : /Linux/.test(ua) ? 'Linux' : ''
  const br = /Edg\//.test(ua) ? 'Edge' : /Firefox\//.test(ua) ? 'Firefox' : /Chrome\//.test(ua) ? 'Chrome' : /Safari\//.test(ua) ? 'Safari' : t('Trình duyệt')
  return os ? `${br} · ${os}` : br
}

const supported = () => 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window

export default function PushCard() {
  const qc = useQueryClient()
  const { enqueueSnackbar } = useSnackbar()
  const [busy, setBusy] = useState(false)
  const q = useQuery({ queryKey: ['push'], queryFn: () => api.get<PushInfo>('/push') })
  const mine = useQuery({
    queryKey: ['push-mine'],
    queryFn: async () => {
      if (!supported()) return ''
      const reg = await navigator.serviceWorker.getRegistration()
      return (await reg?.pushManager.getSubscription())?.endpoint ?? ''
    },
  })
  const fail = (e: unknown) => enqueueSnackbar((e as Error).message, { variant: 'error' })
  const refresh = () => { qc.invalidateQueries({ queryKey: ['push'] }); qc.invalidateQueries({ queryKey: ['push-mine'] }) }

  const enable = async () => {
    setBusy(true)
    try {
      if (await Notification.requestPermission() !== 'granted') throw new Error(t('Trình duyệt chưa cho phép thông báo. Mở cài đặt trang web để cho phép.'))
      const reg = await navigator.serviceWorker.register('/sw.js')
      await navigator.serviceWorker.ready
      const info = q.data ?? await api.get<PushInfo>('/push')
      let sub = await reg.pushManager.getSubscription()
      if (sub) await sub.unsubscribe()  // the server key may have changed
      sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(info.public_key) as BufferSource })
      const json = sub.toJSON()
      await api.post('/push/subscribe', { endpoint: json.endpoint, p256dh: json.keys?.p256dh, auth: json.keys?.auth, name: deviceName() })
      enqueueSnackbar(t('Đã bật thông báo trên thiết bị này'), { variant: 'success' })
      refresh()
    } catch (e) { fail(e) } finally { setBusy(false) }
  }
  const remove = async (d: Device) => {
    try { await api.del(`/push/${encodeURIComponent(d.id)}`); refresh() } catch (e) { fail(e) }
  }
  const test = async () => {
    try { await api.post('/push/test'); enqueueSnackbar(t('Đã gửi thông báo thử'), { variant: 'success' }) } catch (e) { fail(e) }
  }

  const devices = q.data?.devices ?? []
  const here = devices.length > 0 && !!mine.data
  const blocked = !window.isSecureContext ? t('Thông báo đẩy chỉ chạy khi mở AgentX qua https hoặc localhost.')
    : !supported() ? t('Trình duyệt này không hỗ trợ thông báo đẩy. Trên iPhone, hãy thêm AgentX vào Màn hình chính rồi mở từ đó.')
      : ''

  return (
    <Card sx={{ mb: 3 }}>
      <CardContent>
        <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center', mb: 2 }}>
          <IconBox color="#E58A00"><BellIcon size={20} color="currentColor" variant="Bulk" /></IconBox>
          <Box sx={{ flex: 1 }}>
            <Typography variant="h5">{t('Thông báo đẩy')}</Typography>
            <Typography variant="caption">{t('Nhận thông báo trên máy tính, điện thoại kể cả khi không mở AgentX')}</Typography>
          </Box>
          {here && <SoftChip label={t('Đã bật ở đây')} color="#2CA87F" />}
        </Stack>
        {blocked ? <Alert severity="warning">{blocked}</Alert> : (
          <Stack spacing={1.5}>
            {devices.map((d) => (
              <Stack key={d.id} direction="row" spacing={1} sx={{ alignItems: 'center', p: 1, border: 1, borderColor: 'divider', borderRadius: 2 }}>
                <Box sx={{ flex: 1, minWidth: 0 }}>
                  <Typography noWrap sx={{ fontWeight: 600 }}>{d.name}</Typography>
                  <Typography variant="caption" color="text.secondary">{new Date(d.created * 1000).toLocaleDateString()}</Typography>
                </Box>
                <Tooltip title={t('Gỡ')}><IconButton size="small" aria-label={t('Gỡ')} onClick={() => remove(d)}><Trash size={16} color="currentColor" /></IconButton></Tooltip>
              </Stack>
            ))}
            <Stack direction="row" spacing={1}>
              <Button variant="contained" disabled={busy} onClick={enable}>{here ? t('Bật lại trên thiết bị này') : t('Bật trên thiết bị này')}</Button>
              {devices.length > 0 && <Button variant="outlined" onClick={test}>{t('Gửi thử')}</Button>}
            </Stack>
          </Stack>
        )}
      </CardContent>
    </Card>
  )
}
