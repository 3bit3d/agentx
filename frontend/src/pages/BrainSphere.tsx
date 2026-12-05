import { Autocomplete, Box, Button, Chip, Drawer, IconButton, Paper, Stack, Switch, TextField, Typography } from '@mui/material'
import { useQuery } from '@tanstack/react-query'
import { CloseCircle, Folder2, Refresh2 } from 'iconsax-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api/client'
import type { GraphData } from '../api/types'
import { NetworkSphere, SPHERE_COLORS } from '../components/NetworkSphere'
import { Markdown } from '../components/ui'
import { t } from '../i18n'
import { useColorMode } from '../theme/ColorMode'

// Panels and text over the sphere, one set per theme. Light mode sits on the page colour with a violet sphere.
const SKIN = {
  dark: {
    bg: 'radial-gradient(circle at 50% 48%, #1a1533 0%, #0b0a14 70%)', ink: '#fff', soft: '#d8ccff', hint: 'rgba(220,210,255,.55)', field: 'rgba(255,255,255,.06)', fieldBorder: 'rgba(200,180,255,.25)',
    glass: { bgcolor: 'rgba(14,10,30,.62)', backdropFilter: 'blur(10px)', border: '1px solid rgba(180,160,255,.18)', color: '#EDE6FF', borderRadius: 3 },
    dots: SPHERE_COLORS.dark,
  },
  light: {
    bg: 'radial-gradient(circle at 50% 48%, rgba(91,108,255,.08), #fff 62%)', ink: '#1D2630', soft: '#6d4dff', hint: 'rgba(29,38,48,.5)', field: '#fff', fieldBorder: 'rgba(109,77,255,.25)',
    glass: { bgcolor: 'rgba(255,255,255,.8)', backdropFilter: 'blur(10px)', border: '1px solid rgba(109,77,255,.16)', color: '#1D2630', borderRadius: 3, boxShadow: '0 4px 24px rgba(80,60,180,.08)' },
    dots: SPHERE_COLORS.light,
  },
}

