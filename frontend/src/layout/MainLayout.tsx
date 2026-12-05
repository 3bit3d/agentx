import {
  Avatar, Badge, Box, Button, Chip, Dialog, Divider, Drawer, IconButton, InputAdornment, List, ListItemButton,
  ListItemIcon, ListItemText, Menu, MenuItem, Popover, Stack, TextField, Tooltip, Typography, useMediaQuery,
} from '@mui/material'
import { alpha, useTheme } from '@mui/material/styles'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { CloseCircle, HambergerMenu, Logout, Moon, Notification, SearchNormal1, Sun1, Hierarchy, Setting2, User as UserIcon } from 'iconsax-react'
import { useEffect, useMemo, useState, type MouseEvent, type ReactNode } from 'react'
import { ErrorBoundary } from '../components/ErrorBoundary'
import { ApprovalDialog } from '../components/ApprovalDialog'
import { Outlet, useLocation, useNavigate } from 'react-router-dom'
import { api } from '../api/client'
import type { InboxItem } from '../api/types'
import Logo from '../components/Logo'
import { AppWindowButton } from '../components/AppWindowButton'
import { t, useLang, type Lang } from '../i18n'
import { timeAgo } from '../components/ui'
import { ALL_ITEMS, NAV } from '../config/nav'
import { useAuth } from '../hooks/auth'
import { useLiveEvents } from '../hooks/useLiveEvents'
import { useColorMode } from '../theme/ColorMode'

export const SIDEBAR_WIDTH = 280

function SidebarContent({ onNavigate }: { onNavigate?: () => void }) {
  const { pathname } = useLocation()
  const navigate = useNavigate()
  const isActive = (path: string) => (path === '/' ? pathname === '/' : pathname.startsWith(path))
  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', height: '100%' }}>
      <Box sx={{ height: 74, display: 'flex', alignItems: 'center', px: 3 }}>
        <Logo size={30} />
        <Chip label="v1.0" size="small" sx={{ ml: 1, height: 18, fontSize: 10, bgcolor: alpha('#2CA87F', 0.12), color: '#2CA87F' }} />
      </Box>
      <Box sx={{ flex: 1, overflowY: 'auto', px: 1.5, pb: 3 }}>
        {NAV.map((group) => (
          <Box key={group.label || 'top'}>
            {group.label && <Typography variant="overline" component="div" sx={{ px: 1.5, pt: 2.25, pb: 1, display: 'block' }}>{t(group.label)}</Typography>}
            <List disablePadding>
              {group.items.map((item) => {
                const active = isActive(item.path)
                const Icon = item.icon
                return (
                  <ListItemButton
                    key={item.id}
                    onClick={() => { navigate(item.path); onNavigate?.() }}
                    sx={{
                      mb: 0.25, py: 1.1, px: 1.5,
                      color: active ? 'primary.main' : 'text.primary',
                      bgcolor: active ? alpha('#4680FF', 0.1) : 'transparent',
                      '&:hover': { bgcolor: active ? alpha('#4680FF', 0.14) : 'action.hover' },
                    }}
                  >
                    <ListItemIcon sx={{ minWidth: 34, color: 'inherit' }}><Icon size={20} variant={active ? 'Bulk' : 'Linear'} color="currentColor" /></ListItemIcon>
                    <ListItemText primary={t(item.label)} slotProps={{ primary: { sx: { fontSize: 14, fontWeight: active ? 600 : 500 } } }} />
                  </ListItemButton>
                )
              })}
            </List>
          </Box>
        ))}
      </Box>
    </Box>
  )
}

