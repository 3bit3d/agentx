// Everything about one agent in a side drawer: overview (status, spend vs budget, scores), its jobs and its lessons.
import {
  Alert, Box, Button, Chip, CircularProgress, Collapse, Dialog, DialogActions, DialogContent, DialogTitle, Drawer,
  IconButton, LinearProgress, Stack, Tab, Tabs, TextField, Tooltip, Typography,
} from '@mui/material'
import { alpha } from '@mui/material/styles'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useSnackbar } from 'notistack'
import { Add, CloseCircle, Edit2, MessageText1, TaskSquare, Trash, TickCircle } from 'iconsax-react'
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../../api/client'
import type { Agent, AgentRun, Lesson } from '../../api/types'
import { fmtNumber, timeAgo, useConfirm } from '../ui'
import { AgentAvatar, STATE, StatusChip } from './AgentAvatar'
import { t } from '../../i18n'

export type DetailTab = 'overview' | 'jobs' | 'lessons'

const SOURCES: [string, string][] = [['', 'Tất cả'], ['chat', 'Chat'], ['task', 'Nhiệm vụ'], ['schedule', 'Lịch'], ['workflow', 'Quy trình'], ['team', 'Đội nhóm'], ['auto', 'Tự làm'], ['telegram', 'Telegram']]
const SOURCE_LABEL = Object.fromEntries(SOURCES.filter(([k]) => k)) as Record<string, string>
const LESSON_SOURCE: Record<Lesson['source'], [string, string]> = {
  owner: ['Bạn viết', '#4680FF'], judge: ['Từ chấm điểm', '#B36AF7'], feedback: ['Từ góp ý', '#E58A00'],
}
const PAGE = 20

const scoreColor = (s: number, min: number) => (s >= min ? '#2CA87F' : s >= min - 2 ? '#E58A00' : '#DC2626')
const duration = (r: AgentRun) => {
  if (!r.finished_at) return ''
  const s = Math.round(r.finished_at - r.started_at)
  return s < 60 ? `${s}s` : `${Math.floor(s / 60)}m${String(s % 60).padStart(2, '0')}s`
}
/** Where a run came from, as a link inside AgentX. */
const linkOf = (ref: string) => {
  const [kind, id] = ref.split(':')
  if (kind === 'chat') return `/chat/${id}`
  if (kind === 'task') return `/tasks?task=${id}`
  if (kind === 'schedule') return '/tasks?tab=schedules'
  return ''
}

function Meter({ label, used, limit, fmt }: { label: string; used: number; limit: number; fmt: (n: number) => string }) {
  const pct = limit ? Math.min(100, (used / limit) * 100) : 0
  const color = pct >= 100 ? 'error' : pct >= 80 ? 'warning' : 'primary'
  return (
    <Box sx={{ flex: 1, minWidth: 0 }}>
      <Stack direction="row" sx={{ justifyContent: 'space-between', mb: 0.5 }}>
        <Typography variant="caption">{label}</Typography>
        <Typography variant="caption" sx={{ fontWeight: 600, color: 'text.primary' }}>{fmt(used)}{limit ? ` / ${fmt(limit)}` : ''}</Typography>
      </Stack>
      <LinearProgress variant="determinate" value={limit ? pct : 0} color={color} sx={{ height: 6, borderRadius: 3, bgcolor: 'action.hover' }} />
      {!limit && <Typography variant="caption" sx={{ color: 'text.disabled' }}>{t('Không giới hạn')}</Typography>}
    </Box>
  )
}

function Tile({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <Box sx={{ flex: 1, minWidth: 110, p: 1.5, borderRadius: 2, bgcolor: 'background.default' }}>
      <Typography variant="caption">{label}</Typography>
      <Typography variant="h4">{value}</Typography>
    </Box>
  )
}

