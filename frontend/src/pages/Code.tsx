// Coding workspace. /code lists projects; /code/:projectId is the editor with files, git, checkpoints,
// search, terminals and an "ask AI" chat that works inside the project folder.
import {
  Alert, Avatar, Box, Button, Card, CardActionArea, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, Grid, IconButton,
  InputAdornment, List, ListItemButton, ListItemText, Menu, MenuItem, Stack, Tab, Tabs, TextField, Tooltip, Typography, alpha,
} from '@mui/material'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Add, ArrowLeft, CloseCircle, Code1, DocumentCode, Folder2, FolderOpen, Hierarchy2, MessageText1, Monitor, SearchNormal1, Trash, Clock, Save2,
} from 'iconsax-react'
import { useSnackbar } from 'notistack'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { api } from '../api/client'
import { EmptyState, MainCard, PageHeader, SoftChip, timeAgo, useConfirm } from '../components/ui'
import { CodeEditor } from '../code/Editor'
import { FileTree, type TreeAction } from '../code/FileTree'
import { CheckpointsPanel, GitPanel } from '../code/Panels'
import { TerminalPanel } from '../code/TerminalPanel'
import { P, type GitStatus, type OpenFile, type Project } from '../code/api'
import { t } from '../i18n'

/** Delete a separate branch folder. Uncommitted work there is lost only after a second, explicit yes. */
export async function removeWorktree(p: Project, confirm: (title: string, text: string) => Promise<boolean>) {
  if (!(await confirm(t('Xoá nhánh riêng?'), t('“{name}”: thư mục của nó bị xoá; nhánh git và các commit vẫn còn trong dự án gốc.', { name: p.name })))) return false
  try {
    await api.del(`/code/projects/${p.id}/worktree`)
  } catch (e) {
    if (!(e as Error).message.includes('chưa commit')) throw e
    if (!(await confirm(t('Xoá cả thay đổi?'), t('{msg}. Xoá luôn thì các thay đổi đó mất hẳn, không hoàn tác được.', { msg: (e as Error).message })))) return false
    await api.del(`/code/projects/${p.id}/worktree`, { force: true })
  }
  return true
}

export default function Code() {
  const { projectId } = useParams()
  return projectId ? <Workspace pid={projectId} /> : <Projects />
}