function CommandPalette({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [q, setQ] = useState('')
  const navigate = useNavigate()
  const items = useMemo(() => ALL_ITEMS.filter((i) => `${t(i.label)} ${t(i.hint)} ${i.label} ${i.hint}`.toLowerCase().includes(q.toLowerCase())), [q])
  const go = (path: string) => { navigate(path); onClose(); setQ('') }
  return (
    <Dialog open={open} onClose={onClose} fullWidth maxWidth="sm" slotProps={{ paper: { sx: { position: 'fixed', top: 80, m: 0 } } }}>
      <TextField autoFocus fullWidth placeholder={t('Đi tới trang… (gõ để lọc)')} value={q} onChange={(e) => setQ(e.target.value)}
        onKeyDown={(e) => { if (e.key === 'Enter' && items[0]) go(items[0].path) }}
        slotProps={{ input: { startAdornment: <InputAdornment position="start"><SearchNormal1 size={18} color="currentColor" /></InputAdornment>, sx: { '& fieldset': { border: 'none' } } } }} />
      <Divider />
      <List sx={{ maxHeight: 360, overflow: 'auto', p: 1 }}>
        {items.map((i) => (
          <ListItemButton key={i.id} onClick={() => go(i.path)}>
            <ListItemIcon sx={{ minWidth: 36 }}><i.icon size={18} color="currentColor" /></ListItemIcon>
            <ListItemText primary={t(i.label)} secondary={t(i.hint)} />
          </ListItemButton>
        ))}
      </List>
    </Dialog>
  )
}

function InboxBell() {
  const [anchor, setAnchor] = useState<HTMLElement | null>(null)
  const navigate = useNavigate()
  const qc = useQueryClient()
  const { data } = useQuery({ queryKey: ['inbox'], queryFn: () => api.get<{ items: InboxItem[]; unread: number }>('/inbox') })
  const refresh = () => qc.invalidateQueries({ queryKey: ['inbox'] })
  const markAll = async () => { await api.post('/inbox/read'); refresh() }
  const clearRead = async () => { await api.del('/inbox'); refresh() }
  const remove = async (e: MouseEvent, id: number) => { e.stopPropagation(); await api.del(`/inbox/${id}`); refresh() }
  const items = data?.items ?? []
  const anyRead = items.some((n) => n.read)
  return (
    <>
      <Tooltip title={t('Thông báo')}><IconButton onClick={(e) => setAnchor(e.currentTarget)}>
        <Badge badgeContent={data?.unread ?? 0} color="success" max={99}><Notification size={22} color="currentColor" variant="Bulk" /></Badge>
      </IconButton></Tooltip>
      <Popover open={!!anchor} anchorEl={anchor} onClose={() => setAnchor(null)} anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }} transformOrigin={{ vertical: 'top', horizontal: 'right' }}
        slotProps={{ paper: { sx: { width: 380, mt: 1, borderRadius: 3, border: 1, borderColor: 'divider' } } }}>
        <Stack direction="row" sx={{ alignItems: 'center', justifyContent: 'space-between', px: 2, py: 1.5 }}>
          <Typography variant="h5">{t('Thông báo')}</Typography>
          <Stack direction="row" spacing={0.5}>
            <Button size="small" onClick={markAll} disabled={!data?.unread}>{t('Đánh dấu đã đọc')}</Button>
            <Button size="small" color="secondary" onClick={clearRead} disabled={!anyRead}>{t('Xoá đã đọc')}</Button>
          </Stack>
        </Stack>
        <Divider />
        <Box sx={{ maxHeight: 420, overflow: 'auto' }}>
          {items.length === 0 && <Typography color="text.secondary" sx={{ p: 3, textAlign: 'center' }}>{t('Chưa có thông báo')}</Typography>}
          {items.map((n) => (
            <Box key={n.id} onClick={() => { if (n.link) navigate(n.link); setAnchor(null); api.post('/inbox/read', undefined, { item_id: n.id }).then(() => qc.invalidateQueries({ queryKey: ['inbox'] })) }}
              sx={{ px: 2, py: 1.5, cursor: 'pointer', borderBottom: 1, borderColor: 'divider', bgcolor: n.read ? 'transparent' : alpha('#4680FF', 0.05), '&:hover': { bgcolor: 'action.hover' }, '&:hover .inbox-del, & .inbox-del:focus-visible': { opacity: 1 } }}>
              <Stack direction="row" spacing={1} sx={{ justifyContent: 'space-between', alignItems: 'flex-start' }}>
                <Typography variant="h6" sx={{ fontWeight: n.read ? 500 : 600, flex: 1 }}>{n.title}</Typography>
                <Typography variant="caption" sx={{ whiteSpace: 'nowrap', pt: 0.25 }}>{timeAgo(n.created_at)}</Typography>
                <Tooltip title={t('Xoá')}>
                  <IconButton className="inbox-del" size="small" aria-label={t('Xoá')} onClick={(e) => remove(e, n.id)} sx={{ p: 0.25, mt: -0.25, opacity: { xs: 1, md: 0 }, transition: 'opacity .15s' }}>
                    <CloseCircle size={16} color="currentColor" />
                  </IconButton>
                </Tooltip>
              </Stack>
              {n.body && <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5, display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical', overflow: 'hidden' }}>{n.body}</Typography>}
            </Box>
          ))}
        </Box>
      </Popover>
    </>
  )
}