function AutoMode({ agent }: { agent: Agent }) {
  const { enqueueSnackbar } = useSnackbar()
  const q = useQuery({ queryKey: ['agent-auto', agent.slug], queryFn: () => api.get<{ running: boolean; last_run: number; next_run: number }>(`/agents/${agent.slug}/auto`), refetchInterval: 15000 })
  if (!agent.auto?.enabled) return null
  const run = async () => {
    try { await api.post(`/agents/${agent.slug}/auto/run`); enqueueSnackbar(t('{name} bắt đầu tự tìm việc', { name: agent.name }), { variant: 'info' }); q.refetch() } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) }
  }
  const d = q.data
  return (
    <Alert severity="info" action={<Button color="inherit" size="small" disabled={d?.running} onClick={run}>{d?.running ? t('Đang làm…') : t('Chạy ngay')}</Button>}>
      <b>{t('Tự làm việc')}</b> · {agent.auto.every_hours === 24 ? t('mỗi ngày') : t('mỗi {n} giờ', { n: agent.auto.every_hours })}
      {d?.last_run ? ` · ${t('lần trước {time}', { time: timeAgo(d.last_run) })}` : ''}
      {d?.next_run ? ` · ${t('lần tới {time}', { time: new Date(d.next_run * 1000).toLocaleString([], { hour: '2-digit', minute: '2-digit', day: '2-digit', month: '2-digit' }) })}` : ''}
      {agent.auto.focus && <Typography variant="caption" component="div">{t('Tập trung: {focus}', { focus: agent.auto.focus })}</Typography>}
    </Alert>
  )
}

function Overview({ agent }: { agent: Agent }) {
  const scores = useQuery({ queryKey: ['agent-runs', agent.slug, 'scores'], queryFn: () => api.get<AgentRun[]>(`/agents/${agent.slug}/scores`) })
  const st = agent.stats ?? { runs: 0 }
  const spend = agent.spend ?? { tokens_today: 0, tokens_month: 0, cost_month: 0 }
  const min = agent.judge.min_score
  return (
    <Stack spacing={2.5}>
      {agent.status && agent.status.state !== 'idle' && agent.status.detail && (
        <Alert severity={agent.status.state === 'error' || agent.status.state === 'over_budget' ? 'error' : agent.status.state === 'needs_you' ? 'warning' : 'info'}>
          <b>{t(STATE[agent.status.state].label)}:</b> {agent.status.detail}
        </Alert>
      )}
      <AutoMode agent={agent} />
      <Stack direction="row" spacing={1.5} useFlexGap sx={{ flexWrap: 'wrap' }}>
        <Tile label={t('Lượt chạy')} value={st.runs ?? 0} />
        <Tile label={t('Lỗi')} value={st.failed ?? 0} />
        <Tile label={t('Điểm trung bình')} value={st.avg_score != null ? `${st.avg_score}/10` : '—'} />
        <Tile label={t('Token tháng này')} value={fmtNumber(spend.tokens_month)} />
      </Stack>
      <Box>
        <Typography variant="h6" sx={{ mb: 1.5 }}>{t('Ngân sách')}</Typography>
        <Stack direction={{ xs: 'column', sm: 'row' }} spacing={3}>
          <Meter label={t('Token hôm nay')} used={spend.tokens_today} limit={agent.budget.daily_tokens} fmt={fmtNumber} />
          <Meter label={t('Chi phí tháng này')} used={spend.cost_month} limit={agent.budget.monthly_usd} fmt={(n) => `$${n.toFixed(2)}`} />
        </Stack>
      </Box>
      <Box>
        <Stack direction="row" sx={{ alignItems: 'baseline', justifyContent: 'space-between', mb: 1 }}>
          <Typography variant="h6">{t('Điểm các nhiệm vụ gần đây')}</Typography>
          <Typography variant="caption">{agent.judge.enabled ? t('Điểm đạt {n}/10', { n: min }) : t('Đang tắt chấm điểm')}</Typography>
        </Stack>
        {scores.data?.length ? (
          <Box sx={{ display: 'flex', alignItems: 'flex-end', gap: 0.75, height: 96, px: 1, pt: 1, borderRadius: 2, bgcolor: 'background.default', position: 'relative' }}>
            <Box sx={{ position: 'absolute', left: 0, right: 0, bottom: `calc(${(min / 10) * 88}px + 0px)`, borderTop: '1px dashed', borderColor: 'divider' }} />
            {scores.data.map((r) => (
              <Tooltip key={r.id} title={<><b>{r.score}/10</b> · {r.title}</>}>
                <Box sx={{ flex: 1, maxWidth: 22, height: `${(r.score! / 10) * 88}px`, borderRadius: '4px 4px 0 0', bgcolor: scoreColor(r.score!, min) }} />
              </Tooltip>
            ))}
          </Box>
        ) : <Typography variant="body2" color="text.secondary">{t('Chưa có nhiệm vụ nào được chấm. Giao một nhiệm vụ cho trợ lý để bắt đầu.')}</Typography>}
      </Box>
    </Stack>
  )
}