// ---- project list ------------------------------------------------------------------------------
function Projects() {
  const navigate = useNavigate()
  const qc = useQueryClient()
  const { enqueueSnackbar } = useSnackbar()
  const { confirm, dialog } = useConfirm()
  const projects = useQuery({ queryKey: ['code-projects'], queryFn: () => api.get<Project[]>('/code/projects') })
  const [add, setAdd] = useState<'folder' | 'new' | 'clone' | null>(null)

  const forget = async (p: Project) => {
    if (p.parent) {
      try {
        if (await removeWorktree(p, confirm)) { qc.invalidateQueries({ queryKey: ['code-projects'] }); enqueueSnackbar(t('Đã xoá nhánh riêng'), { variant: 'success' }) }
      } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) }
      return
    }
    if (await confirm(t('Bỏ “{name}” khỏi danh sách? Thư mục và tệp trên máy vẫn giữ nguyên; chỉ các mốc khôi phục của AgentX bị xoá.', { name: p.name }), t('Bỏ khỏi danh sách'))) {
      await api.del(`/code/projects/${p.id}`)
      qc.invalidateQueries({ queryKey: ['code-projects'] })
      enqueueSnackbar(t('Đã bỏ khỏi danh sách'), { variant: 'success' })
    }
  }

  return (
    <>
      {dialog}
      <PageHeader title={t('Lập trình')} crumbs={[t('Năng lực')]} subtitle={t('Mở một thư mục code, sửa tệp, chạy terminal, dùng git và nhờ AI làm việc ngay trong dự án.')}
        actions={<Stack direction="row" spacing={1}>
          <Button variant="outlined" startIcon={<Hierarchy2 size={18} color="currentColor" />} onClick={() => setAdd('clone')}>{t('Clone từ Git')}</Button>
          <Button variant="outlined" startIcon={<Add size={18} color="currentColor" />} onClick={() => setAdd('new')}>{t('Dự án mới')}</Button>
          <Button variant="contained" startIcon={<FolderOpen size={18} color="currentColor" />} onClick={() => setAdd('folder')}>{t('Mở thư mục')}</Button>
        </Stack>} />
      <Grid container spacing={2.5}>
        <Grid size={{ xs: 12, lg: 8 }}>
          {projects.isLoading && <CircularProgress size={24} />}
          {projects.data && !projects.data.length && (
            <MainCard><EmptyState icon={<Code1 size={40} color="currentColor" />} title={t('Chưa có dự án nào')}
              text={t('Mở một thư mục code có sẵn trên máy, tạo dự án mới hoặc clone một repo.')}
              action={<Button variant="contained" onClick={() => setAdd('folder')}>{t('Mở thư mục')}</Button>} /></MainCard>
          )}
          <Grid container spacing={2}>
            {(projects.data ?? []).map((p) => (
              <Grid key={p.id} size={{ xs: 12, md: 6 }}>
                <Card variant="outlined" sx={{ borderRadius: 3, position: 'relative', '&:hover .forget': { opacity: 1 } }}>
                  <CardActionArea onClick={() => navigate(`/code/${p.id}`)} sx={{ p: 2.25 }} disabled={!p.exists}>
                    <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center' }}>
                      <Avatar variant="rounded" sx={{ bgcolor: alpha('#4680FF', 0.12), color: '#4680FF' }}><DocumentCode size={22} color="currentColor" /></Avatar>
                      <Box sx={{ minWidth: 0, flex: 1 }}>
                        <Stack direction="row" spacing={0.75} sx={{ alignItems: 'center', minWidth: 0 }}>
                          <Typography variant="h6" noWrap>{p.name}</Typography>
                          {p.parent && <SoftChip label={t('nhánh riêng')} color="#7265E6" />}
                        </Stack>
                        <Typography noWrap sx={{ fontSize: 12.5, color: 'text.secondary', fontFamily: 'ui-monospace, Consolas, monospace' }}>{p.path}</Typography>
                        <Typography sx={{ fontSize: 12, color: p.exists ? 'text.secondary' : 'error.main', mt: 0.5 }}>
                          {p.exists ? t('Mở {ago}', { ago: timeAgo(p.opened_at) }) : t('Không tìm thấy thư mục')}
                        </Typography>
                      </Box>
                    </Stack>
                  </CardActionArea>
                  <Tooltip title={p.parent ? t('Xoá nhánh riêng') : t('Bỏ khỏi danh sách')}><IconButton className="forget" size="small" aria-label={p.parent ? t('Xoá nhánh riêng') : t('Bỏ khỏi danh sách')} onClick={() => forget(p)} sx={{ position: 'absolute', top: 8, right: 8, opacity: { xs: 1, md: 0 } }}><Trash size={15} color="currentColor" /></IconButton></Tooltip>
                </Card>
              </Grid>
            ))}
          </Grid>
        </Grid>
        <Grid size={{ xs: 12, lg: 4 }}><GitHubCard /></Grid>
      </Grid>
      <AddProject kind={add} onClose={() => setAdd(null)} onDone={(p) => { setAdd(null); qc.invalidateQueries({ queryKey: ['code-projects'] }); navigate(`/code/${p.id}`) }} />
    </>
  )
}

function GitHubCard() {
  const qc = useQueryClient()
  const { enqueueSnackbar } = useSnackbar()
  const gh = useQuery({ queryKey: ['github'], queryFn: () => api.get<{ connected: boolean; login: string; name: string }>('/code/github') })
  const [token, setToken] = useState('')
  const [busy, setBusy] = useState(false)
  const connect = async () => {
    setBusy(true)
    try { await api.put('/code/github', { token: token.trim() }); setToken(''); qc.invalidateQueries({ queryKey: ['github'] }) } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) } finally { setBusy(false) }
  }
  return (
    <MainCard title="GitHub">
      {gh.data?.connected ? (
        <Stack spacing={1.5}>
          <Typography>{t('Đã kết nối với tài khoản {login}.', { login: gh.data.login })}</Typography>
          <Typography sx={{ fontSize: 13, color: 'text.secondary' }}>{t('Dùng để clone repo riêng tư, pull, push và mở pull request. Token được mã hoá trên máy và không ghi vào thư mục dự án.')}</Typography>
          <Button color="error" variant="outlined" size="small" onClick={async () => { await api.del('/code/github'); qc.invalidateQueries({ queryKey: ['github'] }) }}>{t('Ngắt kết nối')}</Button>
        </Stack>
      ) : (
        <Stack spacing={1.5}>
          <Typography sx={{ fontSize: 13, color: 'text.secondary' }}>{t('Dán một personal access token (fine-grained, quyền Contents và Pull requests: đọc/ghi) để làm việc với repo GitHub. Không bắt buộc với repo công khai hoặc dự án không dùng GitHub.')}</Typography>
          <TextField size="small" type="password" label="Token" value={token} onChange={(e) => setToken(e.target.value)} autoComplete="off" />
          <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
            <Button variant="contained" size="small" disabled={token.trim().length < 10 || busy} onClick={connect}>{t('Kết nối')}</Button>
            <Typography component="a" href="https://github.com/settings/personal-access-tokens/new" target="_blank" rel="noopener" sx={{ fontSize: 13 }}>{t('Tạo token trên GitHub')}</Typography>
          </Stack>
        </Stack>
      )}
    </MainCard>
  )
}

