// Right-hand panels of the coding workspace: git changes, checkpoints, and the shared diff dialog.
import {
  Alert, Box, Button, Checkbox, CircularProgress, Collapse, Dialog, DialogActions, DialogContent, DialogTitle, IconButton, Link, ListItemIcon,
  Menu, MenuItem, Stack, TextField, Tooltip, Typography,
} from '@mui/material'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowDown2, ArrowRotateLeft, ArrowUp, ArrowDown, Add, Clock, ArrangeHorizontal, Refresh, Save2, TickCircle, Hierarchy2 } from 'iconsax-react'
import { useSnackbar } from 'notistack'
import { useState } from 'react'
import { api } from '../api/client'
import { timeAgo, useConfirm } from '../components/ui'
import { t } from '../i18n'
import { DiffView } from './Editor'
import { PrWatches } from './PrWatches'
import { KIND_COLOR, KIND_LABEL, KIND_LETTER, P, checkpointLabel, codeApi, type Checkpoint, type Diff, type FileChange, type GitStatus } from './api'

export function DiffDialog({ title, load, onClose, actions }: { title: string; load: (() => Promise<Diff>) | null; onClose: () => void; actions?: React.ReactNode }) {
  const q = useQuery({ queryKey: ['code-diff', title], queryFn: () => load!(), enabled: !!load, gcTime: 0 })
  return (
    <Dialog open={!!load} onClose={onClose} maxWidth="lg" fullWidth>
      <DialogTitle sx={{ pb: 1 }}>{title}</DialogTitle>
      <DialogContent>
        <Stack direction="row" sx={{ mb: 1, color: 'text.secondary', fontSize: 12 }}>
          <Box sx={{ flex: 1 }}>{t('Trước')}</Box><Box sx={{ flex: 1 }}>{t('Sau')}</Box>
        </Stack>
        {q.isLoading && <CircularProgress size={20} />}
        {q.error && <Alert severity="error">{(q.error as Error).message}</Alert>}
        {q.data && (q.data.before === null && q.data.after === null
          ? <Alert severity="info">{t('Tệp nhị phân hoặc quá lớn, không xem khác biệt được.')}</Alert>
          : <DiffView before={q.data.before ?? ''} after={q.data.after ?? ''} path={q.data.path} height="65vh" />)}
      </DialogContent>
      <DialogActions>{actions}<Button onClick={onClose}>{t('Đóng')}</Button></DialogActions>
    </Dialog>
  )
}

function ChangeRow({ path, kind, added, removed, onView, extra }: { path: string; kind: string; added?: number; removed?: number; onView?: () => void; extra?: React.ReactNode }) {
  const name = path.split('/').pop()
  const dir = path.slice(0, path.length - (name?.length ?? 0)).replace(/\/$/, '')
  return (
    <Stack direction="row" spacing={0.75} onClick={onView} sx={{ alignItems: 'center', py: 0.4, px: 0.5, borderRadius: 1, cursor: onView ? 'pointer' : 'default', '&:hover': { bgcolor: 'action.hover' } }}>
      {extra}
      <Typography noWrap sx={{ fontSize: 13, flexShrink: 0, maxWidth: '60%' }}>{name}</Typography>
      <Typography noWrap sx={{ fontSize: 11.5, color: 'text.secondary', flex: 1 }}>{dir}</Typography>
      {added !== undefined && <Typography sx={{ fontSize: 11, color: '#2CA87F' }}>+{added}</Typography>}
      {removed !== undefined && <Typography sx={{ fontSize: 11, color: '#DC2626' }}>−{removed}</Typography>}
      <Tooltip title={t(KIND_LABEL[kind] ?? kind)}><Box sx={{ width: 16, textAlign: 'center', fontSize: 11, fontWeight: 700, color: KIND_COLOR[kind] }}>{KIND_LETTER[kind]}</Box></Tooltip>
    </Stack>
  )
}

