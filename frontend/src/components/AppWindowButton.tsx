// Header button: open AgentX as a Windows app (its own window, no tabs or address bar),
// or install it so it gets a Start menu and desktop shortcut.
import { IconButton, ListItemIcon, ListItemText, Menu, MenuItem, Tooltip } from '@mui/material'
import { useSnackbar } from 'notistack'
import { DocumentDownload, Monitor } from 'iconsax-react'
import { useEffect, useState } from 'react'
import { api } from '../api/client'
import { t } from '../i18n'

interface InstallPrompt extends Event { prompt: () => Promise<void>; userChoice: Promise<{ outcome: 'accepted' | 'dismissed' }> }

// The browser offers installing only once, early, often before this button mounts: keep the offer.
let deferred: InstallPrompt | null = null
const listeners = new Set<() => void>()
if (typeof window !== 'undefined') {
  window.addEventListener('beforeinstallprompt', (e) => { e.preventDefault(); deferred = e as InstallPrompt; listeners.forEach((f) => f()) })
  window.addEventListener('appinstalled', () => { deferred = null; listeners.forEach((f) => f()) })
}

const inAppWindow = () => typeof window !== 'undefined'
  && ['standalone', 'minimal-ui', 'window-controls-overlay'].some((m) => window.matchMedia(`(display-mode: ${m})`).matches)

export function AppWindowButton() {
  const { enqueueSnackbar } = useSnackbar()
  const [anchor, setAnchor] = useState<HTMLElement | null>(null)
  const [canInstall, setCanInstall] = useState(!!deferred)
  useEffect(() => {
    const f = () => setCanInstall(!!deferred)
    listeners.add(f)
    return () => { listeners.delete(f) }
  }, [])
  if (inAppWindow()) return null

  const openWindow = async () => {
    setAnchor(null)
    try {
      await api.post('/app/open')
      enqueueSnackbar(t('Đã mở AgentX trong cửa sổ riêng'), { variant: 'success' })
    } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) }
  }
  const install = async () => {
    setAnchor(null)
    if (!deferred) {
      enqueueSnackbar(t('Trình duyệt chưa cho cài từ nút này (có thể đã cài rồi). Trong Chrome: menu ⋮ › Truyền, lưu và chia sẻ › Cài đặt trang dưới dạng ứng dụng.'), { variant: 'info', autoHideDuration: 9000 })
      return
    }
    await deferred.prompt()
    const { outcome } = await deferred.userChoice
    deferred = null
    setCanInstall(false)
    if (outcome === 'accepted') enqueueSnackbar(t('Đã cài AgentX: mở từ Start menu hoặc màn hình nền'), { variant: 'success' })
  }

  return (
    <>
      <Tooltip title={t('Mở như ứng dụng')}>
        <IconButton onClick={(e) => setAnchor(e.currentTarget)} aria-label={t('Mở như ứng dụng')}><Monitor size={22} color="currentColor" variant="Bulk" /></IconButton>
      </Tooltip>
      <Menu anchorEl={anchor} open={!!anchor} onClose={() => setAnchor(null)} anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }} transformOrigin={{ vertical: 'top', horizontal: 'right' }}>
        <MenuItem onClick={openWindow}>
          <ListItemIcon><Monitor size={18} color="currentColor" /></ListItemIcon>
          <ListItemText primary={t('Mở trong cửa sổ riêng')} secondary={t('Như một ứng dụng, không có tab và thanh địa chỉ')} />
        </MenuItem>
        <MenuItem onClick={install}>
          <ListItemIcon><DocumentDownload size={18} color="currentColor" /></ListItemIcon>
          <ListItemText primary={t('Cài vào Windows')} secondary={canInstall ? t('Thêm vào Start menu và màn hình nền') : t('Dùng menu của trình duyệt nếu nút này không hiện hộp cài')} />
        </MenuItem>
      </Menu>
    </>
  )
}