function RunRow({ r, min }: { r: AgentRun; min: number }) {
  const [open, setOpen] = useState(false)
  const navigate = useNavigate()
  const link = linkOf(r.ref)
  const dot = r.status === 'running' ? '#4680FF' : r.status === 'done' ? '#2CA87F' : '#DC2626'
  const more = !!(r.judge_note || r.error)
  return (
    <Box sx={{ py: 1.25, borderBottom: 1, borderColor: 'divider' }}>
      <Stack direction="row" spacing={1.25} sx={{ alignItems: 'center' }}>
        {r.status === 'running' ? <CircularProgress size={10} /> : <Box sx={{ width: 10, height: 10, borderRadius: '50%', bgcolor: dot, flexShrink: 0 }} />}
        <Box sx={{ flex: 1, minWidth: 0 }}>
          <Typography noWrap sx={{ fontWeight: 500, cursor: link ? 'pointer' : 'default', '&:hover': link ? { color: 'primary.main' } : undefined }}
            onClick={() => link && navigate(link)}>{r.title || t('(không tiêu đề)')}</Typography>
          <Typography variant="caption" noWrap component="div">
            {SOURCE_LABEL[r.source] ? t(SOURCE_LABEL[r.source]) : r.source} · {timeAgo(r.started_at)}{duration(r) && ` · ${duration(r)}`} · {t('{n} token', { n: fmtNumber(r.input_tokens + r.output_tokens) })}{r.cost_usd ? ` · $${r.cost_usd.toFixed(3)}` : ''}
          </Typography>
        </Box>
        {r.score != null && <Chip size="small" label={`${r.score}/10`} sx={{ bgcolor: alpha(scoreColor(r.score, min), 0.12), color: scoreColor(r.score, min), fontWeight: 700 }} />}
        {more && <Button size="small" onClick={() => setOpen(!open)} sx={{ minWidth: 0 }}>{open ? t('Ẩn') : r.status === 'failed' ? t('Lỗi') : t('Nhận xét')}</Button>}
      </Stack>
      <Collapse in={open}>
        <Typography variant="body2" sx={{ mt: 1, ml: 3, p: 1.25, borderRadius: 1.5, bgcolor: 'background.default', whiteSpace: 'pre-wrap', color: r.error && !r.judge_note ? 'error.main' : 'text.primary' }}>
          {r.judge_note || r.error}
        </Typography>
      </Collapse>
    </Box>
  )
}

function Jobs({ agent }: { agent: Agent }) {
  const [source, setSource] = useState('')
  const [limit, setLimit] = useState(PAGE)
  const runs = useQuery({
    queryKey: ['agent-runs', agent.slug, source, limit],
    queryFn: () => api.get<AgentRun[]>(`/agents/${agent.slug}/runs`, { source, limit }),
  })
  return (
    <>
      <Stack direction="row" spacing={0.75} useFlexGap sx={{ flexWrap: 'wrap', mb: 1 }}>
        {SOURCES.map(([k, l]) => <Chip key={k} label={t(l)} size="small" color={source === k ? 'primary' : 'default'} variant={source === k ? 'filled' : 'outlined'} onClick={() => { setSource(k); setLimit(PAGE) }} />)}
      </Stack>
      {runs.isLoading && <LinearProgress sx={{ my: 2 }} />}
      {runs.data?.length === 0 && <Typography color="text.secondary" sx={{ py: 4, textAlign: 'center' }}>{source ? t('Chưa có lượt chạy nào ở mục này.') : t('Chưa có lượt chạy nào.')}</Typography>}
      {runs.data?.map((r) => <RunRow key={r.id} r={r} min={agent.judge.min_score} />)}
      {runs.data && runs.data.length >= limit && <Button fullWidth sx={{ mt: 1 }} onClick={() => setLimit(limit + PAGE)}>{t('Xem thêm')}</Button>}
    </>
  )
}