export function GitPanel({ pid, onChanged }: { pid: string; onChanged: () => void }) {
  const qc = useQueryClient()
  const { enqueueSnackbar } = useSnackbar()
  const { confirm, dialog } = useConfirm()
  const st = useQuery({ queryKey: ['code-git', pid], queryFn: () => api.get<GitStatus>(`${P(pid)}/git`), refetchInterval: 5000 })
  const gh = useQuery({ queryKey: ['github'], queryFn: () => api.get<{ connected: boolean; login: string }>('/code/github') })
  const [msg, setMsg] = useState('')
  const [picked, setPicked] = useState<Set<string> | null>(null)
  const [busy, setBusy] = useState('')
  const [diff, setDiff] = useState<string | null>(null)
  const [branchMenu, setBranchMenu] = useState<HTMLElement | null>(null)
  const [prOpen, setPrOpen] = useState(false)
  const branches = useQuery({ queryKey: ['code-branches', pid], queryFn: () => api.get<{ name: string; current: boolean }[]>(`${P(pid)}/git/branches`), enabled: !!branchMenu })
  const files = st.data?.files ?? []
  const chosen = picked ?? new Set(files.map((f) => f.path))
  const refresh = () => { qc.invalidateQueries({ queryKey: ['code-git', pid] }); onChanged() }

  const run = async (label: string, fn: () => Promise<unknown>, ok?: string) => {
    setBusy(label)
    try {
      const r = await fn()
      const out = (r as { output?: string })?.output
      if (ok || out) enqueueSnackbar(ok ?? out, { variant: 'success' })
      refresh()
      return r
    } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error', style: { whiteSpace: 'pre-wrap' } }) } finally { setBusy('') }
  }
  const commit = async () => {
    const paths = files.filter((f) => chosen.has(f.path)).map((f) => f.path)
    if (!paths.length || !msg.trim()) return
    const all = paths.length === files.length
    const r = await run('commit', () => api.post<{ sha: string }>(`${P(pid)}/git/commit`, { message: msg.trim(), paths: all ? null : paths.flatMap((p) => [p, ...files.filter((f) => f.path === p && f.old).map((f) => f.old)]) }))
    if (r) { setMsg(''); setPicked(null); enqueueSnackbar(t('Đã commit {sha}', { sha: (r as { sha: string }).sha }), { variant: 'success' }) }
  }
  const discard = async (paths: string[]) => {
    if (await confirm(t('Bỏ thay đổi chưa commit của {n} tệp? AgentX tạo mốc trước, nên vẫn khôi phục được ở tab Mốc.', { n: paths.length }), t('Bỏ thay đổi'))) {
      await run('discard', () => api.post(`${P(pid)}/git/discard`, { paths }))
    }
  }

  if (st.isLoading) return <Box sx={{ p: 2 }}><CircularProgress size={18} /></Box>
  if (st.error) return <Alert severity="error" sx={{ m: 1.5 }}>{(st.error as Error).message}</Alert>
  if (!st.data?.repo) {
    return (
      <Stack spacing={1.5} sx={{ p: 2 }}>
        <Typography color="text.secondary" sx={{ fontSize: 13 }}>{t('Thư mục này chưa dùng git. Mốc khôi phục của AgentX vẫn hoạt động mà không cần git.')}</Typography>
        <Button variant="outlined" size="small" disabled={!!busy} onClick={() => run('init', () => api.post(`${P(pid)}/git/init`), t('Đã tạo kho git'))}>{t('Bật git cho dự án')}</Button>
      </Stack>
    )
  }
  const s = st.data
  return (
    <Box sx={{ p: 1.5 }}>
      {dialog}
      <Stack direction="row" spacing={0.5} sx={{ alignItems: 'center', mb: 1 }}>
        <Button size="small" color="secondary" startIcon={<Hierarchy2 size={14} color="currentColor" />} endIcon={<ArrowDown2 size={12} color="currentColor" />} onClick={(e) => setBranchMenu(e.currentTarget)} sx={{ textTransform: 'none', minWidth: 0, maxWidth: 170 }}>
          <Typography noWrap sx={{ fontSize: 13 }}>{s.branch}</Typography>
        </Button>
        <Box sx={{ flex: 1 }} />
        {s.remote && <>
          <Tooltip title={t('Kéo về (pull)') + (s.behind ? ` · ${s.behind}` : '')}><span><IconButton size="small" aria-label={t('Kéo về (pull)')} disabled={!!busy} onClick={() => run('pull', () => api.post(`${P(pid)}/git/pull`))}><ArrowDown size={16} color="currentColor" />{!!s.behind && <Typography sx={{ fontSize: 11 }}>{s.behind}</Typography>}</IconButton></span></Tooltip>
          <Tooltip title={t('Đẩy lên (push)') + (s.ahead ? ` · ${s.ahead}` : '')}><span><IconButton size="small" aria-label={t('Đẩy lên (push)')} disabled={!!busy} onClick={() => run('push', () => api.post(`${P(pid)}/git/push`))}><ArrowUp size={16} color="currentColor" />{!!s.ahead && <Typography sx={{ fontSize: 11 }}>{s.ahead}</Typography>}</IconButton></span></Tooltip>
        </>}
        <Tooltip title={t('Làm mới')}><IconButton size="small" aria-label={t('Làm mới')} onClick={refresh}><Refresh size={15} color="currentColor" /></IconButton></Tooltip>
      </Stack>
      <Menu anchorEl={branchMenu} open={!!branchMenu} onClose={() => setBranchMenu(null)}>
        {(branches.data ?? []).map((b) => (
          <MenuItem key={b.name} selected={b.current} onClick={() => { setBranchMenu(null); if (!b.current) run('checkout', () => api.post(`${P(pid)}/git/checkout`, { name: b.name })) }}>
            <ListItemIcon>{b.current && <TickCircle size={15} color="currentColor" />}</ListItemIcon>{b.name}
          </MenuItem>
        ))}
        <MenuItem onClick={async () => {
          setBranchMenu(null)
          const name = window.prompt(t('Tên nhánh mới'))?.trim()
          if (name) run('checkout', () => api.post(`${P(pid)}/git/checkout`, { name, create: true }), t('Đã tạo nhánh {name}', { name }))
        }}><ListItemIcon><Add size={15} color="currentColor" /></ListItemIcon>{t('Nhánh mới…')}</MenuItem>
      </Menu>

      <TextField fullWidth size="small" multiline minRows={2} maxRows={6} placeholder={t('Nội dung commit (Ctrl+Enter)')} value={msg} onChange={(e) => setMsg(e.target.value)}
        onKeyDown={(e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) commit() }} />
      <Button fullWidth variant="contained" size="small" sx={{ mt: 1 }} disabled={!msg.trim() || !chosen.size || !!busy} onClick={commit}
        startIcon={busy === 'commit' ? <CircularProgress size={14} color="inherit" /> : <TickCircle size={16} color="currentColor" />}>
        {chosen.size === files.length ? t('Commit tất cả ({n})', { n: files.length }) : t('Commit {n} tệp đã chọn', { n: chosen.size })}
      </Button>
      {gh.data?.connected && s.remote?.includes('github.com') && (
        <Button fullWidth size="small" sx={{ mt: 0.75 }} startIcon={<ArrangeHorizontal size={15} color="currentColor" />} onClick={() => setPrOpen(true)}>{t('Mở pull request')}</Button>
      )}

      <Stack direction="row" sx={{ alignItems: 'center', mt: 2, mb: 0.5 }}>
        <Typography variant="overline" sx={{ flex: 1, color: 'text.secondary' }}>{t('Thay đổi chưa commit')} · {files.length}</Typography>
        {!!files.length && <Tooltip title={t('Bỏ mọi thay đổi đã chọn')}><IconButton size="small" aria-label={t('Bỏ mọi thay đổi đã chọn')} onClick={() => discard([...chosen])}><ArrowRotateLeft size={14} color="currentColor" /></IconButton></Tooltip>}
      </Stack>
      {!files.length && <Typography sx={{ fontSize: 13, color: 'text.secondary', px: 0.5 }}>{t('Không có gì thay đổi.')}</Typography>}
      {files.map((f) => (
        <ChangeRow key={f.path} path={f.path} kind={f.kind} onView={f.kind === 'deleted' || f.kind === 'untracked' || f.kind === 'added' || f.kind === 'modified' ? () => setDiff(f.path) : undefined}
          extra={<Checkbox size="small" sx={{ p: 0.25 }} checked={chosen.has(f.path)} onClick={(e) => e.stopPropagation()} onChange={(e) => {
            const n = new Set(chosen); if (e.target.checked) n.add(f.path); else n.delete(f.path); setPicked(n)
          }} />} />
      ))}
      {gh.data?.connected && s.remote?.includes('github.com') && <PrWatches pid={pid} />}
      <GitLog pid={pid} />
      <DiffDialog title={diff ?? ''} load={diff ? () => codeApi.gitDiff(pid, diff) : null} onClose={() => setDiff(null)}
        actions={diff && <Button color="error" onClick={() => { const d = diff; setDiff(null); discard([d]) }}>{t('Bỏ thay đổi tệp này')}</Button>} />
      <PullDialog pid={pid} open={prOpen} branch={s.branch ?? ''} onClose={() => setPrOpen(false)} />
    </Box>
  )
}

