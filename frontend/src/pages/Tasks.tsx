import {
  Alert, Box, Button, Card, CardContent, Chip, Dialog, DialogActions, DialogContent, DialogTitle, Grid, IconButton, LinearProgress,
  MenuItem, Stack, Switch, Tab, Table, TableBody, TableCell, TableHead, TableRow, Tabs, TextField, Tooltip, Typography,
} from '@mui/material'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useSnackbar } from 'notistack'
import { Add, Edit2, Pause, Play, Refresh2, SearchStatus, Stop, Trash } from 'iconsax-react'
import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api } from '../api/client'
import type { Agent, Schedule, Task, TaskStatus, Watch, WatchMode } from '../api/types'
import { EmptyState, MainCard, Markdown, PageHeader, SoftChip, timeAgo, useConfirm } from '../components/ui'
import { locale, t } from '../i18n'

const COLUMNS: { id: TaskStatus; label: string; color: string }[] = [
  { id: 'backlog', label: 'Để sau', color: '#5B6B79' },
  { id: 'queued', label: 'Chờ chạy', color: '#4680FF' },
  { id: 'running', label: 'Đang chạy', color: '#E58A00' },
  { id: 'review', label: 'Chờ duyệt', color: '#3EC9D6' },
  { id: 'done', label: 'Xong', color: '#2CA87F' },
  { id: 'failed', label: 'Lỗi', color: '#DC2626' },
]
const PRIORITY_COLOR = { low: '#5B6B79', normal: '#4680FF', high: '#DC2626' }
const PRIORITY_LABEL = { low: 'Thấp', normal: 'Thường', high: 'Gấp' }

function useAgents() {
  return useQuery({ queryKey: ['agents'], queryFn: () => api.get<Agent[]>('/agents') }).data ?? []
}

