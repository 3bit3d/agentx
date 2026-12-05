// One job of a team: the plan as a list of steps with who does it, status, the lead's score and notes,
// the output of each step and the final result. The buttons follow the job's status.
import {
  Alert, Box, Button, Chip, Collapse, Dialog, DialogActions, DialogContent, DialogTitle, Divider, Drawer, IconButton,
  LinearProgress, MenuItem, Paper, Stack, TextField, Tooltip, Typography,
} from '@mui/material'
import { alpha } from '@mui/material/styles'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useSnackbar } from 'notistack'
import { Add, ArrowDown2, ArrowUp2, CloseCircle, Copy, Edit2, Refresh, Trash } from 'iconsax-react'
import { useState } from 'react'
import { api } from '../../api/client'
import type { Agent, Team, TeamRun, TeamRunStatus, TeamStep, TeamStepStatus } from '../../api/types'
import { AgentAvatar } from '../agents/AgentAvatar'
import { Markdown, timeAgo, useConfirm } from '../ui'
import { t } from '../../i18n'

export const RUN_STATUS: Record<TeamRunStatus, { label: string; color: string }> = {
  planning: { label: 'Đang lập kế hoạch', color: '#4680FF' },
  approval: { label: 'Chờ duyệt kế hoạch', color: '#E58A00' },
  running: { label: 'Đang làm', color: '#4680FF' },
  review: { label: 'Chờ bạn duyệt', color: '#E58A00' },
  done: { label: 'Xong', color: '#2CA87F' },
  failed: { label: 'Lỗi', color: '#DC2626' },
  cancelled: { label: 'Đã dừng', color: '#5B6B79' },
  interrupted: { label: 'Bị ngắt', color: '#E58A00' },
}
const STEP_STATUS: Record<TeamStepStatus, { label: string; color: string }> = {
  pending: { label: 'Chờ', color: '#8996A4' },
  running: { label: 'Đang làm', color: '#4680FF' },
  done: { label: 'Đạt', color: '#2CA87F' },
  weak: { label: 'Chưa đạt', color: '#E58A00' },
  failed: { label: 'Lỗi', color: '#DC2626' },
  skipped: { label: 'Bỏ qua', color: '#8996A4' },
}
export const ACTIVE: TeamRunStatus[] = ['planning', 'running']

export function StatusPill({ status, map }: { status: string; map: Record<string, { label: string; color: string }> }) {
  const s = map[status] ?? { label: status, color: '#8996A4' }
  return <Chip size="small" label={t(s.label)} sx={{ bgcolor: alpha(s.color, 0.12), color: s.color, fontWeight: 600 }} />
}

function StepCard({ step, agent, canRedo, onRedo }: { step: TeamStep; agent?: Agent; canRedo: boolean; onRedo: () => void }) {
  const [open, setOpen] = useState(step.status === 'running' || step.status === 'failed' || step.status === 'weak')
  const s = STEP_STATUS[step.status]
  return (
    <Paper variant="outlined" sx={{ borderRadius: 2.5, borderLeft: 3, borderLeftColor: s.color, overflow: 'hidden' }}>
      <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center', px: 1.75, py: 1.25, cursor: 'pointer' }} onClick={() => setOpen(!open)}>
        {agent ? <AgentAvatar agent={agent} size={32} /> : <Box sx={{ width: 32 }} />}
        <Box sx={{ flex: 1, minWidth: 0 }}>
          <Typography variant="subtitle1" noWrap>{t('Bước {n}', { n: step.idx })} · {step.title}</Typography>
          <Typography variant="caption" noWrap component="div">
            {agent?.name ?? step.agent}
            {step.after.length > 0 && ` · ${t('sau bước {list}', { list: step.after.join(', ') })}`}
            {step.attempts > 1 && ` · ${t('làm {n} lần', { n: step.attempts })}`}
          </Typography>
        </Box>
        {step.score !== null && <Chip size="small" variant="outlined" label={`${step.score}/10`} />}
        <StatusPill status={step.status} map={STEP_STATUS} />
        {open ? <ArrowUp2 size={16} color="currentColor" /> : <ArrowDown2 size={16} color="currentColor" />}
      </Stack>
      {step.status === 'running' && <LinearProgress sx={{ height: 2, borderRadius: 0 }} />}
      <Collapse in={open} unmountOnExit>
        <Divider />
        <Box sx={{ px: 2, py: 1.5 }}>
          <Typography variant="overline">{t('Việc được giao')}</Typography>
          <Typography sx={{ whiteSpace: 'pre-wrap', mb: 1.5 }}>{step.instructions}</Typography>
          {step.review_note && <Alert severity={step.status === 'weak' ? 'warning' : 'success'} sx={{ mb: 1.5 }}>
            <b>{t('Trưởng nhóm chấm {n}/10', { n: step.score ?? '?' })}:</b> {step.review_note}</Alert>}
          {step.error && <Alert severity="error" sx={{ mb: 1.5, whiteSpace: 'pre-wrap' }}>{step.error}</Alert>}
          {step.output && (
            <>
              <Typography variant="overline">{t('Kết quả của bước')}</Typography>
              <Box sx={{ maxHeight: 360, overflow: 'auto', bgcolor: 'action.hover', borderRadius: 2, px: 1.5, py: 0.5 }}><Markdown>{step.output}</Markdown></Box>
            </>
          )}
          {canRedo && <Button size="small" startIcon={<Refresh size={16} color="currentColor" />} sx={{ mt: 1.5 }} onClick={onRedo}>{t('Yêu cầu làm lại bước này')}</Button>}
        </Box>
      </Collapse>
    </Paper>
  )
}

