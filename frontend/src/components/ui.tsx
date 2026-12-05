// Shared building blocks in the Able Pro style.
import {
  Avatar, Box, Breadcrumbs, Button, Card, CardContent, CardHeader, Chip, Dialog, DialogActions, DialogContent,
  DialogTitle, Stack, Typography, type CardProps, type SxProps,
} from '@mui/material'
import { alpha } from '@mui/material/styles'
import { useState, type ReactNode } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { Link as RouterLink } from 'react-router-dom'
import { locale, t } from '../i18n'

export function MainCard({ title, action, children, content = true, sx, ...rest }: {
  title?: ReactNode; action?: ReactNode; children?: ReactNode; content?: boolean; sx?: SxProps
} & Omit<CardProps, 'title' | 'content'>) {
  return (
    <Card sx={sx} {...rest}>
      {title && <CardHeader title={title} action={action} sx={{ '& .MuiCardHeader-action': { alignSelf: 'center', m: 0 } }} />}
      {content ? <CardContent>{children}</CardContent> : <Box sx={{ overflowX: 'auto' }}>{children}</Box>}
    </Card>
  )
}

export function PageHeader({ title, subtitle, crumbs = [], actions }: {
  title: string; subtitle?: string; crumbs?: string[]; actions?: ReactNode
}) {
  return (
    // the buttons drop below the title when both do not fit, instead of squeezing the title into a narrow column
    <Stack direction="row" spacing={2} useFlexGap sx={{ flexWrap: 'wrap', alignItems: 'flex-end', justifyContent: 'space-between', mb: 3 }}>
      <Box sx={{ minWidth: 0, flex: '1 1 320px' }}>
        <Breadcrumbs sx={{ mb: 0.5, fontSize: 13 }}>
          <Typography component={RouterLink} to="/" sx={{ color: 'text.secondary', textDecoration: 'none', fontSize: 13 }}>{t('Trang chủ')}</Typography>
          {crumbs.map((c) => <Typography key={c} sx={{ color: 'text.secondary', fontSize: 13 }}>{c}</Typography>)}
          <Typography sx={{ fontSize: 13 }}>{title}</Typography>
        </Breadcrumbs>
        <Typography variant="h3" sx={{ fontSize: { xs: '1.25rem', sm: '1.5rem' } }}>{title}</Typography>
        {subtitle && <Typography color="text.secondary" sx={{ mt: 0.5 }}>{subtitle}</Typography>}
      </Box>
      {/* buttons keep their one-line labels; a long subtitle wraps instead */}
      {actions && <Stack direction="row" spacing={1} useFlexGap sx={{ flexWrap: 'wrap', flexShrink: 0, '& .MuiButton-root': { whiteSpace: 'nowrap' } }}>{actions}</Stack>}
    </Stack>
  )
}

export function IconBox({ color = '#4680FF', children, size = 40 }: { color?: string; children: ReactNode; size?: number }) {
  return (
    <Avatar variant="rounded" sx={{ width: size, height: size, bgcolor: alpha(color, 0.12), color, borderRadius: 2 }}>
      {children}
    </Avatar>
  )
}

/** Stat card with a soft icon square and a tiny bar chart, like the Able Pro dashboard tiles. */
export function StatCard({ title, value, icon, color, bars = [], foot }: {
  title: string; value: ReactNode; icon: ReactNode; color: string; bars?: number[]; foot?: ReactNode
}) {
  const real = bars.some((b) => b > 0)
  const shown = real ? bars.slice(-14) : [2, 4, 3, 5, 4, 6, 5]
  const max = Math.max(...shown)
  return (
    <Card>
      <CardContent>
        <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center', mb: 2 }}>
          <IconBox color={color}>{icon}</IconBox>
          <Typography variant="h6" sx={{ fontWeight: 600 }}>{title}</Typography>
        </Stack>
        <Box sx={{ bgcolor: 'background.default', borderRadius: 2, p: 2, display: 'flex', alignItems: 'flex-end', justifyContent: 'space-between', gap: 1 }}>
          <Stack direction="row" spacing={0.5} sx={{ alignItems: 'flex-end', height: 44, flex: 1, minWidth: 0, overflow: 'hidden' }}>
            {shown.map((b, i) => (
              <Box key={i} sx={{ width: 7, flexShrink: 0, borderRadius: 0.5, height: `${Math.max(10, (b / max) * 100)}%`, bgcolor: color, opacity: real ? 1 : 0.25 }} />
            ))}
          </Stack>
          <Box sx={{ textAlign: 'right', flexShrink: 0, maxWidth: '75%' }}>
            <Typography variant="h4">{value}</Typography>
            {foot && <Typography variant="caption" component="div" noWrap>{foot}</Typography>}
          </Box>
        </Box>
      </CardContent>
    </Card>
  )
}