function Board() {
  const qc = useQueryClient()
  const agents = useAgents()
  const { enqueueSnackbar } = useSnackbar()
  const { confirm, dialog } = useConfirm()
  const [form, setForm] = useState<{ title: string; goal: string; agent: string; priority: string; status: string } | null>(null)
  const [open, setOpen] = useState<Task | null>(null)
  const [drag, setDrag] = useState<number | null>(null)
  const { data } = useQuery({ queryKey: ['tasks'], queryFn: () => api.get<{ tasks: Task[]; paused: boolean }>('/tasks'), refetchInterval: 8000 })
  const refresh = () => { qc.invalidateQueries({ queryKey: ['tasks'] }); qc.invalidateQueries({ queryKey: ['overview'] }) }

  const create = async () => {
    if (!form?.title.trim()) return
    await api.post('/tasks', { ...form, agent: form.agent || null })
    setForm(null)
    refresh()
    enqueueSnackbar(form.status === 'queued' ? t('Đã giao việc, AgentX bắt đầu làm trong nền') : t('Đã lưu'), { variant: 'success' })
  }
  const move = async (id: number, status: TaskStatus) => {
    if (status === 'queued') await api.post(`/tasks/${id}/run`)
    else await api.patch(`/tasks/${id}`, { status })
    refresh()
  }
  const remove = async (task: Task) => {
    if (!(await confirm(t('Xoá nhiệm vụ?'), task.title))) return
    await api.del(`/tasks/${task.id}`)
    setOpen(null)
    refresh()
  }
  const pause = async () => { await api.put('/tasks/dispatcher', { paused: !data?.paused }); refresh() }

  return (
    <>
      {dialog}
      <Stack direction="row" spacing={1} sx={{ justifyContent: 'flex-end', mb: 2 }}>
        <Button variant="outlined" color={data?.paused ? 'warning' : 'secondary'} startIcon={data?.paused ? <Play size={16} color="currentColor" /> : <Pause size={16} color="currentColor" />} onClick={pause}>
          {data?.paused ? t('Tiếp tục AI') : t('Tạm dừng AI')}
        </Button>
        <Button variant="contained" startIcon={<Add size={18} color="currentColor" />} onClick={() => setForm({ title: '', goal: '', agent: '', priority: 'normal', status: 'queued' })}>{t('Giao việc')}</Button>
      </Stack>
      {data?.paused && <Alert severity="warning" sx={{ mb: 2 }}>{t('AI đang tạm dừng: việc mới sẽ nằm ở cột Chờ chạy.')}</Alert>}
      <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', md: 'repeat(3, 1fr)', xl: 'repeat(6, 1fr)' }, gap: 2 }}>
        {COLUMNS.map((col) => {
          const items = (data?.tasks ?? []).filter((t) => t.status === col.id)
          return (
            <Box key={col.id} onDragOver={(e) => e.preventDefault()} onDrop={() => { if (drag !== null) move(drag, col.id); setDrag(null) }}
              sx={{ bgcolor: (t) => (t.palette.mode === 'dark' ? '#1B1F26' : '#F0F2F5'), borderRadius: 3, p: 1.5, minHeight: { xs: 120, md: 300 } }}>
              <Stack direction="row" spacing={1} sx={{ alignItems: 'center', mb: 1.5, px: 0.5 }}>
                <Box sx={{ width: 8, height: 8, borderRadius: '50%', bgcolor: col.color }} />
                <Typography variant="h6" sx={{ flex: 1 }}>{t(col.label)}</Typography>
                <SoftChip label={items.length} color={col.color} />
              </Stack>
              <Stack spacing={1.25}>
                {items.map((task) => (
                  <Card key={task.id} draggable onDragStart={() => setDrag(task.id)} onClick={() => setOpen(task)} sx={{ cursor: 'pointer', '&:hover': { borderColor: 'primary.main' } }}>
                    <CardContent sx={{ p: 1.75, '&:last-child': { pb: 1.75 } }}>
                      <Typography variant="h6" sx={{ mb: 0.75 }}>{task.title}</Typography>
                      {task.status === 'running' && <LinearProgress sx={{ mb: 1 }} />}
                      <Stack direction="row" spacing={0.75} sx={{ alignItems: 'center' }}>
                        <SoftChip label={t(PRIORITY_LABEL[task.priority])} color={PRIORITY_COLOR[task.priority]} />
                        {task.agent && <Chip size="small" label={task.agent} />}
                        <Box sx={{ flex: 1 }} />
                        <Typography variant="caption">#{task.id}</Typography>
                      </Stack>
                    </CardContent>
                  </Card>
                ))}
              </Stack>
            </Box>
          )
        })}
      </Box>

      <Dialog open={!!form} onClose={() => setForm(null)} fullWidth maxWidth="sm">
        <DialogTitle>{t('Giao việc cho AgentX')}</DialogTitle>
        {form && (
          <DialogContent>
            <Stack spacing={2} sx={{ mt: 1 }}>
              <TextField label={t('Tiêu đề')} autoFocus value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} />
              <TextField label={t('Mục tiêu chi tiết')} multiline minRows={4} value={form.goal} onChange={(e) => setForm({ ...form, goal: e.target.value })} placeholder={t('Ví dụ: tổng hợp doanh số tuần, tìm hàng bán chậm, viết 3 caption đẩy hàng')} />
              <Stack direction="row" spacing={2}>
                <TextField select fullWidth label={t('Trợ lý')} value={form.agent} onChange={(e) => setForm({ ...form, agent: e.target.value })}>
                  <MenuItem value="">AgentX</MenuItem>{agents.map((a) => <MenuItem key={a.slug} value={a.slug}>{a.name}</MenuItem>)}
                </TextField>
                <TextField select fullWidth label={t('Ưu tiên')} value={form.priority} onChange={(e) => setForm({ ...form, priority: e.target.value })}>
                  {Object.entries(PRIORITY_LABEL).map(([k, v]) => <MenuItem key={k} value={k}>{t(v)}</MenuItem>)}
                </TextField>
                <TextField select fullWidth label={t('Khi nào')} value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value })}>
                  <MenuItem value="queued">{t('Làm ngay')}</MenuItem><MenuItem value="backlog">{t('Để sau')}</MenuItem>
                </TextField>
              </Stack>
            </Stack>
          </DialogContent>
        )}
        <DialogActions sx={{ px: 3, pb: 2 }}><Button color="secondary" onClick={() => setForm(null)}>{t('Huỷ')}</Button><Button variant="contained" onClick={create}>{t('Giao việc')}</Button></DialogActions>
      </Dialog>

      <Dialog open={!!open} onClose={() => setOpen(null)} fullWidth maxWidth="md">
        {open && (() => {
          const task = data?.tasks.find((x) => x.id === open.id) ?? open
          const col = COLUMNS.find((c) => c.id === task.status)!
          return (
            <>
              <DialogTitle><Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}><span>#{task.id} {task.title}</span><SoftChip label={t(col.label)} color={col.color} /></Stack></DialogTitle>
              <DialogContent>
                <Typography variant="overline">{t('Mục tiêu')}</Typography>
                <Typography sx={{ whiteSpace: 'pre-wrap', mb: 2 }}>{task.goal}</Typography>
                {task.result && <><Typography variant="overline">{t('Kết quả')}</Typography><Box sx={{ p: 2, bgcolor: 'background.default', borderRadius: 2, mb: 2 }}><Markdown>{task.result}</Markdown></Box></>}
                {task.error && <Alert severity="error">{task.error}</Alert>}
                <Typography variant="caption">{task.finished_at ? t('Tạo {created} · xong {finished}', { created: timeAgo(task.created_at), finished: timeAgo(task.finished_at) }) : t('Tạo {created}', { created: timeAgo(task.created_at) })}</Typography>
              </DialogContent>
              <DialogActions sx={{ px: 3, pb: 2 }}>
                <Button color="error" startIcon={<Trash size={16} color="currentColor" />} onClick={() => remove(task)}>{t('Xoá')}</Button>
                <Box sx={{ flex: 1 }} />
                {task.status === 'running' && <Button startIcon={<Stop size={16} color="currentColor" />} onClick={async () => { await api.post(`/tasks/${task.id}/cancel`); refresh() }}>{t('Dừng')}</Button>}
                {['failed', 'review', 'backlog', 'done'].includes(task.status) && <Button startIcon={<Refresh2 size={16} color="currentColor" />} onClick={() => move(task.id, 'queued')}>{task.status === 'backlog' ? t('Chạy') : t('Chạy lại')}</Button>}
                {task.status === 'review' && <Button variant="contained" color="success" onClick={() => { move(task.id, 'done'); setOpen(null) }}>{t('Duyệt xong')}</Button>}
              </DialogActions>
            </>
          )
        })()}
      </Dialog>
    </>
  )
}