/** UI language: an icon with the current code, and a menu of the two languages. */
function LangSwitcher() {
  const { lang, setLang } = useLang()
  const [anchor, setAnchor] = useState<HTMLElement | null>(null)
  const choose = (l: Lang) => { setAnchor(null); if (l !== lang) setLang(l) }
  return (
    <>
      <Tooltip title={t('Ngôn ngữ')}>
        <IconButton onClick={(e) => setAnchor(e.currentTarget)} aria-label={t('Ngôn ngữ')}>
          <Box component="span" sx={{ minWidth: 30, height: 24, px: 0.75, display: 'grid', placeItems: 'center', border: 1.5, borderColor: 'currentColor', borderRadius: 1.25, fontSize: 12, fontWeight: 700, letterSpacing: 0.3, lineHeight: 1 }}>
            {lang.toUpperCase()}
          </Box>
        </IconButton>
      </Tooltip>
      <Menu anchorEl={anchor} open={!!anchor} onClose={() => setAnchor(null)} anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }} transformOrigin={{ vertical: 'top', horizontal: 'right' }}>
        {([['vi', 'Tiếng Việt'], ['en', 'English']] as [Lang, string][]).map(([code, name]) => (
          <MenuItem key={code} selected={lang === code} onClick={() => choose(code)} sx={{ minWidth: 170 }}>
            <Box component="span" sx={{ mr: 1.5, width: 28, textAlign: 'center', fontSize: 12, fontWeight: 700, color: 'primary.main' }}>{code.toUpperCase()}</Box>{name}
          </MenuItem>
        ))}
      </Menu>
    </>
  )
}

function BrainSwitcher() {
  const qc = useQueryClient()
  const [anchor, setAnchor] = useState<HTMLElement | null>(null)
  const { data } = useQuery({ queryKey: ['brains'], queryFn: () => api.get<{ name: string; active: boolean; notes: number }[]>('/brains') })
  const active = data?.find((b) => b.active)
  const choose = async (name: string) => {
    await api.post('/brains/active', { name })
    setAnchor(null)
    qc.invalidateQueries()
  }
  return (
    <>
      <Button color="secondary" variant="outlined" size="small" startIcon={<Hierarchy size={16} color="currentColor" />} onClick={(e) => setAnchor(e.currentTarget)}
        sx={{ borderColor: 'divider', color: 'text.primary', display: { xs: 'none', sm: 'inline-flex' }, maxWidth: 200, whiteSpace: 'nowrap', overflow: 'hidden' }}>
        {active?.name ?? '…'}
      </Button>
      <Tooltip title={t('Bộ não: {name}', { name: active?.name ?? '' })}>
        <IconButton onClick={(e) => setAnchor(e.currentTarget)} sx={{ display: { xs: 'inline-flex', sm: 'none' } }}><Hierarchy size={20} color="currentColor" /></IconButton>
      </Tooltip>
      <Menu anchorEl={anchor} open={!!anchor} onClose={() => setAnchor(null)}>
        {(data ?? []).map((b) => (
          <MenuItem key={b.name} selected={b.active} onClick={() => choose(b.name)}>
            <ListItemText primary={b.name} secondary={t('{n} ghi chú', { n: b.notes })} />
          </MenuItem>
        ))}
      </Menu>
    </>
  )
}