function AddProject({ kind, onClose, onDone }: { kind: 'folder' | 'new' | 'clone' | null; onClose: () => void; onDone: (p: Project) => void }) {
  const { enqueueSnackbar } = useSnackbar()
  const [path, setPath] = useState('')
  const [name, setName] = useState('')
  const [url, setUrl] = useState('')
  const [parent, setParent] = useState('')
  const [busy, setBusy] = useState(false)
  const gh = useQuery({ queryKey: ['github'], queryFn: () => api.get<{ connected: boolean }>('/code/github'), enabled: kind === 'clone' })
  const repos = useQuery({ queryKey: ['github-repos'], queryFn: () => api.get<{ full_name: string; url: string; private: boolean; description: string }[]>('/code/github/repos'), enabled: kind === 'clone' && !!gh.data?.connected })
  useEffect(() => { if (kind) { setPath(''); setName(''); setUrl(''); setParent('') } }, [kind])
  const submit = async () => {
    setBusy(true)
    try {
      const p = kind === 'folder' ? await api.post<Project>('/code/projects', { path: path.trim(), name })
        : kind === 'new' ? await api.post<Project>('/code/projects/new', { name, parent: parent.trim() })
          : await api.post<Project>('/code/projects/clone', { url: url.trim(), name, parent: parent.trim() })
      onDone(p)
    } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) } finally { setBusy(false) }
  }
  const ready = kind === 'folder' ? !!path.trim() : kind === 'new' ? !!name.trim() : !!url.trim()
  const filtered = (repos.data ?? []).filter((r) => !url || r.full_name.toLowerCase().includes(url.toLowerCase()) || r.url === url).slice(0, 8)
  return (
    <Dialog open={!!kind} onClose={busy ? undefined : onClose} maxWidth="sm" fullWidth>
      <DialogTitle>{kind === 'folder' ? t('Mở thư mục có sẵn') : kind === 'new' ? t('Tạo dự án mới') : t('Clone từ Git')}</DialogTitle>
      <DialogContent>
        <Stack spacing={2} sx={{ mt: 1 }}>
          {kind === 'folder' && <TextField autoFocus label={t('Đường dẫn thư mục')} placeholder={'C:\\Users\\...\\my-app'} value={path} onChange={(e) => setPath(e.target.value)} helperText={t('Dán đường dẫn đầy đủ. AgentX chỉ ghi nhớ thư mục, không chép hay di chuyển gì.')} onKeyDown={(e) => e.key === 'Enter' && ready && submit()} />}
          {kind === 'clone' && <>
            <TextField autoFocus label={t('Địa chỉ repo')} placeholder="https://github.com/owner/repo.git" value={url} onChange={(e) => setUrl(e.target.value)} />
            {gh.data?.connected && !!filtered.length && <List dense sx={{ border: 1, borderColor: 'divider', borderRadius: 2, maxHeight: 240, overflow: 'auto' }}>
              {filtered.map((r) => <ListItemButton key={r.url} selected={url === r.url} onClick={() => setUrl(r.url)}><ListItemText primary={r.full_name + (r.private ? ' 🔒' : '')} secondary={r.description} /></ListItemButton>)}
            </List>}
            {gh.data && !gh.data.connected && <Alert severity="info">{t('Repo riêng tư cần kết nối GitHub trước (thẻ GitHub bên phải).')}</Alert>}
          </>}
          {kind !== 'folder' && <TextField autoFocus={kind === 'new'} label={kind === 'new' ? t('Tên dự án') : t('Tên (không bắt buộc)')} value={name} onChange={(e) => setName(e.target.value)} />}
          {kind !== 'folder' && <TextField label={t('Đặt trong thư mục (không bắt buộc)')} value={parent} onChange={(e) => setParent(e.target.value)} helperText={t('Để trống thì đặt trong data/projects của AgentX.')} />}
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose} disabled={busy}>{t('Huỷ')}</Button>
        <Button variant="contained" disabled={!ready || busy} onClick={submit} startIcon={busy ? <CircularProgress size={14} color="inherit" /> : undefined}>
          {kind === 'folder' ? t('Mở') : kind === 'new' ? t('Tạo') : busy ? t('Đang clone…') : t('Clone')}
        </Button>
      </DialogActions>
    </Dialog>
  )
}

// ---- workspace ---------------------------------------------------------------------------------
interface Tab { path: string; file: OpenFile; draft: string; saving?: boolean; conflict?: boolean; changedOutside?: boolean }