export default function BrainSphere() {
  const host = useRef<HTMLDivElement>(null)
  const sphere = useRef<NetworkSphere | null>(null)
  const navigate = useNavigate()
  const { mode } = useColorMode()
  const skin = SKIN[mode]
  const GLASS = skin.glass
  const [hover, setHover] = useState<{ id: string; x: number; y: number } | null>(null)
  const [selected, setSelected] = useState<string | null>(null)
  const [spin, setSpin] = useState(true)
  const graph = useQuery({ queryKey: ['graph'], queryFn: () => api.get<GraphData>('/graph') })
  const note = useQuery({ queryKey: ['file', selected], queryFn: () => api.get<{ content: string }>('/files/read', { path: selected }), enabled: !!selected })
  const labels = useMemo(() => new Map((graph.data?.nodes ?? []).map((n) => [n.id, n])), [graph.data])
  const groups = useMemo(() => [...new Set((graph.data?.nodes ?? []).map((n) => n.group))], [graph.data])

  useEffect(() => {
    if (!host.current) return
    const s = new NetworkSphere(host.current, mode)
    s.onHover = (id, x, y) => setHover(id ? { id, x, y } : null)
    s.onSelect = (id) => setSelected(id)
    sphere.current = s
    return () => { s.dispose(); sphere.current = null }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => { sphere.current?.setMode(mode) }, [mode])

  useEffect(() => {
    if (graph.data && sphere.current) sphere.current.setData(graph.data.nodes, graph.data.links)
  }, [graph.data])

  useEffect(() => { if (sphere.current) sphere.current.autoRotate = spin }, [spin])
  useEffect(() => { sphere.current?.focus(selected) }, [selected])

  const stats = graph.data?.stats
  return (
    <Box sx={{ position: 'relative', height: 'calc(100vh - 98px)', borderRadius: 3, overflow: 'hidden', background: skin.bg, border: mode === 'light' ? 1 : 0, borderColor: 'divider' }}>
      <Box ref={host} sx={{ position: 'absolute', inset: 0 }} />

      <Paper elevation={0} sx={{ ...GLASS, position: 'absolute', top: 16, left: 16, p: 2, width: 290 }}>
        <Typography sx={{ fontSize: 11, letterSpacing: '.12em', opacity: 0.7, textTransform: 'uppercase' }}>{t('Bộ não')}</Typography>
        <Typography variant="h4" sx={{ color: skin.ink, mb: 1.5 }}>{graph.data?.brain ?? '…'}</Typography>
        <Stack direction="row" spacing={2} sx={{ mb: 1.5 }}>
          {[[t('Ghi chú'), graph.data?.nodes.length], [t('Liên kết'), graph.data?.links.length], [t('Ký ức'), stats?.memories]].map(([k, v]) => (
            <Box key={k as string}><Typography variant="h4" sx={{ color: skin.ink }}>{v ?? 0}</Typography><Typography sx={{ fontSize: 12, opacity: 0.7 }}>{k}</Typography></Box>
          ))}
        </Stack>
        <Autocomplete size="small" options={graph.data?.nodes ?? []} getOptionLabel={(o) => o.label} onChange={(_, v) => setSelected(v?.id ?? null)}
          noOptionsText={t('Không có kết quả')}
          renderInput={(p) => <TextField {...p} placeholder={t('Tìm ghi chú…')} sx={{ '& .MuiOutlinedInput-root': { bgcolor: skin.field, color: skin.ink }, '& fieldset': { borderColor: `${skin.fieldBorder} !important` } }} />} />
        <Stack direction="row" sx={{ alignItems: 'center', justifyContent: 'space-between', mt: 1.5 }}>
          <Stack direction="row" sx={{ alignItems: 'center' }}><Switch size="small" checked={spin} onChange={(e) => setSpin(e.target.checked)} /><Typography sx={{ fontSize: 13 }}>{t('Tự xoay')}</Typography></Stack>
          <IconButton size="small" aria-label={t('Tải lại')} sx={{ color: skin.soft }} onClick={() => graph.refetch()}><Refresh2 size={18} color="currentColor" /></IconButton>
        </Stack>
      </Paper>

      {groups.length > 0 && (
        <Stack direction="row" spacing={1} sx={{ position: 'absolute', bottom: 16, left: 16, flexWrap: 'wrap', gap: 1 }}>
          {groups.map((g, i) => (
            <Chip key={g} size="small" label={g} sx={{ ...GLASS, borderRadius: 2, '&::before': { content: '""', width: 8, height: 8, borderRadius: '50%', ml: 1, bgcolor: skin.dots[i % 7] } }} />
          ))}
        </Stack>
      )}
      <Typography sx={{ position: 'absolute', top: 18, right: 20, maxWidth: 'calc(100% - 340px)', textAlign: 'right', display: { xs: 'none', md: 'block' }, fontSize: 12, color: skin.hint }}>{t('Kéo để xoay · cuộn để phóng to · bấm vào chấm sáng để mở ghi chú')}</Typography>

      {hover && labels.get(hover.id) && (
        <Box sx={{ ...GLASS, position: 'absolute', left: hover.x + 14, top: hover.y + 10, px: 1.25, py: 0.5, pointerEvents: 'none', fontSize: 13 }}>
          {labels.get(hover.id)!.label} <span style={{ opacity: 0.6 }}>· {t('{n} liên kết', { n: labels.get(hover.id)!.degree })}</span>
        </Box>
      )}

      <Drawer anchor="right" open={!!selected} onClose={() => setSelected(null)} slotProps={{ paper: { sx: { width: { xs: '100%', sm: 480 }, p: 3 } } }}>
        <Stack direction="row" spacing={1} sx={{ alignItems: 'center', mb: 2 }}>
          <Typography variant="h4" sx={{ flex: 1 }} noWrap>{selected && labels.get(selected)?.label}</Typography>
          <IconButton aria-label={t('Đóng')} onClick={() => setSelected(null)}><CloseCircle size={20} color="currentColor" /></IconButton>
        </Stack>
        <Typography variant="caption" sx={{ display: 'block', mb: 2 }}>{selected}</Typography>
        <Button size="small" variant="outlined" startIcon={<Folder2 size={16} color="currentColor" />} sx={{ mb: 2, alignSelf: 'flex-start' }}
          onClick={() => navigate(`/files?open=${encodeURIComponent(selected ?? '')}`)}>{t('Mở trong Tệp tin')}</Button>
        <Box sx={{ overflow: 'auto' }}><Markdown>{note.data?.content ?? t('Đang tải…')}</Markdown></Box>
      </Drawer>
    </Box>
  )
}