/** Edit the lead's plan before approving it. */
function PlanEditor({ steps, team, agents, onCancel, onApprove }: {
  steps: TeamStep[]; team?: Team; agents: Agent[]; onCancel: () => void; onApprove: (s: Pick<TeamStep, 'title' | 'agent' | 'instructions' | 'after'>[]) => void
}) {
  const [plan, setPlan] = useState(steps.map(({ title, agent, instructions, after }) => ({ title, agent, instructions, after })))
  const members = (team?.members ?? []).map((m) => m.agent)
  const names = new Map(agents.map((a) => [a.slug, a.name]))
  const set = (i: number, patch: Partial<(typeof plan)[0]>) => setPlan(plan.map((p, k) => (k === i ? { ...p, ...patch } : p)))
  const remove = (i: number) => setPlan(plan.filter((_, k) => k !== i).map((p) => ({
    ...p, after: p.after.filter((a) => a !== i + 1).map((a) => (a > i + 1 ? a - 1 : a)),
  })))
  return (
    <Stack spacing={1.5}>
      {plan.map((p, i) => (
        <Paper key={i} variant="outlined" sx={{ p: 1.5, borderRadius: 2.5 }}>
          <Stack direction="row" spacing={1} sx={{ alignItems: 'center', mb: 1 }}>
            <Typography variant="subtitle1" sx={{ flexShrink: 0 }}>{t('Bước {n}', { n: i + 1 })}</Typography>
            <TextField size="small" fullWidth value={p.title} onChange={(e) => set(i, { title: e.target.value })} placeholder={t('Tên bước')} />
            <TextField size="small" select value={p.agent} onChange={(e) => set(i, { agent: e.target.value })} sx={{ minWidth: 150 }}>
              {members.map((m) => <MenuItem key={m} value={m}>{names.get(m) ?? m}</MenuItem>)}
            </TextField>
            <IconButton size="small" aria-label={t('Xoá')} disabled={plan.length === 1} onClick={() => remove(i)}><Trash size={16} color="currentColor" /></IconButton>
          </Stack>
          <TextField size="small" fullWidth multiline minRows={2} value={p.instructions} onChange={(e) => set(i, { instructions: e.target.value })} placeholder={t('Việc cần làm')} />
          {i > 0 && (
            <Stack direction="row" spacing={0.5} useFlexGap sx={{ mt: 1, alignItems: 'center', flexWrap: 'wrap' }}>
              <Typography variant="caption" sx={{ mr: 0.5 }}>{t('Chờ kết quả của:')}</Typography>
              {plan.slice(0, i).map((_, k) => {
                const on = p.after.includes(k + 1)
                return <Chip key={k} size="small" label={t('Bước {n}', { n: k + 1 })} color={on ? 'primary' : 'default'} variant={on ? 'filled' : 'outlined'}
                  onClick={() => set(i, { after: on ? p.after.filter((a) => a !== k + 1) : [...p.after, k + 1].sort((a, b) => a - b) })} />
              })}
            </Stack>
          )}
        </Paper>
      ))}
      <Stack direction="row" spacing={1}>
        <Button size="small" startIcon={<Add size={16} color="currentColor" />} disabled={plan.length >= (team?.max_steps ?? 10)}
          onClick={() => setPlan([...plan, { title: '', agent: team?.lead ?? members[0], instructions: '', after: [] }])}>{t('Thêm bước')}</Button>
        <Box sx={{ flex: 1 }} />
        <Button size="small" color="secondary" onClick={onCancel}>{t('Huỷ')}</Button>
        <Button size="small" variant="contained" disabled={plan.some((p) => !p.instructions.trim())} onClick={() => onApprove(plan)}>{t('Duyệt kế hoạch đã sửa')}</Button>
      </Stack>
    </Stack>
  )
}