export default function MainLayout({ children }: { children?: ReactNode }) {
  const theme = useTheme()
  const desktop = useMediaQuery(theme.breakpoints.up('lg'))
  const [open, setOpen] = useState(() => window.matchMedia(theme.breakpoints.up('lg').replace('@media ', '')).matches)
  const [palette, setPalette] = useState(false)
  const [userMenu, setUserMenu] = useState<HTMLElement | null>(null)
  const { mode, toggle } = useColorMode()
  const { status, logout } = useAuth()
  const navigate = useNavigate()
  const { pathname } = useLocation()
  useLiveEvents(!!status?.user)
  const fullBleed = pathname.startsWith('/brain') || pathname.startsWith('/chat') || /^\/code\/./.test(pathname)

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); setPalette(true) }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  const sidebarOpen = desktop ? open : false
  return (
    <Box sx={{ display: 'flex', minHeight: '100vh' }}>
      {desktop ? (
        <Box component="nav" sx={{ width: sidebarOpen ? SIDEBAR_WIDTH : 0, flexShrink: 0, transition: 'width .2s', overflow: 'hidden' }}>
          <Box sx={{ position: 'fixed', width: SIDEBAR_WIDTH, height: '100vh', borderRight: '1px dashed', borderColor: (t) => (t.palette.mode === 'dark' ? '#3A404A' : '#BEC8D0'), bgcolor: 'background.default', transform: sidebarOpen ? 'none' : `translateX(-${SIDEBAR_WIDTH}px)`, transition: 'transform .2s', zIndex: 1200 }}>
            <SidebarContent />
          </Box>
        </Box>
      ) : (
        <Drawer open={open && !desktop} onClose={() => setOpen(false)} slotProps={{ paper: { sx: { width: SIDEBAR_WIDTH, bgcolor: 'background.default' } } }}>
          <SidebarContent onNavigate={() => setOpen(false)} />
        </Drawer>
      )}
      <Box sx={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column' }}>
        <Box component="header" sx={{ position: 'sticky', top: 0, zIndex: 1100, height: 74, px: { xs: 1, sm: 2, md: 3.75 }, display: 'flex', alignItems: 'center', gap: { xs: 0.25, sm: 1.5 }, bgcolor: (t) => alpha(t.palette.background.default, 0.7), backdropFilter: 'blur(7px)' }}>
          <IconButton onClick={() => setOpen((v) => !v)}><HambergerMenu size={22} color="currentColor" /></IconButton>
          <Box sx={{ display: { xs: 'flex', sm: 'none' }, alignItems: 'center', px: 0.5 }}><Logo size={24} showText={false} /></Box>
          <IconButton onClick={() => setPalette(true)} sx={{ display: { xs: 'inline-flex', sm: 'none' } }}><SearchNormal1 size={20} color="currentColor" /></IconButton>
          <Box onClick={() => setPalette(true)} sx={{ display: { xs: 'none', sm: 'flex' }, alignItems: 'center', gap: 1, width: 200, px: 1.5, py: 0.9, border: 1, borderColor: (t) => (t.palette.mode === 'dark' ? '#3A404A' : '#BEC8D0'), borderRadius: 2, bgcolor: 'background.paper', cursor: 'text', color: 'text.secondary' }}>
            <SearchNormal1 size={16} color="currentColor" /><Typography variant="body2" sx={{ flex: 1 }}>Ctrl + K</Typography>
          </Box>
          <Box sx={{ flex: 1 }} />
          <BrainSwitcher />
          <AppWindowButton />
          <LangSwitcher />
          <Tooltip title={mode === 'light' ? t('Giao diện tối') : t('Giao diện sáng')}>
            <IconButton onClick={toggle}>{mode === 'light' ? <Sun1 size={22} color="currentColor" variant="Bulk" /> : <Moon size={22} color="currentColor" variant="Bulk" />}</IconButton>
          </Tooltip>
          <InboxBell />
          <IconButton onClick={(e) => setUserMenu(e.currentTarget)} sx={{ p: 0.5 }}>
            <Avatar sx={{ width: 36, height: 36, background: 'linear-gradient(135deg,#B36AF7,#5B6CFF)', fontSize: 15 }}>{(status?.user?.guest ? t(status.user.display_name) : status?.user?.display_name || 'A').slice(0, 1).toUpperCase()}</Avatar>
          </IconButton>
          <Menu anchorEl={userMenu} open={!!userMenu} onClose={() => setUserMenu(null)} anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }} transformOrigin={{ vertical: 'top', horizontal: 'right' }}>
            <MenuItem onClick={() => { navigate('/account'); setUserMenu(null) }}><ListItemIcon><UserIcon size={18} color="currentColor" /></ListItemIcon>{status?.user?.guest ? t('Tạo tài khoản') : t('Tài khoản')}</MenuItem>
            <MenuItem onClick={() => { navigate('/settings'); setUserMenu(null) }}><ListItemIcon><Setting2 size={18} color="currentColor" /></ListItemIcon>{t('Cài đặt')}</MenuItem>
            {!status?.user?.guest && <Divider />}
            {!status?.user?.guest && <MenuItem onClick={() => { setUserMenu(null); logout() }}><ListItemIcon><Logout size={18} color="currentColor" /></ListItemIcon>{t('Đăng xuất')}</MenuItem>}
          </Menu>
        </Box>
        <Box component="main" sx={{ flex: 1, px: fullBleed ? { xs: 1.5, md: 3 } : { xs: 2, md: 3.75 }, pb: 3, pt: fullBleed ? 0.5 : 1 }}>
          <ErrorBoundary key={pathname.split("/")[1]}>{children ?? <Outlet />}</ErrorBoundary>
        </Box>
      </Box>
      <CommandPalette open={palette} onClose={() => setPalette(false)} />
      <ApprovalDialog enabled={!!status?.user} />
    </Box>
  )
}