const AUTOSAVE_MS = 1200

function Workspace({ pid }: { pid: string }) {
  const navigate = useNavigate()
  const qc = useQueryClient()
  const { enqueueSnackbar } = useSnackbar()
  const { confirm, dialog } = useConfirm()
  const project = useQuery({ queryKey: ['code-project', pid], queryFn: () => api.get<Project>(`${P(pid)}`), retry: false })
  const git = useQuery({ queryKey: ['code-git', pid], queryFn: () => api.get<GitStatus>(`${P(pid)}/git`), refetchInterval: 5000 })
  const stamp = useQuery({ queryKey: ['code-stamp', pid], queryFn: () => Date.now(), refetchOnWindowFocus: true, staleTime: 0 })
  const chats = useQuery({ queryKey: ['code-chats', pid], queryFn: () => api.get<{ id: string; title: string; updated_at: number }[]>(`${P(pid)}/chats`) })
  const [tabs, setTabs] = useState<Tab[]>([])
  const [active, setActive] = useState<string | null>(null)
  const [side, setSide] = useState<'git' | 'checkpoints' | 'search'>('git')
  const [termOpen, setTermOpen] = useState(false)
  const [ask, setAsk] = useState<{ action: TreeAction; value: string } | null>(null)
  const [jump, setJump] = useState<{ path: string; line: number; n: number } | null>(null)
  const [chatMenu, setChatMenu] = useState<HTMLElement | null>(null)
  const [aiMenu, setAiMenu] = useState<HTMLElement | null>(null)
  const [branchName, setBranchName] = useState({ open: false, name: '' })
  const timers = useRef<Record<string, ReturnType<typeof setTimeout>>>({})
  const tabsRef = useRef(tabs)
  tabsRef.current = tabs

  const marks = useMemo(() => Object.fromEntries((git.data?.files ?? []).map((f) => [f.path, f.kind])), [git.data])
  const current = tabs.find((x) => x.path === active) ?? null
  const patch = (path: string, p: Partial<Tab>) => setTabs((ts) => ts.map((x) => (x.path === path ? { ...x, ...p } : x)))

  const openFile = useCallback(async (path: string, line?: number) => {
    if (!tabsRef.current.some((x) => x.path === path)) {
      try {
        const file = await api.get<OpenFile>(`${P(pid)}/file`, { path })
        setTabs((ts) => (ts.some((x) => x.path === path) ? ts : [...ts, { path, file, draft: file.content }]))
      } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }); return }
    }
    setActive(path)
    if (line) setJump({ path, line, n: Date.now() })
  }, [pid, enqueueSnackbar])

  const save = useCallback(async (path: string, force = false) => {
    const tab = tabsRef.current.find((x) => x.path === path)
    if (!tab || tab.file.binary || tab.file.too_big || (tab.draft === tab.file.content && !force)) return
    clearTimeout(timers.current[path])
    patch(path, { saving: true })
    try {
      const r = await api.put<{ version: string; size: number }>(`${P(pid)}/file`, { path, content: tab.draft, version: force ? null : tab.file.version, eol: tab.file.eol ?? null })
      setTabs((ts) => ts.map((x) => (x.path === path ? { ...x, saving: false, conflict: false, changedOutside: false, file: { ...x.file, version: r.version, content: tab.draft } } : x)))
      qc.invalidateQueries({ queryKey: ['code-git', pid] })
    } catch (e) {
      const msg = (e as Error).message
      patch(path, { saving: false, conflict: /thay đổi ở nơi khác|xoá ở nơi khác/.test(msg) })
      if (!/thay đổi ở nơi khác|xoá ở nơi khác/.test(msg)) enqueueSnackbar(msg, { variant: 'error' })
    }
  }, [pid, qc, enqueueSnackbar])

  const reload = useCallback(async (path: string) => {
    try {
      const file = await api.get<OpenFile>(`${P(pid)}/file`, { path })
      patch(path, { file, draft: file.content, conflict: false, changedOutside: false })
    } catch {
      setTabs((ts) => ts.filter((x) => x.path !== path))  // deleted on disk
    }
  }, [pid])

  // something changed the files (AI turn, restore, git): reload clean tabs, flag edited ones
  useEffect(() => {
    if (!stamp.data) return
    for (const tab of tabsRef.current) {
      api.get<OpenFile>(`${P(pid)}/file`, { path: tab.path }).then((f) => {
        if (f.version === tab.file.version) return
        const cur = tabsRef.current.find((x) => x.path === tab.path)
        if (!cur) return
        if (cur.draft === cur.file.content) patch(tab.path, { file: f, draft: f.content, changedOutside: false })
        else patch(tab.path, { changedOutside: true })
      }).catch(() => patch(tab.path, { changedOutside: true }))
    }
  }, [stamp.data, pid])

  const edit = (path: string, text: string) => {
    patch(path, { draft: text })
    clearTimeout(timers.current[path])
    timers.current[path] = setTimeout(() => save(path), AUTOSAVE_MS)
  }

  const closeTab = async (path: string) => {
    const tab = tabsRef.current.find((x) => x.path === path)
    if (tab && tab.draft !== tab.file.content) await save(path)
    const rest = tabsRef.current.filter((x) => x.path !== path)
    setTabs(rest)
    if (active === path) setActive(rest[rest.length - 1]?.path ?? null)
  }

  const afterDisk = () => {
    qc.invalidateQueries({ queryKey: ['code-tree', pid] })
    qc.invalidateQueries({ queryKey: ['code-git', pid] })
    qc.invalidateQueries({ queryKey: ['code-checkpoints', pid] })
    qc.invalidateQueries({ queryKey: ['code-stamp', pid] })
  }

  const treeAction = async (a: TreeAction) => {
    if (a.kind === 'delete' && a.entry) {
      if (await confirm(t('Xoá {path}? AgentX tạo mốc trước, nên có thể khôi phục ở tab Mốc.', { path: a.entry.path }), t('Xoá'))) {
        try {
          await api.post(`${P(pid)}/delete`, { path: a.entry.path })
          setTabs((ts) => ts.filter((x) => x.path !== a.entry!.path && !x.path.startsWith(a.entry!.path + '/')))
          afterDisk()
        } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) }
      }
      return
    }
    const base = a.entry ? (a.entry.dir && a.kind !== 'rename' ? a.entry.path + '/' : a.kind === 'rename' ? a.entry.path : '') : ''
    setAsk({ action: a, value: base })
  }

  const submitAsk = async () => {
    if (!ask) return
    const { action, value } = ask
    const v = value.trim().replace(/^\/+/, '')
    if (!v) return
    try {
      if (action.kind === 'rename' && action.entry) {
        await api.post(`${P(pid)}/move`, { path: action.entry.path, to: v })
        const from = action.entry.path
        setTabs((ts) => ts.map((x) => (x.path === from || x.path.startsWith(from + '/') ? { ...x, path: v + x.path.slice(from.length) } : x)))
        if (active && (active === from || active.startsWith(from + '/'))) setActive(v + active.slice(from.length))
      } else {
        await api.post(`${P(pid)}/file`, { path: v, folder: action.kind === 'new-folder' })
        if (action.kind === 'new-file') openFile(v)
      }
      setAsk(null)
      afterDisk()
    } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) }
  }

  const askAI = async (where?: string) => {
    const s = await api.post<{ id: string }>('/chat/sessions', { project_id: where ?? pid })
    navigate(`/chat/${s.id}`)
  }
  /** A new branch in its own folder, and a chat working there: the main folder stays as it is. */
  const askOnBranch = () => { setAiMenu(null); setBranchName({ open: true, name: '' }) }
  const createBranch = async () => {
    try {
      const wt = await api.post<Project>(`${P(pid)}/worktrees`, { name: branchName.name })
      setBranchName({ open: false, name: '' })
      qc.invalidateQueries({ queryKey: ['code-projects'] })
      enqueueSnackbar(t('Đã tạo nhánh riêng {name}', { name: wt.name }), { variant: 'success' })
      await askAI(wt.id)
    } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) }
  }
  const mergeBranch = async () => {
    const p = project.data
    if (!p?.parent) return
    if (!(await confirm(t('Gộp vào dự án gốc?'), t('Gộp nhánh {branch} vào dự án gốc. Thay đổi chưa commit ở nhánh riêng được commit trước; dự án gốc được lưu mốc nên hoàn tác được.', { branch: git.data?.branch ?? '' })))) return
    try {
      const r = await api.post<{ branch: string; into: string }>(`${P(pid)}/worktree/merge`)
      enqueueSnackbar(t('Đã gộp {branch} vào {into}', r), { variant: 'success' })
      qc.invalidateQueries({ queryKey: ['code-git'] })
    } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) }
  }
  const dropBranch = async () => {
    const p = project.data
    if (!p?.parent) return
    try {
      if (await removeWorktree(p, confirm)) { qc.invalidateQueries({ queryKey: ['code-projects'] }); navigate(`/code/${p.parent}`) }
    } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) }
  }

  if (project.error) return <Alert severity="error" action={<Button onClick={() => navigate('/code')}>{t('Về danh sách')}</Button>}>{(project.error as Error).message}</Alert>
  const p = project.data
  const dirty = tabs.filter((x) => x.draft !== x.file.content).length

  return (
    <Box sx={{ height: 'calc(100vh - 98px)', display: 'flex', flexDirection: 'column', border: 1, borderColor: 'divider', borderRadius: 3, overflow: 'hidden', bgcolor: 'background.paper' }}>
      {dialog}
      <Stack direction="row" spacing={1} sx={{ alignItems: 'center', px: 1.5, py: 0.75, borderBottom: 1, borderColor: 'divider' }}>
        <Tooltip title={t('Danh sách dự án')}><IconButton size="small" aria-label={t('Danh sách dự án')} onClick={() => navigate('/code')}><ArrowLeft size={18} color="currentColor" /></IconButton></Tooltip>
        <Box sx={{ minWidth: 0, flex: 1 }}>
          <Typography variant="h6" noWrap sx={{ lineHeight: 1.2 }}>{p?.name ?? '…'}</Typography>
          <Typography noWrap sx={{ fontSize: 11.5, color: 'text.secondary', fontFamily: 'ui-monospace, Consolas, monospace' }}>
            {p?.path}{git.data?.repo ? ` · ${git.data.branch}` : ''}{dirty ? ` · ${t('{n} tệp chưa lưu', { n: dirty })}` : ''}
          </Typography>
        </Box>
        <Button size="small" color="secondary" variant={termOpen ? 'contained' : 'outlined'} startIcon={<Monitor size={16} color="currentColor" />} onClick={() => setTermOpen(!termOpen)} sx={{ borderColor: 'divider' }}>Terminal</Button>
        {!!chats.data?.length && <Tooltip title={t('Các cuộc trò chuyện của dự án')}><IconButton size="small" aria-label={t('Các cuộc trò chuyện của dự án')} onClick={(e) => setChatMenu(e.currentTarget)}><Clock size={18} color="currentColor" /></IconButton></Tooltip>}
        <Menu anchorEl={chatMenu} open={!!chatMenu} onClose={() => setChatMenu(null)}>
          {(chats.data ?? []).map((c) => <MenuItem key={c.id} onClick={() => navigate(`/chat/${c.id}`)}><ListItemText primary={c.title || t('Cuộc trò chuyện mới')} secondary={timeAgo(c.updated_at)} /></MenuItem>)}
        </Menu>
        {p?.parent && <>
          <SoftChip label={t('nhánh riêng')} color="#7265E6" />
          <Button size="small" variant="outlined" onClick={mergeBranch}>{t('Gộp vào dự án gốc')}</Button>
          <Button size="small" color="error" onClick={dropBranch}>{t('Xoá nhánh riêng')}</Button>
        </>}
        <Button size="small" variant="contained" startIcon={<MessageText1 size={16} color="currentColor" />}
          onClick={(e) => (p && !p.parent && git.data?.repo ? setAiMenu(e.currentTarget) : askAI())}>{t('Nhờ AI làm')}</Button>
        <Menu anchorEl={aiMenu} open={!!aiMenu} onClose={() => setAiMenu(null)}>
          <MenuItem onClick={() => { setAiMenu(null); askAI() }}><ListItemText primary={t('Ngay trong thư mục này')} secondary={t('AI sửa thẳng các tệp bạn đang mở')} /></MenuItem>
          <MenuItem onClick={askOnBranch}><ListItemText primary={t('Trên nhánh riêng mới')} secondary={t('Một thư mục riêng trên nhánh git mới, gộp lại khi xong')} /></MenuItem>
        </Menu>
      </Stack>
      <Dialog open={branchName.open} onClose={() => setBranchName({ open: false, name: '' })} maxWidth="xs" fullWidth>
        <DialogTitle>{t('Nhánh riêng mới')}</DialogTitle>
        <DialogContent>
          <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>{t('AgentX tạo một thư mục mới trên nhánh git riêng, từ commit hiện tại. AI làm ở đó, không đụng tới tệp bạn đang sửa. Xong việc thì gộp vào dự án gốc.')}</Typography>
          <TextField autoFocus fullWidth sx={{ mt: 2 }} label={t('Tên việc (không bắt buộc)')} placeholder={t('ví dụ: sửa trang đăng nhập')} value={branchName.name}
            onChange={(e) => setBranchName({ open: true, name: e.target.value })} onKeyDown={(e) => e.key === 'Enter' && createBranch()} />
        </DialogContent>
        <DialogActions><Button onClick={() => setBranchName({ open: false, name: '' })}>{t('Huỷ')}</Button><Button variant="contained" onClick={createBranch}>{t('Tạo và mở chat')}</Button></DialogActions>
      </Dialog>

      <Box sx={{ flex: 1, minHeight: 0, display: 'flex' }}>
        <Box sx={{ width: 250, flexShrink: 0, borderRight: 1, borderColor: 'divider', display: { xs: 'none', md: 'block' } }}>
          <FileTree pid={pid} selected={active} onOpen={(path) => openFile(path)} onAction={treeAction} onRefresh={afterDisk} marks={marks} />
        </Box>

        <Box sx={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column' }}>
          <Box sx={{ flex: 1, minHeight: 0, display: 'flex', flexDirection: 'column' }}>
            {!!tabs.length && (
              <Stack direction="row" sx={{ borderBottom: 1, borderColor: 'divider', overflowX: 'auto', flexShrink: 0, bgcolor: 'background.default' }}>
                {tabs.map((x) => {
                  const unsaved = x.draft !== x.file.content
                  return (
                    <Stack key={x.path} direction="row" spacing={0.75} onClick={() => setActive(x.path)} onAuxClick={(e) => e.button === 1 && closeTab(x.path)}
                      sx={{ alignItems: 'center', px: 1.5, py: 0.75, cursor: 'pointer', borderRight: 1, borderColor: 'divider', flexShrink: 0, bgcolor: x.path === active ? 'background.paper' : 'transparent', borderBottom: 2, borderBottomColor: x.path === active ? 'primary.main' : 'transparent' }}>
                      <Tooltip title={x.path}><Typography sx={{ fontSize: 13, color: marks[x.path] ? undefined : 'text.primary' }}>{x.path.split('/').pop()}</Typography></Tooltip>
                      {x.saving ? <CircularProgress size={10} /> : unsaved ? <Box sx={{ width: 7, height: 7, borderRadius: '50%', bgcolor: 'text.secondary' }} /> : null}
                      <Box component="span" role="button" aria-label={t('Đóng tệp')} onClick={(e) => { e.stopPropagation(); closeTab(x.path) }} sx={{ display: 'flex', color: 'text.secondary', '&:hover': { color: 'text.primary' } }}><CloseCircle size={14} color="currentColor" /></Box>
                    </Stack>
                  )
                })}
              </Stack>
            )}
            {current?.conflict && (
              <Alert severity="warning" sx={{ borderRadius: 0 }} action={<Stack direction="row" spacing={1}>
                <Button size="small" onClick={() => reload(current.path)}>{t('Tải bản trên đĩa')}</Button>
                <Button size="small" color="warning" onClick={() => save(current.path, true)}>{t('Ghi đè bằng bản của tôi')}</Button>
              </Stack>}>{t('Tệp vừa bị thay đổi ở nơi khác (có thể bởi AI) trong lúc bạn sửa.')}</Alert>
            )}
            {current?.changedOutside && !current.conflict && (
              <Alert severity="info" sx={{ borderRadius: 0 }} action={<Button size="small" onClick={() => reload(current.path)}>{t('Tải lại')}</Button>}>{t('Tệp đã đổi trên đĩa, bạn cũng đang sửa dở.')}</Alert>
            )}
            <Box sx={{ flex: 1, minHeight: 0 }}>
              {current && (current.file.binary || current.file.too_big
                ? <EmptyState title={current.file.binary ? t('Tệp nhị phân') : t('Tệp quá lớn để mở ở đây')} text={`${current.path} · ${(current.file.size / 1024).toFixed(0)} KB`} />
                : <CodeEditor key={current.path} path={current.path} lang={current.file.language} doc={current.draft} onChange={(text) => edit(current.path, text)}
                  onSave={() => save(current.path)} jumpTo={jump && jump.path === current.path ? { line: jump.line, n: jump.n } : undefined} />)}
              {!current && (
                <Stack spacing={1.5} sx={{ height: '100%', alignItems: 'center', justifyContent: 'center', color: 'text.secondary', textAlign: 'center', px: 3 }}>
                  <Code1 size={42} color="currentColor" />
                  <Typography>{t('Chọn một tệp bên trái để sửa. Tệp tự lưu khi bạn ngừng gõ (Ctrl+S để lưu ngay).')}</Typography>
                  <Typography sx={{ fontSize: 13 }}>{t('“Nhờ AI làm” mở một cuộc trò chuyện làm việc ngay trong thư mục này; mỗi lượt AI đều có mốc để hoàn tác.')}</Typography>
                </Stack>
              )}
            </Box>
          </Box>
          {termOpen && <Box sx={{ height: 280, flexShrink: 0, borderTop: 1, borderColor: 'divider' }}><TerminalPanel pid={pid} /></Box>}
        </Box>

        <Box sx={{ width: 320, flexShrink: 0, borderLeft: 1, borderColor: 'divider', display: { xs: 'none', lg: 'flex' }, flexDirection: 'column' }}>
          <Tabs value={side} onChange={(_, v) => setSide(v)} variant="fullWidth" sx={{ minHeight: 40, borderBottom: 1, borderColor: 'divider', '& .MuiTab-root': { minHeight: 40, fontSize: 13 } }}>
            <Tab value="git" label={`Git${git.data?.files?.length ? ` · ${git.data.files.length}` : ''}`} />
            <Tab value="checkpoints" label={t('Mốc')} />
            <Tab value="search" label={t('Tìm')} />
          </Tabs>
          <Box sx={{ flex: 1, overflow: 'auto' }}>
            {side === 'git' && <GitPanel pid={pid} onChanged={afterDisk} />}
            {side === 'checkpoints' && <CheckpointsPanel pid={pid} onRestored={afterDisk} />}
            {side === 'search' && <SearchPanel pid={pid} onOpen={openFile} />}
          </Box>
        </Box>
      </Box>

      <Dialog open={!!ask} onClose={() => setAsk(null)} maxWidth="xs" fullWidth>
        <DialogTitle>{ask?.action.kind === 'rename' ? t('Đổi tên / di chuyển') : ask?.action.kind === 'new-folder' ? t('Thư mục mới') : t('Tệp mới')}</DialogTitle>
        <DialogContent>
          <TextField autoFocus fullWidth sx={{ mt: 1 }} label={t('Đường dẫn trong dự án')} value={ask?.value ?? ''} onChange={(e) => ask && setAsk({ ...ask, value: e.target.value })}
            onKeyDown={(e) => e.key === 'Enter' && submitAsk()} slotProps={{ input: { startAdornment: <InputAdornment position="start">{ask?.action.kind === 'new-folder' ? <Folder2 size={16} color="currentColor" /> : <Save2 size={16} color="currentColor" />}</InputAdornment> } }} />
        </DialogContent>
        <DialogActions><Button onClick={() => setAsk(null)}>{t('Huỷ')}</Button><Button variant="contained" onClick={submitAsk}>{t('Xong')}</Button></DialogActions>
      </Dialog>
    </Box>
  )
}