export function RunView({ id, teams, agents, onClose }: { id: number; teams: Team[]; agents: Agent[]; onClose: () => void }) {
  const qc = useQueryClient()
  const { enqueueSnackbar } = useSnackbar()
  const { confirm, dialog } = useConfirm()
  const [editing, setEditing] = useState(false)
  const [redo, setRedo] = useState<TeamStep | null>(null)
  const [note, setNote] = useState('')
  const [showGoal, setShowGoal] = useState(false)
  const q = useQuery({
    queryKey: ['team-run', id], queryFn: () => api.get<TeamRun>(`/teams/runs/${id}`),
    refetchInterval: (query) => (ACTIVE.includes(query.state.data?.status as TeamRunStatus) ? 3000 : false),
  })
  const run = q.data
  const byId = new Map(agents.map((a) => [a.slug, a]))
  const team = teams.find((x) => x.slug === run?.team)
  const steps = run?.steps ?? []

  const act = async (path: string, body?: unknown, done?: string) => {
    try {
      await api.post(`/teams/runs/${id}/${path}`, body)
      qc.invalidateQueries({ queryKey: ['team-run', id] })
      qc.invalidateQueries({ queryKey: ['team-runs'] })
      qc.invalidateQueries({ queryKey: ['teams'] })
      if (done) enqueueSnackbar(done, { variant: 'success' })
    } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) }
  }
  const remove = async () => {
    if (!(await confirm(t('Xoá việc này?'), t('Kế hoạch, kết quả từng bước và kết quả cuối sẽ bị xoá.')))) return
    await api.del(`/teams/runs/${id}`)
    qc.invalidateQueries({ queryKey: ['team-runs'] })
    onClose()
  }
  const copy = () => { navigator.clipboard.writeText(run?.result ?? ''); enqueueSnackbar(t('Đã chép'), { variant: 'success' }) }
  const canRedo = !!run && ['review', 'done', 'failed'].includes(run.status)
  const finished = steps.filter((s) => ['done', 'weak', 'skipped'].includes(s.status)).length

  return (
    <Drawer anchor="right" open onClose={onClose} slotProps={{ paper: { sx: { width: { xs: '100%', md: 720 } } } }}>
      {!run ? <LinearProgress /> : (
        <Stack sx={{ height: '100%' }}>
          <Box sx={{ px: 3, pt: 2.5, pb: 2, borderBottom: 1, borderColor: 'divider' }}>
            <Stack direction="row" spacing={1} sx={{ alignItems: 'flex-start' }}>
              <Box sx={{ flex: 1, minWidth: 0 }}>
                <Typography variant="caption">{run.team_name || run.team} · {t('giao {ago}', { ago: timeAgo(run.created_at) })}</Typography>
                <Typography variant="h4" sx={{ mt: 0.25 }}>{run.title}</Typography>
              </Box>
              <StatusPill status={run.status} map={RUN_STATUS} />
              <IconButton aria-label={t('Đóng')} onClick={onClose} sx={{ mt: -0.75 }}><CloseCircle size={20} color="currentColor" /></IconButton>
            </Stack>
            {steps.length > 0 && <LinearProgress variant="determinate" value={(finished / steps.length) * 100} sx={{ mt: 1.5 }} />}
            <Stack direction="row" spacing={1} useFlexGap sx={{ mt: 1.5, flexWrap: 'wrap' }}>
              {run.status === 'approval' && !editing && <>
                <Button variant="contained" onClick={() => act('approve', {}, t('Đã duyệt, đội bắt đầu làm'))}>{t('Duyệt kế hoạch')}</Button>
                <Button variant="outlined" startIcon={<Edit2 size={16} color="currentColor" />} onClick={() => setEditing(true)}>{t('Sửa kế hoạch')}</Button>
              </>}
              {run.status === 'review' && <Button variant="contained" color="success" onClick={() => act('accept', undefined, t('Đã duyệt kết quả'))}>{t('Duyệt kết quả')}</Button>}
              {['interrupted', 'failed', 'cancelled'].includes(run.status) && <Button variant="contained" startIcon={<Refresh size={16} color="currentColor" />} onClick={() => act('resume')}>{t('Chạy tiếp')}</Button>}
              {[...ACTIVE, 'approval', 'interrupted'].includes(run.status) && <Button color="error" variant="outlined" onClick={() => act('cancel')}>{t('Dừng')}</Button>}
              {!ACTIVE.includes(run.status) && <Button color="secondary" startIcon={<Trash size={16} color="currentColor" />} onClick={remove}>{t('Xoá')}</Button>}
            </Stack>
          </Box>

          <Box sx={{ flex: 1, overflow: 'auto', px: 3, py: 2 }}>
            <Typography variant="overline">{t('Yêu cầu')}</Typography>
            <Typography sx={{ whiteSpace: 'pre-wrap', mb: 2, ...(showGoal ? {} : { display: '-webkit-box', WebkitLineClamp: 3, WebkitBoxOrient: 'vertical', overflow: 'hidden' }) }}
              onClick={() => setShowGoal(!showGoal)}>{run.goal}</Typography>
            {run.status === 'planning' && <Alert severity="info" sx={{ mb: 2 }}>{t('Trưởng nhóm đang chia việc cho các thành viên…')}</Alert>}
            {run.status === 'approval' && !editing && <Alert severity="warning" sx={{ mb: 2 }}>{t('Kế hoạch dưới đây chờ bạn duyệt. Bạn có thể sửa từng bước, đổi người làm, thêm hoặc bớt bước.')}</Alert>}
            {run.error && <Alert severity={run.status === 'interrupted' ? 'warning' : 'error'} sx={{ mb: 2, whiteSpace: 'pre-wrap' }}>{run.error}</Alert>}
            {run.note && <Alert severity={run.status === 'review' ? 'warning' : 'success'} sx={{ mb: 2 }}>{run.note}</Alert>}

            {run.result && (
              <Paper variant="outlined" sx={{ borderRadius: 3, mb: 2.5, overflow: 'hidden' }}>
                <Stack direction="row" sx={{ alignItems: 'center', px: 2, py: 1, bgcolor: 'action.hover' }}>
                  <Typography variant="subtitle1" sx={{ flex: 1 }}>{t('Kết quả cuối')}</Typography>
                  <Tooltip title={t('Chép')}><IconButton size="small" onClick={copy}><Copy size={16} color="currentColor" /></IconButton></Tooltip>
                </Stack>
                <Box sx={{ px: 2, py: 0.5 }}><Markdown>{run.result}</Markdown></Box>
              </Paper>
            )}

            {steps.length > 0 && <Typography variant="overline">{editing ? t('Sửa kế hoạch') : t('Kế hoạch · {n} bước', { n: steps.length })}</Typography>}
            {editing ? (
              <PlanEditor steps={steps} team={team} agents={agents} onCancel={() => setEditing(false)}
                onApprove={async (plan) => { await act('approve', { steps: plan }, t('Đã duyệt, đội bắt đầu làm')); setEditing(false) }} />
            ) : (
              <Stack spacing={1.25}>
                {steps.map((s) => <StepCard key={s.id} step={s} agent={byId.get(s.agent)} canRedo={canRedo} onRedo={() => { setNote(''); setRedo(s) }} />)}
              </Stack>
            )}
          </Box>
        </Stack>
      )}
      <Dialog open={!!redo} onClose={() => setRedo(null)} maxWidth="sm" fullWidth>
        <DialogTitle>{t('Làm lại bước {n}: {title}', { n: redo?.idx ?? '', title: redo?.title ?? '' })}</DialogTitle>
        <DialogContent>
          <Typography variant="caption" sx={{ display: 'block', mb: 1.5 }}>{t('Các bước dùng kết quả của bước này cũng được làm lại, rồi trưởng nhóm viết lại kết quả cuối.')}</Typography>
          <TextField autoFocus fullWidth multiline minRows={3} label={t('Cần sửa gì?')} value={note} onChange={(e) => setNote(e.target.value)} />
        </DialogContent>
        <DialogActions sx={{ px: 3, pb: 2 }}>
          <Button color="secondary" onClick={() => setRedo(null)}>{t('Huỷ')}</Button>
          <Button variant="contained" onClick={async () => { const s = redo!; setRedo(null); await act(`steps/${s.idx}/redo`, { note }, t('Đang làm lại')) }}>{t('Làm lại')}</Button>
        </DialogActions>
      </Dialog>
      {dialog}
    </Drawer>
  )
}