const PRESETS = [['@daily', 'Mỗi ngày 8:00'], ['@weekdays', 'Ngày thường 8:00'], ['@weekly', 'Thứ hai 8:00'], ['@hourly', 'Mỗi giờ'], ['*/30 * * * *', 'Mỗi 30 phút']]

type ScheduleForm = { id?: number; name: string; cron: string; prompt: string; agent: string; enabled: boolean; kind: 'agent' | 'notify'; once: boolean; at: string }

/** A timestamp as the value a datetime-local input wants (local time, minutes). */
function toLocalInput(ts: number): string {
  const d = new Date(ts * 1000)
  const p = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`
}

function scheduleBody(f: ScheduleForm) {
  const base = { name: f.name || f.prompt.slice(0, 60), prompt: f.prompt, agent: f.kind === 'agent' ? f.agent || null : null, enabled: f.enabled, kind: f.kind }
  return f.once ? { ...base, at: f.at } : { ...base, cron: f.cron }
}

function Schedules() {
  const qc = useQueryClient()
  const agents = useAgents()
  const { enqueueSnackbar } = useSnackbar()
  const { confirm, dialog } = useConfirm()
  const [form, setForm] = useState<ScheduleForm | null>(null)
  const [preview, setPreview] = useState<{ valid: boolean; human?: string; next?: string[]; error?: string } | null>(null)
  const list = useQuery({ queryKey: ['schedules'], queryFn: () => api.get<Schedule[]>('/schedules') })
  useEffect(() => {
    if (!form?.cron || form.once) { setPreview(null); return }
    const h = setTimeout(() => api.get<typeof preview>('/schedules/preview', { expr: form.cron }).then(setPreview), 250)
    return () => clearTimeout(h)
  }, [form?.cron, form?.once])

  const save = async () => {
    if (!form) return
    try {
      const body = scheduleBody(form)
      if (form.id) await api.put(`/schedules/${form.id}`, body)
      else await api.post('/schedules', body)
      setForm(null)
      qc.invalidateQueries({ queryKey: ['schedules'] })
    } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) }
  }
  const formOf = (s: Schedule): ScheduleForm => ({ id: s.id, name: s.name, cron: s.once ? '@daily' : s.cron, prompt: s.prompt, agent: s.agent ?? '', enabled: s.enabled, kind: s.kind ?? 'agent', once: !!s.once, at: s.once && s.next_run_at ? toLocalInput(s.next_run_at) : '' })
  const toggle = async (s: Schedule) => {
    try {
      await api.put(`/schedules/${s.id}`, scheduleBody({ ...formOf(s), enabled: !s.enabled }))
    } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) }
    qc.invalidateQueries({ queryKey: ['schedules'] })
  }
  const blank = (kind: 'agent' | 'notify'): ScheduleForm => ({ name: '', cron: '@daily', prompt: '', agent: '', enabled: true, kind, once: kind === 'notify', at: toLocalInput(Date.now() / 1000 + 3600) })
  const runNow = async (s: Schedule) => { await api.post(`/schedules/${s.id}/run`); enqueueSnackbar(t('Đang chạy “{name}”', { name: s.name }), { variant: 'info' }) }
  const remove = async (s: Schedule) => {
    if (!(await confirm(t('Xoá việc định kỳ?'), s.name))) return
    await api.del(`/schedules/${s.id}`)
    qc.invalidateQueries({ queryKey: ['schedules'] })
  }

  return (
    <>
      {dialog}
      <Stack direction="row" spacing={1} sx={{ justifyContent: 'flex-end', mb: 2 }}>
        <Button variant="outlined" onClick={() => setForm(blank('notify'))}>{t('Lời nhắc mới')}</Button>
        <Button variant="contained" startIcon={<Add size={18} color="currentColor" />} onClick={() => setForm(blank('agent'))}>{t('Việc định kỳ mới')}</Button>
      </Stack>
      <MainCard content={false}>
        {list.data?.length === 0 ? <EmptyState title={t('Chưa có việc định kỳ')} text={t('Ví dụ: “mỗi ngày 8h tóm tắt việc hôm nay”. Có thể tạo ngay trong chat.')} /> : (
          <Table>
            <TableHead><TableRow><TableCell>{t('Tên')}</TableCell><TableCell>{t('Lịch')}</TableCell><TableCell>{t('Lần tới')}</TableCell><TableCell>{t('Lần gần nhất')}</TableCell><TableCell>{t('Bật')}</TableCell><TableCell align="right" /></TableRow></TableHead>
            <TableBody>
              {(list.data ?? []).map((s) => (
                <TableRow key={s.id} hover>
                  <TableCell><Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}><Typography variant="h6">{s.name}</Typography>{s.kind === 'notify' && <SoftChip label={t('Nhắc')} color="#E58A00" />}</Stack><Typography variant="caption" noWrap sx={{ display: 'block', maxWidth: 360 }}>{s.prompt}</Typography></TableCell>
                  <TableCell>{s.once ? <Typography>{t('Một lần')}</Typography> : <><Typography>{s.human}</Typography><Typography variant="caption" sx={{ fontFamily: 'monospace' }}>{s.cron}</Typography></>}</TableCell>
                  <TableCell>{s.enabled && s.next_run_at ? new Date(s.next_run_at * 1000).toLocaleString(locale()) : '—'}</TableCell>
                  <TableCell>{s.last_run_at ? <><Typography>{timeAgo(s.last_run_at)}</Typography>{s.last_status.startsWith('skipped') ? <Tooltip title={s.last_status.replace(/^skipped:\s*/, '')}><span><SoftChip label={t('Bỏ lượt lỡ')} color="#5B6B79" /></span></Tooltip>
                    : <SoftChip label={s.last_status.startsWith('ok') ? 'OK' : s.last_status.slice(0, 30)} color={s.last_status.startsWith('ok') ? '#2CA87F' : s.last_status === 'running' ? '#E58A00' : '#DC2626'} />}</> : '—'}</TableCell>
                  <TableCell><Switch checked={s.enabled} onChange={() => toggle(s)} /></TableCell>
                  <TableCell align="right" sx={{ whiteSpace: 'nowrap' }}>
                    <Tooltip title={t('Chạy ngay')}><IconButton onClick={() => runNow(s)}><Play size={16} color="currentColor" /></IconButton></Tooltip>
                    <IconButton onClick={() => setForm(formOf(s))}><Edit2 size={16} color="currentColor" /></IconButton>
                    <IconButton onClick={() => remove(s)}><Trash size={16} color="currentColor" /></IconButton>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </MainCard>
      <Alert severity="info" sx={{ mt: 2 }}>{t('Việc định kỳ tự tạm dừng sau 3 lần lỗi liên tiếp và báo cho bạn lý do.')}</Alert>

      <Dialog open={!!form} onClose={() => setForm(null)} fullWidth maxWidth="sm">
        <DialogTitle>{form?.kind === 'notify' ? (form.id ? t('Sửa lời nhắc') : t('Lời nhắc mới')) : form?.id ? t('Sửa việc định kỳ') : t('Việc định kỳ mới')}</DialogTitle>
        {form && (
          <DialogContent>
            <Stack spacing={2} sx={{ mt: 1 }}>
              <TextField select label={t('Loại')} value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value as 'agent' | 'notify' })}
                helperText={form.kind === 'notify' ? t('Gửi nguyên văn lời nhắc vào hộp thông báo và Telegram, không chạy AI.') : t('AI làm việc này và gửi kết quả cho bạn.')}>
                <MenuItem value="notify">{t('Chỉ nhắc tôi')}</MenuItem><MenuItem value="agent">{t('Giao việc cho AI')}</MenuItem>
              </TextField>
              <TextField label={form.kind === 'notify' ? t('Nhắc gì') : t('Việc cần làm mỗi lần')} multiline minRows={form.kind === 'notify' ? 2 : 4} value={form.prompt} onChange={(e) => setForm({ ...form, prompt: e.target.value })} autoFocus />
              <TextField label={t('Tên')} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder={form.kind === 'notify' ? t('Để trống thì lấy theo nội dung') : ''} />
              <Stack direction="row" spacing={1}>
                <Chip label={t('Một lần')} onClick={() => setForm({ ...form, once: true, at: form.at || toLocalInput(Date.now() / 1000 + 3600) })} color={form.once ? 'primary' : 'default'} />
                <Chip label={t('Lặp lại')} onClick={() => setForm({ ...form, once: false })} color={!form.once ? 'primary' : 'default'} />
              </Stack>
              {form.once ? (
                <TextField type="datetime-local" label={t('Lúc')} value={form.at} onChange={(e) => setForm({ ...form, at: e.target.value })} slotProps={{ inputLabel: { shrink: true } }} />
              ) : (
                <>
                  <Stack direction="row" spacing={1} useFlexGap sx={{ flexWrap: 'wrap' }}>{PRESETS.map(([v, l]) => <Chip key={v} label={t(l)} onClick={() => setForm({ ...form, cron: v })} color={form.cron === v ? 'primary' : 'default'} />)}</Stack>
                  <TextField label={t('Lịch (cron 5 trường: phút giờ ngày tháng thứ)')} value={form.cron} onChange={(e) => setForm({ ...form, cron: e.target.value })}
                    error={preview?.valid === false} helperText={preview ? (preview.valid ? t('{human} · lần tới: {next}', { human: preview.human ?? '', next: preview.next?.map((n) => n.replace('T', ' ')).join(', ') ?? '' }) : preview.error) : ' '} />
                </>
              )}
              {form.kind === 'agent' && (
                <TextField select label={t('Trợ lý')} value={form.agent} onChange={(e) => setForm({ ...form, agent: e.target.value })}>
                  <MenuItem value="">AgentX</MenuItem>{agents.map((a) => <MenuItem key={a.slug} value={a.slug}>{a.name}</MenuItem>)}
                </TextField>
              )}
            </Stack>
          </DialogContent>
        )}
        <DialogActions sx={{ px: 3, pb: 2 }}><Button color="secondary" onClick={() => setForm(null)}>{t('Huỷ')}</Button><Button variant="contained" onClick={save} disabled={!form?.prompt.trim() || (form.once ? !form.at : preview?.valid === false)}>{t('Lưu')}</Button></DialogActions>
      </Dialog>
    </>
  )
}

const MODE_LABEL: Record<WatchMode, string> = { change: 'Khi trang thay đổi', contains: 'Khi xuất hiện cụm từ', below: 'Khi giá xuống dưới' }
const INTERVALS = [[15, '15 phút'], [60, '1 giờ'], [180, '3 giờ'], [720, '12 giờ'], [1440, '1 ngày']] as const

type WatchForm = { id?: number; name: string; url: string; mode: WatchMode; target: string; interval_min: number }

function Watches() {
  const qc = useQueryClient()
  const { enqueueSnackbar } = useSnackbar()
  const { confirm, dialog } = useConfirm()
  const [form, setForm] = useState<WatchForm | null>(null)
  const [busy, setBusy] = useState<number | 'save' | null>(null)
  const list = useQuery({ queryKey: ['watches'], queryFn: () => api.get<Watch[]>('/watches') })
  const refresh = () => qc.invalidateQueries({ queryKey: ['watches'] })

  const save = async () => {
    if (!form) return
    setBusy('save')
    try {
      const { id, ...body } = form
      if (id) await api.patch(`/watches/${id}`, body)
      else await api.post('/watches', body)
      setForm(null)
      refresh()
    } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) } finally { setBusy(null) }
  }
  const check = async (w: Watch) => {
    setBusy(w.id)
    try {
      const r = await api.post<{ status: string; error?: string }>(`/watches/${w.id}/check`)
      enqueueSnackbar(r.error ? t('Lỗi: {e}', { e: r.error }) : r.status, { variant: r.error ? 'error' : 'info' })
    } finally { setBusy(null); refresh() }
  }
  const toggle = async (w: Watch) => { await api.patch(`/watches/${w.id}`, { enabled: !w.enabled }); refresh() }
  const remove = async (w: Watch) => {
    if (!(await confirm(t('Bỏ theo dõi trang này?'), w.name))) return
    await api.del(`/watches/${w.id}`)
    refresh()
  }
  const describe = (w: Watch) => w.mode === 'change' ? t(MODE_LABEL.change) : `${t(MODE_LABEL[w.mode])}: ${w.target}`
  const every = (m: number) => { const hit = INTERVALS.find(([v]) => v === m); return hit ? t('Mỗi {x}', { x: t(hit[1]) }) : t('Mỗi {n} phút', { n: m }) }

  return (
    <>
      {dialog}
      <Stack direction="row" sx={{ justifyContent: 'flex-end', mb: 2 }}>
        <Button variant="contained" startIcon={<Add size={18} color="currentColor" />} onClick={() => setForm({ name: '', url: '', mode: 'change', target: '', interval_min: 60 })}>{t('Theo dõi trang mới')}</Button>
      </Stack>
      <MainCard content={false}>
        {list.data?.length === 0 ? <EmptyState icon={<SearchStatus size={28} color="currentColor" />} title={t('Chưa theo dõi trang nào')} text={t('Ví dụ: báo khi giá sản phẩm xuống dưới 1 triệu, khi trang tuyển dụng có “Python”, hoặc khi thông báo của trường đổi.')} /> : (
          <Table>
            <TableHead><TableRow><TableCell>{t('Trang')}</TableCell><TableCell>{t('Báo khi')}</TableCell><TableCell>{t('Lần kiểm tra gần nhất')}</TableCell><TableCell>{t('Bật')}</TableCell><TableCell align="right" /></TableRow></TableHead>
            <TableBody>
              {(list.data ?? []).map((w) => (
                <TableRow key={w.id} hover>
                  <TableCell sx={{ maxWidth: 320 }}>
                    <Typography variant="h6" noWrap>{w.name}</Typography>
                    <Typography variant="caption" component="a" href={w.url} target="_blank" rel="noreferrer noopener" noWrap sx={{ display: 'block', color: 'text.secondary' }}>{w.url}</Typography>
                  </TableCell>
                  <TableCell><Typography>{describe(w)}</Typography><Typography variant="caption">{every(w.interval_min)}</Typography></TableCell>
                  <TableCell>
                    {w.last_checked_at ? <Typography>{timeAgo(w.last_checked_at)}</Typography> : '—'}
                    {w.last_status && <SoftChip label={t(w.last_status).slice(0, 48)} color={w.fails ? '#DC2626' : w.matched || w.last_status === 'Có thay đổi' ? '#2CA87F' : '#5B6B79'} />}
                    {w.last_change_at && <Typography variant="caption" sx={{ display: 'block' }}>{t('Lần báo gần nhất: {x}', { x: timeAgo(w.last_change_at) })}</Typography>}
                  </TableCell>
                  <TableCell><Switch checked={w.enabled} onChange={() => toggle(w)} /></TableCell>
                  <TableCell align="right" sx={{ whiteSpace: 'nowrap' }}>
                    <Tooltip title={t('Kiểm tra ngay')}><span><IconButton disabled={busy === w.id} onClick={() => check(w)}><Refresh2 size={16} color="currentColor" /></IconButton></span></Tooltip>
                    <IconButton onClick={() => setForm({ id: w.id, name: w.name, url: w.url, mode: w.mode, target: w.target, interval_min: w.interval_min })}><Edit2 size={16} color="currentColor" /></IconButton>
                    <IconButton onClick={() => remove(w)}><Trash size={16} color="currentColor" /></IconButton>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </MainCard>
      <Alert severity="info" sx={{ mt: 2 }}>{t('AgentX tải trang như một trình duyệt đơn giản (không chạy JavaScript), nên trang cần đăng nhập hoặc tải nội dung bằng script sẽ không đọc được. Tin báo về hộp thông báo và Telegram. Lỗi 5 lần liền thì tự tạm dừng.')}</Alert>

      <Dialog open={!!form} onClose={() => setForm(null)} fullWidth maxWidth="sm">
        <DialogTitle>{form?.id ? t('Sửa theo dõi') : t('Theo dõi trang mới')}</DialogTitle>
        {form && (
          <DialogContent>
            <Stack spacing={2} sx={{ mt: 1 }}>
              <TextField label={t('Địa chỉ trang')} value={form.url} onChange={(e) => setForm({ ...form, url: e.target.value })} placeholder="https://" autoFocus />
              <TextField label={t('Tên')} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder={t('Để trống thì lấy tên miền')} />
              <TextField select label={t('Báo khi')} value={form.mode} onChange={(e) => setForm({ ...form, mode: e.target.value as WatchMode, target: '' })}>
                {(Object.keys(MODE_LABEL) as WatchMode[]).map((m) => <MenuItem key={m} value={m}>{t(MODE_LABEL[m])}</MenuItem>)}
              </TextField>
              {form.mode !== 'change' && (
                <TextField label={form.mode === 'contains' ? t('Cụm từ cần chờ') : t('Mức giá')} value={form.target} onChange={(e) => setForm({ ...form, target: e.target.value })}
                  placeholder={form.mode === 'contains' ? t('ví dụ: còn hàng') : '1.000.000'} />
              )}
              <TextField select label={t('Kiểm tra')} value={form.interval_min} onChange={(e) => setForm({ ...form, interval_min: Number(e.target.value) })}>
                {INTERVALS.map(([v, l]) => <MenuItem key={v} value={v}>{t('Mỗi {x}', { x: t(l) })}</MenuItem>)}
                {!INTERVALS.some(([v]) => v === form.interval_min) && <MenuItem value={form.interval_min}>{t('Mỗi {n} phút', { n: form.interval_min })}</MenuItem>}
              </TextField>
            </Stack>
          </DialogContent>
        )}
        {busy === 'save' && <LinearProgress />}
        <DialogActions sx={{ px: 3, pb: 2 }}><Button color="secondary" onClick={() => setForm(null)}>{t('Huỷ')}</Button><Button variant="contained" onClick={save} disabled={busy === 'save' || !form?.url.trim() || (form.mode !== 'change' && !form.target.trim())}>{t('Lưu')}</Button></DialogActions>
      </Dialog>
    </>
  )
}

const TABS = ['', 'schedules', 'watches']

export default function Tasks() {
  const [params, setParams] = useSearchParams()
  const tab = Math.max(0, TABS.indexOf(params.get('tab') ?? ''))
  return (
    <>
      <PageHeader title={t('Nhiệm vụ & Lịch')} crumbs={[t('Công việc')]} subtitle={t('Giao mục tiêu bằng lời: AgentX tự làm trong nền, kết quả về hộp thông báo.')} />
      <Tabs value={tab} onChange={(_, v) => setParams(v ? { tab: TABS[v] } : {})} sx={{ mb: 3, borderBottom: 1, borderColor: 'divider' }}>
        <Tab label={t('Bảng Kanban')} /><Tab label={t('Lịch & lời nhắc')} /><Tab label={t('Theo dõi trang')} />
      </Tabs>
      <Grid container><Grid size={12}>{tab === 0 ? <Board /> : tab === 1 ? <Schedules /> : <Watches />}</Grid></Grid>
    </>
  )
}