function Lessons({ agent }: { agent: Agent }) {
  const qc = useQueryClient()
  const { enqueueSnackbar } = useSnackbar()
  const { confirm, dialog } = useConfirm()
  const [text, setText] = useState('')
  const [editing, setEditing] = useState<{ id: number; text: string } | null>(null)
  const key = ['agent-lessons', agent.slug]
  const lessons = useQuery({ queryKey: key, queryFn: () => api.get<Lesson[]>(`/agents/${agent.slug}/lessons`) })
  const run = async (p: Promise<Lesson[]>) => {
    try { qc.setQueryData(key, await p); return true } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }); return false }
  }
  const add = async () => { if (text.trim() && (await run(api.post(`/agents/${agent.slug}/lessons`, { text })))) setText('') }
  const save = async () => { if (editing && (await run(api.put(`/agents/${agent.slug}/lessons/${editing.id}`, { text: editing.text })))) setEditing(null) }
  const remove = async (l: Lesson) => {
    if (await confirm(t('Xoá bài học này?'), t('“{text}” sẽ không còn trong hướng dẫn của trợ lý.', { text: l.text }))) run(api.del(`/agents/${agent.slug}/lessons/${l.id}`))
  }
  const items = lessons.data ?? []
  return (
    <>
      {dialog}
      <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
        {t('Trợ lý đọc 12 bài học mới nhất trước mỗi lượt làm việc. Bài học đến từ bạn, từ điểm thấp khi chấm nhiệm vụ, và từ cảm xúc 😢 😡 bạn thả trong chat. Tệp gốc:')} <code>agents/lessons/{agent.slug}.md</code>
      </Typography>
      <Stack direction="row" spacing={1} sx={{ mb: 2 }}>
        <TextField fullWidth size="small" placeholder={t('Thêm bài học, ví dụ: Luôn ghi nguồn cho số liệu')} value={text} onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Enter') add() }} slotProps={{ htmlInput: { maxLength: 300 } }} />
        <Button variant="contained" onClick={add} disabled={!text.trim()} startIcon={<Add size={16} color="currentColor" />}>{t('Thêm')}</Button>
      </Stack>
      {items.length === 0 && !lessons.isLoading && <Typography color="text.secondary" sx={{ py: 4, textAlign: 'center' }}>{t('Chưa có bài học nào.')}</Typography>}
      {[...items].reverse().map((l) => {
        const [label, color] = LESSON_SOURCE[l.source] ?? LESSON_SOURCE.owner
        const used = l.id >= items.length - 12
        return (
          <Stack key={l.id} direction="row" spacing={1} sx={{ alignItems: 'flex-start', py: 1.25, borderBottom: 1, borderColor: 'divider', '&:hover .lesson-actions': { opacity: 1 } }}>
            <Box sx={{ flex: 1, minWidth: 0 }}>
              {editing?.id === l.id ? (
                <TextField fullWidth size="small" autoFocus multiline value={editing.text} onChange={(e) => setEditing({ ...editing, text: e.target.value })}
                  onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); save() } if (e.key === 'Escape') setEditing(null) }} />
              ) : <Typography sx={{ opacity: used ? 1 : 0.55 }}>{l.text}</Typography>}
              <Stack direction="row" spacing={1} sx={{ alignItems: 'center', mt: 0.5 }}>
                <Chip size="small" label={t(label)} sx={{ height: 20, fontSize: 11, bgcolor: alpha(color, 0.12), color }} />
                {l.date && <Typography variant="caption">{l.date}</Typography>}
                {!used && <Typography variant="caption" sx={{ color: 'text.disabled' }}>· {t('chưa nạp vào hướng dẫn (ngoài 12 bài mới nhất)')}</Typography>}
              </Stack>
            </Box>
            {editing?.id === l.id ? (
              <>
                <IconButton size="small" color="primary" onClick={save}><TickCircle size={18} color="currentColor" /></IconButton>
                <IconButton size="small" onClick={() => setEditing(null)}><CloseCircle size={18} color="currentColor" /></IconButton>
              </>
            ) : (
              <Stack direction="row" className="lesson-actions" sx={{ opacity: { xs: 1, md: 0 }, transition: '.15s' }}>
                <IconButton size="small" onClick={() => setEditing({ id: l.id, text: l.text })}><Edit2 size={16} color="currentColor" /></IconButton>
                <IconButton size="small" onClick={() => remove(l)}><Trash size={16} color="currentColor" /></IconButton>
              </Stack>
            )}
          </Stack>
        )
      })}
    </>
  )
}