function SearchPanel({ pid, onOpen }: { pid: string; onOpen: (path: string, line?: number) => void }) {
  const [q, setQ] = useState('')
  const [glob, setGlob] = useState('')
  const [sent, setSent] = useState<{ q: string; glob: string } | null>(null)
  const res = useQuery({ queryKey: ['code-search', pid, sent], queryFn: () => api.get<{ path: string; line: number; text: string }[]>(`${P(pid)}/search`, sent!), enabled: !!sent?.q })
  const groups = useMemo(() => {
    const g: Record<string, { line: number; text: string }[]> = {}
    for (const h of res.data ?? []) (g[h.path] ??= []).push(h)
    return Object.entries(g)
  }, [res.data])
  return (
    <Box sx={{ p: 1.5 }}>
      <TextField fullWidth size="small" autoFocus placeholder={t('Tìm trong dự án (Enter)')} value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && setSent({ q, glob })}
        slotProps={{ input: { startAdornment: <InputAdornment position="start"><SearchNormal1 size={16} color="currentColor" /></InputAdornment> } }} />
      <TextField fullWidth size="small" sx={{ mt: 1 }} placeholder={t('Lọc tên tệp, ví dụ *.py')} value={glob} onChange={(e) => setGlob(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && setSent({ q, glob })} />
      {res.isFetching && <CircularProgress size={16} sx={{ mt: 2 }} />}
      {res.error && <Alert severity="error" sx={{ mt: 1 }}>{(res.error as Error).message}</Alert>}
      {res.data && <Typography sx={{ fontSize: 12, color: 'text.secondary', mt: 1.5 }}>{res.data.length >= 200 ? t('Hơn 200 kết quả, hãy tìm cụ thể hơn') : t('{n} kết quả', { n: res.data.length })}</Typography>}
      {groups.map(([path, hits]) => (
        <Box key={path} sx={{ mt: 1 }}>
          <Typography noWrap sx={{ fontSize: 12.5, fontWeight: 600 }}>{path}</Typography>
          {hits.map((h) => (
            <Typography key={h.line} noWrap onClick={() => onOpen(path, h.line)} sx={{ fontSize: 12, fontFamily: 'ui-monospace, Consolas, monospace', pl: 1, py: 0.2, cursor: 'pointer', borderRadius: 1, '&:hover': { bgcolor: 'action.hover' } }}>
              <Box component="span" sx={{ color: 'text.secondary', mr: 1 }}>{h.line}</Box>{h.text}
            </Typography>
          ))}
        </Box>
      ))}
    </Box>
  )
}