export function EmptyState({ icon, title, text, action }: { icon?: ReactNode; title: string; text?: string; action?: ReactNode }) {
  return (
    <Stack spacing={1.5} sx={{ alignItems: 'center', py: 6, px: 2, textAlign: 'center' }}>
      {icon && <IconBox size={56}>{icon}</IconBox>}
      <Typography variant="h5">{title}</Typography>
      {text && <Typography color="text.secondary" sx={{ maxWidth: 420 }}>{text}</Typography>}
      {action}
    </Stack>
  )
}

const LEVEL = { read: ['Đọc', '#2CA87F'], write: ['Ghi', '#E58A00'], danger: ['Nguy hiểm', '#DC2626'] } as const
export function LevelChip({ level }: { level: keyof typeof LEVEL }) {
  const [label, color] = LEVEL[level]
  return <Chip size="small" label={t(label)} sx={{ bgcolor: alpha(color, 0.12), color }} />
}

export function SoftChip({ label, color = '#4680FF' }: { label: ReactNode; color?: string }) {
  return <Chip size="small" label={label} sx={{ bgcolor: alpha(color, 0.12), color }} />
}

/** A path inside the brain (``attachments/x.png``) is served by the files API; web URLs pass through. */
export function brainUrl(src = ''): string {
  return /^(https?:|data:|blob:|\/)/i.test(src) ? src : `/api/files/raw?path=${encodeURIComponent(src)}`
}

const MD_COMPONENTS = {
  img: ({ src, alt }: { src?: string | Blob; alt?: string }) => (
    <a href={brainUrl(String(src ?? ''))} target="_blank" rel="noreferrer">
      <img src={brainUrl(String(src ?? ''))} alt={alt ?? ''} style={{ maxWidth: '100%', maxHeight: 420, borderRadius: 10, display: 'block', margin: '6px 0' }} />
    </a>
  ),
  a: ({ href, children }: { href?: string; children?: ReactNode }) => <a href={href} target="_blank" rel="noreferrer">{children}</a>,
}

export function Markdown({ children }: { children: string }) {
  return (
    <Box sx={{
      '& p': { my: 0.75, lineHeight: 1.65 }, '& p:first-of-type': { mt: 0 }, '& p:last-of-type': { mb: 0 },
      '& pre': { bgcolor: '#131920', color: '#E7EAEE', p: 1.5, borderRadius: 2, overflow: 'auto', fontSize: 12.5 },
      '& code': { fontFamily: 'ui-monospace, Consolas, monospace', fontSize: 12.5 },
      '& :not(pre) > code': { bgcolor: 'action.hover', px: 0.6, py: 0.1, borderRadius: 1 },
      '& table': { borderCollapse: 'collapse', my: 1 }, '& th, & td': { border: 1, borderColor: 'divider', px: 1, py: 0.5 },
      '& a': { color: 'primary.main' }, '& ul, & ol': { pl: 3, my: 0.75 }, '& blockquote': { borderLeft: 3, borderColor: 'primary.main', m: 0, pl: 1.5, color: 'text.secondary' },
      '& h1, & h2, & h3': { fontSize: '1.05rem', mt: 1.5, mb: 0.5 },
    }}>
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={MD_COMPONENTS}>{children}</ReactMarkdown>
    </Box>
  )
}

export function useConfirm() {
  const [state, setState] = useState<{ title: string; text: string; resolve: (ok: boolean) => void } | null>(null)
  const confirm = (title: string, text = '') => new Promise<boolean>((resolve) => setState({ title, text, resolve }))
  const close = (ok: boolean) => { state?.resolve(ok); setState(null) }
  const dialog = (
    <Dialog open={!!state} onClose={() => close(false)} maxWidth="xs" fullWidth>
      <DialogTitle>{state?.title}</DialogTitle>
      {state?.text && <DialogContent><Typography color="text.secondary">{state.text}</Typography></DialogContent>}
      <DialogActions sx={{ px: 3, pb: 2 }}>
        <Button onClick={() => close(false)} color="secondary">{t('Huỷ')}</Button>
        <Button onClick={() => close(true)} variant="contained" color="error">{t('Đồng ý')}</Button>
      </DialogActions>
    </Dialog>
  )
  return { confirm, dialog }
}

export function timeAgo(ts?: number | null): string {
  if (!ts) return '—'
  const s = Math.round(Date.now() / 1000 - ts)
  if (s < 60) return t('vừa xong')
  if (s < 3600) return t('{n} phút trước', { n: Math.floor(s / 60) })
  if (s < 86400) return t('{n} giờ trước', { n: Math.floor(s / 3600) })
  if (s < 86400 * 7) return t('{n} ngày trước', { n: Math.floor(s / 86400) })
  return new Date(ts * 1000).toLocaleDateString(locale())
}

export function fmtNumber(n: number): string {
  if (n >= 1e6) return `${(n / 1e6).toFixed(1)}M`
  if (n >= 1e3) return `${(n / 1e3).toFixed(1)}K`
  return String(n)
}