function AssignDialog({ agent, onClose }: { agent: Agent; onClose: () => void }) {
  const qc = useQueryClient()
  const { enqueueSnackbar } = useSnackbar()
  const [title, setTitle] = useState('')
  const [goal, setGoal] = useState('')
  const submit = async () => {
    try {
      await api.post('/tasks', { title, goal, agent: agent.slug })
      qc.invalidateQueries({ queryKey: ['tasks'] })
      qc.invalidateQueries({ queryKey: ['agents'] })
      enqueueSnackbar(t('Đã giao việc cho {name}', { name: agent.name }), { variant: 'success' })
      onClose()
    } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) }
  }
  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="sm">
      <DialogTitle>{t('Giao việc cho {name}', { name: agent.name })}</DialogTitle>
      <DialogContent>
        <Stack spacing={2} sx={{ mt: 1 }}>
          <TextField autoFocus label={t('Việc cần làm')} value={title} onChange={(e) => setTitle(e.target.value)} slotProps={{ htmlInput: { maxLength: 200 } }} />
          <TextField multiline minRows={4} label={t('Mục tiêu, yêu cầu chi tiết')} value={goal} onChange={(e) => setGoal(e.target.value)} />
          {agent.judge.enabled && <Typography variant="caption">{agent.judge.auto_approve ? t('Xong việc, kết quả được chấm điểm. Đạt từ {n}/10 thì tự chuyển sang Xong.', { n: agent.judge.min_score }) : t('Xong việc, kết quả được chấm điểm. Đạt từ {n}/10.', { n: agent.judge.min_score })}</Typography>}
        </Stack>
      </DialogContent>
      <DialogActions sx={{ px: 3, pb: 2 }}>
        <Button color="secondary" onClick={onClose}>{t('Huỷ')}</Button>
        <Button variant="contained" disabled={!title.trim()} onClick={submit}>{t('Giao việc')}</Button>
      </DialogActions>
    </Dialog>
  )
}

export function AgentDetail({ agent, tab, onTab, onClose, onEdit }: {
  agent: Agent; tab: DetailTab; onTab: (t: DetailTab) => void; onClose: () => void; onEdit: () => void
}) {
  const navigate = useNavigate()
  const [assign, setAssign] = useState(false)
  const chat = async () => {
    navigate(`/chat?agent=${encodeURIComponent(agent.slug)}`)  // saved only once the first message is sent
  }
  return (
    <Drawer anchor="right" open onClose={onClose} slotProps={{ paper: { sx: { width: { xs: '100%', sm: 560 }, maxWidth: '100%' } } }}>
      <Box sx={{ p: 3, pb: 0 }}>
        <Stack direction="row" spacing={2} sx={{ alignItems: 'center' }}>
          <AgentAvatar agent={agent} size={60} status={agent.status} />
          <Box sx={{ flex: 1, minWidth: 0 }}>
            <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
              <Typography variant="h4" noWrap>{agent.name}</Typography>
              <StatusChip status={agent.status} />
            </Stack>
            <Typography color="text.secondary" noWrap>{agent.role || t('Trợ lý')} · {agent.model || t('Model chính')}</Typography>
          </Box>
          <IconButton onClick={onClose}><CloseCircle size={22} color="currentColor" /></IconButton>
        </Stack>
        <Stack direction="row" spacing={1} sx={{ mt: 2 }}>
          <Button variant="contained" size="small" startIcon={<MessageText1 size={16} color="currentColor" />} onClick={chat}>{t('Trò chuyện')}</Button>
          <Button variant="outlined" size="small" startIcon={<TaskSquare size={16} color="currentColor" />} onClick={() => setAssign(true)}>{t('Giao việc')}</Button>
          <Button variant="outlined" size="small" color="secondary" startIcon={<Edit2 size={16} color="currentColor" />} onClick={onEdit}>{t('Sửa')}</Button>
        </Stack>
        <Tabs value={tab} onChange={(_, v) => onTab(v)} sx={{ mt: 2, borderBottom: 1, borderColor: 'divider' }}>
          <Tab value="overview" label={t('Tổng quan')} />
          <Tab value="jobs" label={t('Công việc')} />
          <Tab value="lessons" label={t('Bài học')} />
        </Tabs>
      </Box>
      <Box sx={{ p: 3, overflowY: 'auto', flex: 1 }}>
        {tab === 'overview' && <Overview agent={agent} />}
        {tab === 'jobs' && <Jobs agent={agent} />}
        {tab === 'lessons' && <Lessons agent={agent} />}
      </Box>
      {assign && <AssignDialog agent={agent} onClose={() => setAssign(false)} />}
    </Drawer>
  )
}
