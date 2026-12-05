// Chat bits for coding projects: the "files changed by this turn" card under an answer, and the project
// picker in the chat header.
import { Box, Button, Chip, IconButton, ListItemIcon, ListItemText, Menu, MenuItem, Paper, Stack, Tooltip, Typography } from '@mui/material'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowRotateLeft, ArrowRotateRight, DocumentCode, TickCircle } from 'iconsax-react'
import { useSnackbar } from 'notistack'
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../../api/client'
import { DiffDialog } from '../../code/Panels'
import { KIND_COLOR, codeApi, type CodeTurn as Turn, type Project } from '../../code/api'
import { t } from '../../i18n'

export function CodeTurnCard({ turn }: { turn: Turn }) {
  const { enqueueSnackbar } = useSnackbar()
  const navigate = useNavigate()
  const qc = useQueryClient()
  const [diff, setDiff] = useState<string | null>(null)
  const [redo, setRedo] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [more, setMore] = useState(false)
  const paths = turn.files.map((f) => f.path)
  const shown = more ? turn.files : turn.files.slice(0, 6)

  const run = async (sha: string, after: (undo: string | null) => void, done: string) => {
    setBusy(true)
    try {
      const r = await codeApi.restore(turn.project, sha, paths)
      after(r.undo)
      enqueueSnackbar(done, { variant: 'success' })
      qc.invalidateQueries({ queryKey: ['code-stamp'] })
    } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) } finally { setBusy(false) }
  }

  return (
    <Paper variant="outlined" sx={{ mt: 1, ml: { xs: 0, sm: 6 }, mb: 2, p: 1.5, borderRadius: 2.5, maxWidth: 640 }}>
      <Stack direction="row" spacing={1} sx={{ alignItems: 'center', mb: 0.75 }}>
        <DocumentCode size={16} color="currentColor" />
        <Typography sx={{ fontSize: 13, fontWeight: 600, flex: 1 }}>{t('Lượt này đã đổi {n} tệp', { n: turn.count })}</Typography>
        {redo
          ? <Button size="small" disabled={busy} startIcon={<ArrowRotateRight size={14} color="currentColor" />} onClick={() => run(redo, () => setRedo(null), t('Đã làm lại thay đổi'))}>{t('Làm lại')}</Button>
          : <Tooltip title={t('Đưa đúng những tệp này về như trước lượt AI. Có thể làm lại.')}><Button size="small" color="warning" disabled={busy} startIcon={<ArrowRotateLeft size={14} color="currentColor" />} onClick={() => run(turn.checkpoint, (u) => setRedo(u), t('Đã hoàn tác lượt này'))}>{t('Hoàn tác')}</Button></Tooltip>}
        <Button size="small" onClick={() => navigate(`/code/${turn.project}`)}>{t('Mở dự án')}</Button>
      </Stack>
      {shown.map((f) => (
        <Stack key={f.path} direction="row" spacing={1} onClick={() => setDiff(f.path)} sx={{ alignItems: 'center', px: 0.75, py: 0.3, borderRadius: 1, cursor: 'pointer', '&:hover': { bgcolor: 'action.hover' } }}>
          <Box sx={{ width: 7, height: 7, borderRadius: '50%', bgcolor: KIND_COLOR[f.status] }} />
          <Typography noWrap sx={{ fontSize: 12.5, fontFamily: 'ui-monospace, Consolas, monospace', flex: 1 }}>{f.path}</Typography>
          {!f.binary && <Typography sx={{ fontSize: 11.5, color: '#2CA87F' }}>+{f.added}</Typography>}
          {!f.binary && <Typography sx={{ fontSize: 11.5, color: '#DC2626' }}>−{f.removed}</Typography>}
        </Stack>
      ))}
      {turn.files.length > 6 && !more && <Button size="small" onClick={() => setMore(true)}>{t('Xem thêm {n} tệp', { n: turn.files.length - 6 })}</Button>}
      {redo && <Typography sx={{ fontSize: 12, color: 'text.secondary', mt: 0.5 }}>{t('Đã hoàn tác. Các tệp đang như trước lượt này.')}</Typography>}
      <DiffDialog title={diff ? `${diff} · ${t('trước lượt → hiện tại')}` : ''} load={diff ? () => codeApi.checkpointDiff(turn.project, turn.checkpoint, diff) : null} onClose={() => setDiff(null)} />
    </Paper>
  )
}

export function ProjectPicker({ sessionId, projectId, onCreate }: { sessionId?: string; projectId?: string | null; onCreate: (pid: string) => void }) {
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [el, setEl] = useState<HTMLElement | null>(null)
  const projects = useQuery({ queryKey: ['code-projects'], queryFn: () => api.get<Project[]>('/code/projects') })
  const current = projects.data?.find((p) => p.id === projectId)
  const pick = async (pid: string | null) => {
    setEl(null)
    if (!sessionId) { if (pid) onCreate(pid); return }
    await api.patch(`/chat/sessions/${sessionId}`, { project_id: pid })
    qc.invalidateQueries({ queryKey: ['session', sessionId] })
  }
  if (!projects.data?.length && !projectId) return null
  return (
    <>
      {current
        ? <Chip size="small" icon={<DocumentCode size={14} color="currentColor" />} label={current.name} onClick={(e) => setEl(e.currentTarget)} color="primary" variant="outlined" sx={{ maxWidth: 200 }} />
        : <Tooltip title={t('Làm việc trong một dự án code')}><IconButton onClick={(e) => setEl(e.currentTarget)} aria-label={t('Làm việc trong một dự án code')}><DocumentCode size={18} color="currentColor" /></IconButton></Tooltip>}
      <Menu anchorEl={el} open={!!el} onClose={() => setEl(null)}>
        <Typography sx={{ px: 2, py: 0.5, fontSize: 12, color: 'text.secondary', maxWidth: 300 }}>{t('AI sẽ làm việc trong thư mục dự án, có mốc để hoàn tác mỗi lượt.')}</Typography>
        {(projects.data ?? []).filter((p) => p.exists !== false).map((p) => (
          <MenuItem key={p.id} selected={p.id === projectId} onClick={() => pick(p.id)}>
            <ListItemIcon>{p.id === projectId && <TickCircle size={15} color="currentColor" />}</ListItemIcon>
            <ListItemText primary={p.name} secondary={p.path} slotProps={{ secondary: { noWrap: true, sx: { maxWidth: 260 } } }} />
          </MenuItem>
        ))}
        {projectId && <MenuItem onClick={() => { setEl(null); navigate(`/code/${projectId}`) }}><ListItemIcon /><ListItemText primary={t('Mở dự án')} /></MenuItem>}
        {projectId && <MenuItem onClick={() => pick(null)}><ListItemIcon /><ListItemText primary={t('Không gắn dự án')} /></MenuItem>}
      </Menu>
    </>
  )
}