function GitLog({ pid }: { pid: string }) {
  const [open, setOpen] = useState(false)
  const log = useQuery({ queryKey: ['code-log', pid], queryFn: () => api.get<{ sha: string; author: string; at: number; subject: string }[]>(`${P(pid)}/git/log`), enabled: open })
  return (
    <Box sx={{ mt: 2 }}>
      <Button size="small" color="secondary" onClick={() => setOpen(!open)} endIcon={<ArrowDown2 size={12} color="currentColor" />} sx={{ textTransform: 'none' }}>{t('Lịch sử commit')}</Button>
      <Collapse in={open}>
        {(log.data ?? []).map((c) => (
          <Box key={c.sha} sx={{ px: 0.5, py: 0.5 }}>
            <Typography noWrap sx={{ fontSize: 13 }}>{c.subject}</Typography>
            <Typography sx={{ fontSize: 11.5, color: 'text.secondary' }}>{c.sha} · {c.author} · {timeAgo(c.at)}</Typography>
          </Box>
        ))}
        {log.data && !log.data.length && <Typography sx={{ fontSize: 12, color: 'text.secondary', px: 0.5 }}>{t('Chưa có commit nào.')}</Typography>}
      </Collapse>
    </Box>
  )
}

function PullDialog({ pid, open, branch, onClose }: { pid: string; open: boolean; branch: string; onClose: () => void }) {
  const { enqueueSnackbar } = useSnackbar()
  const [title, setTitle] = useState('')
  const [body, setBody] = useState('')
  const [draft, setDraft] = useState(false)
  const [busy, setBusy] = useState(false)
  const pulls = useQuery({ queryKey: ['code-pulls', pid], queryFn: () => api.get<{ github: boolean; repo?: string; pulls: { number: number; title: string; url: string; head: string }[] }>(`${P(pid)}/pulls`), enabled: open })
  const submit = async () => {
    setBusy(true)
    try {
      const r = await api.post<{ number: number; url: string }>(`${P(pid)}/pulls`, { title, body, draft })
      enqueueSnackbar(t('Đã mở pull request #{n}', { n: r.number }), { variant: 'success' })
      window.open(r.url, '_blank', 'noopener')
      onClose()
    } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) } finally { setBusy(false) }
  }
  return (
    <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle>{t('Pull request từ nhánh {branch}', { branch })}</DialogTitle>
      <DialogContent>
        <Stack spacing={2} sx={{ mt: 1 }}>
          <TextField label={t('Tiêu đề')} value={title} onChange={(e) => setTitle(e.target.value)} autoFocus />
          <TextField label={t('Mô tả')} value={body} onChange={(e) => setBody(e.target.value)} multiline minRows={4} />
          <Stack direction="row" sx={{ alignItems: 'center' }}><Checkbox checked={draft} onChange={(e) => setDraft(e.target.checked)} /><Typography>{t('Bản nháp (draft)')}</Typography></Stack>
          {!!pulls.data?.pulls.length && <Box>
            <Typography variant="overline" color="text.secondary">{t('Đang mở trên {repo}', { repo: pulls.data.repo ?? '' })}</Typography>
            {pulls.data.pulls.map((p) => <Typography key={p.number} sx={{ fontSize: 13 }}><Link href={p.url} target="_blank" rel="noopener">#{p.number} {p.title}</Link> · {p.head}</Typography>)}
          </Box>}
        </Stack>
      </DialogContent>
      <DialogActions><Button onClick={onClose}>{t('Huỷ')}</Button><Button variant="contained" disabled={!title.trim() || busy} onClick={submit}>{t('Đẩy nhánh và mở PR')}</Button></DialogActions>
    </Dialog>
  )
}

export function CheckpointsPanel({ pid, onRestored }: { pid: string; onRestored: () => void }) {
  const qc = useQueryClient()
  const { enqueueSnackbar } = useSnackbar()
  const { confirm, dialog } = useConfirm()
  const cps = useQuery({ queryKey: ['code-checkpoints', pid], queryFn: () => api.get<Checkpoint[]>(`${P(pid)}/checkpoints`) })
  const [open, setOpen] = useState<string | null>(null)
  const [diff, setDiff] = useState<{ sha: string; path: string } | null>(null)
  const changes = useQuery({ queryKey: ['code-cp-changes', pid, open], queryFn: () => api.get<FileChange[]>(`${P(pid)}/checkpoints/${open}/changes`), enabled: !!open })
  const refresh = () => { qc.invalidateQueries({ queryKey: ['code-checkpoints', pid] }); qc.invalidateQueries({ queryKey: ['code-cp-changes', pid] }) }

  const save = async () => {
    const r = await api.post<{ created: Checkpoint | null }>(`${P(pid)}/checkpoints`, {})
    enqueueSnackbar(r.created ? t('Đã tạo mốc') : t('Không có gì thay đổi từ mốc trước'), { variant: r.created ? 'success' : 'info' })
    refresh()
  }
  const restore = async (sha: string, paths?: string[]) => {
    const what = paths ? (paths.length === 1 ? paths[0] : t('{n} tệp', { n: paths.length })) : t('toàn bộ dự án')
    if (!(await confirm(t('Đưa {what} về như lúc tạo mốc này? Trạng thái hiện tại được lưu thành một mốc mới trước, nên có thể hoàn tác.', { what }), t('Khôi phục')))) return
    try {
      await codeApi.restore(pid, sha, paths)
      enqueueSnackbar(t('Đã khôi phục'), { variant: 'success' })
      refresh(); onRestored()
    } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) }
  }

  return (
    <Box sx={{ p: 1.5 }}>
      {dialog}
      <Typography sx={{ fontSize: 12.5, color: 'text.secondary', mb: 1 }}>{t('AgentX tự lưu mốc trước mỗi lượt AI, trước khi xoá, đổi tên, pull hay khôi phục. Mốc nằm ngoài dự án, không đụng tới git của bạn.')}</Typography>
      <Button fullWidth size="small" variant="outlined" startIcon={<Save2 size={15} color="currentColor" />} onClick={save}>{t('Tạo mốc ngay')}</Button>
      {cps.isLoading && <CircularProgress size={18} sx={{ mt: 2 }} />}
      {cps.data && !cps.data.length && <Typography sx={{ mt: 2, fontSize: 13, color: 'text.secondary' }}>{t('Chưa có mốc nào.')}</Typography>}
      <Box sx={{ mt: 1.5 }}>
        {(cps.data ?? []).map((cp) => (
          <Box key={cp.id} sx={{ borderLeft: 2, borderColor: open === cp.id ? 'primary.main' : 'divider', pl: 1.25, py: 0.75, ml: 0.5 }}>
            <Stack direction="row" spacing={0.5} sx={{ alignItems: 'flex-start', cursor: 'pointer' }} onClick={() => setOpen(open === cp.id ? null : cp.id)}>
              <Box sx={{ flex: 1, minWidth: 0 }}>
                <Typography sx={{ fontSize: 13, fontWeight: 500 }} noWrap>{checkpointLabel(cp.label)}</Typography>
                <Stack direction="row" spacing={0.75} sx={{ alignItems: 'center', color: 'text.secondary', fontSize: 11.5 }}>
                  <Clock size={11} color="currentColor" /><span>{timeAgo(cp.at)}</span>
                  {!!cp.files && <span>· {t('{n} tệp', { n: cp.files })}</span>}
                </Stack>
              </Box>
              <Tooltip title={t('Khôi phục toàn bộ về mốc này')}><IconButton size="small" aria-label={t('Khôi phục toàn bộ về mốc này')} onClick={(e) => { e.stopPropagation(); restore(cp.id) }}><ArrowRotateLeft size={14} color="currentColor" /></IconButton></Tooltip>
            </Stack>
            <Collapse in={open === cp.id} unmountOnExit>
              <Typography sx={{ fontSize: 11.5, color: 'text.secondary', mt: 0.75 }}>{t('Khác biệt giữa mốc này và hiện tại:')}</Typography>
              {changes.isLoading && <CircularProgress size={14} />}
              {changes.data && !changes.data.length && <Typography sx={{ fontSize: 12.5 }}>{t('Giống hệt hiện tại.')}</Typography>}
              {(changes.data ?? []).map((f) => (
                <ChangeRow key={f.path} path={f.path} kind={f.status} added={f.added} removed={f.removed} onView={() => setDiff({ sha: cp.id, path: f.path })}
                  extra={<Tooltip title={t('Khôi phục riêng tệp này')}><IconButton size="small" sx={{ p: 0.25 }} aria-label={t('Khôi phục riêng tệp này')} onClick={(e) => { e.stopPropagation(); restore(cp.id, [f.path]) }}><ArrowRotateLeft size={12} color="currentColor" /></IconButton></Tooltip>} />
              ))}
            </Collapse>
          </Box>
        ))}
      </Box>
      <DiffDialog title={diff ? `${diff.path} · ${t('mốc → hiện tại')}` : ''} load={diff ? () => codeApi.checkpointDiff(pid, diff.sha, diff.path) : null} onClose={() => setDiff(null)}
        actions={diff && <Button startIcon={<ArrowRotateLeft size={15} color="currentColor" />} onClick={() => { const d = diff; setDiff(null); restore(d.sha, [d.path]) }}>{t('Khôi phục tệp này')}</Button>} />
    </Box>
  )
}
