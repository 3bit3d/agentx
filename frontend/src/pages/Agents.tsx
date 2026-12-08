import {
  Alert, Avatar, Box, Button, Card, CardActionArea, CardActions, CardContent, Chip, CircularProgress, Dialog, DialogActions,
  DialogContent, DialogTitle, Grid, IconButton, LinearProgress, MenuItem, Stack, Step, StepContent, StepLabel, Stepper, Tab,
  Tabs, TextField, Tooltip, Typography,
} from '@mui/material'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useSnackbar } from 'notistack'
import { Add, Edit2, MessageText1, Play, Profile2User, Trash, Hierarchy3 } from 'iconsax-react'
import { useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { api, follow } from '../api/client'
import type { Agent, Workflow } from '../api/types'
import { EmptyState, Markdown, PageHeader, fmtNumber, timeAgo, useConfirm } from '../components/ui'
import { AgentAvatar, STATE } from '../components/agents/AgentAvatar'
import { AgentDetail, type DetailTab } from '../components/agents/AgentDetail'
import { AgentEditor, EMPTY_AGENT } from '../components/agents/AgentEditor'
import { BundleButtons } from '../components/agents/BundleButtons'
import { t } from '../i18n'

/** How much of today's token budget is used, as a thin bar on the card (nothing when there is no limit). */
function BudgetBar({ a }: { a: Agent }) {
  const limit = a.budget?.daily_tokens || 0
  if (!limit) return null
  const used = a.spend?.tokens_today ?? 0
  const pct = Math.min(100, (used / limit) * 100)
  return (
    <Tooltip title={t('Token hôm nay: {used} / {limit}', { used: fmtNumber(used), limit: fmtNumber(limit) })}>
      <LinearProgress variant="determinate" value={pct} color={pct >= 100 ? 'error' : pct >= 80 ? 'warning' : 'primary'}
        sx={{ height: 4, borderRadius: 2, mt: 1.5, bgcolor: 'action.hover' }} />
    </Tooltip>
  )
}

function AgentsTab() {
  const qc = useQueryClient()
  const navigate = useNavigate()
  const { confirm, dialog } = useConfirm()
  const [params, setParams] = useSearchParams()
  const [edit, setEdit] = useState<Agent | null>(null)
  const agents = useQuery({ queryKey: ['agents'], queryFn: () => api.get<Agent[]>('/agents'), refetchInterval: 30_000 })
  const openSlug = params.get('agent')
  const open = agents.data?.find((a) => a.slug === openSlug)
  const tab = (params.get('tab') as DetailTab) || 'overview'

  const show = (slug: string | null, dt: DetailTab = 'overview') => {
    const next = new URLSearchParams(params)
    if (slug) { next.set('agent', slug); next.set('tab', dt) } else { next.delete('agent'); next.delete('tab') }
    setParams(next, { replace: true })
  }
  const chat = async (a: Agent) => {
    navigate(`/chat?agent=${encodeURIComponent(a.slug)}`)  // saved only once the first message is sent
  }
  const remove = async (a: Agent) => {
    if (!(await confirm(t('Xoá trợ lý {name}?', { name: a.name }), t('Tệp trợ lý và bài học của nó sẽ vào thùng rác của bộ não.')))) return
    await api.del(`/agents/${a.slug}`)
    if (openSlug === a.slug) show(null)
    qc.invalidateQueries({ queryKey: ['agents'] })
  }
  const working = (agents.data ?? []).filter((a) => a.status?.state === 'working').length
  const needs = (agents.data ?? []).filter((a) => a.status?.state === 'needs_you').length

  return (
    <>
      {dialog}
      <Stack direction="row" spacing={1} sx={{ alignItems: 'center', mb: 2 }}>
        <Typography color="text.secondary" sx={{ flex: 1 }}>
          {agents.data ? (needs ? t('{n} trợ lý · {w} đang làm · {r} cần bạn duyệt', { n: agents.data.length, w: working, r: needs }) : t('{n} trợ lý · {w} đang làm', { n: agents.data.length, w: working })) : ''}
        </Typography>
        <BundleButtons scope="agents" />
        <Button variant="contained" startIcon={<Add size={18} color="currentColor" />} onClick={() => setEdit({ ...EMPTY_AGENT })}>{t('Trợ lý mới')}</Button>
      </Stack>
      {agents.data?.length === 0 && <EmptyState icon={<Profile2User size={26} color="currentColor" />} title={t('Chưa có trợ lý')} text={t('Tạo trợ lý chuyên trách với prompt, model, kỹ năng và ngân sách riêng.')} />}
      <Grid container spacing={3}>
        {(agents.data ?? []).map((a) => {
          const st = a.status ? STATE[a.status.state] : null
          const runs = a.stats?.runs ?? 0
          return (
            <Grid key={a.slug} size={{ xs: 12, sm: 6, lg: 4 }}>
              <Card sx={{ height: '100%', display: 'flex', flexDirection: 'column' }}>
                <CardActionArea onClick={() => show(a.slug)} sx={{ flex: 1, display: 'flex', flexDirection: 'column', alignItems: 'stretch', justifyContent: 'flex-start' }}>
                  <CardContent sx={{ flex: 1 }}>
                    <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center', mb: 1.5 }}>
                      <AgentAvatar agent={a} status={a.status} />
                      <Box sx={{ minWidth: 0, flex: 1 }}>
                        <Typography variant="h5" noWrap>{a.name}</Typography>
                        <Typography variant="caption" noWrap component="div">{a.role || t('Trợ lý')}</Typography>
                      </Box>
                      {st && <Typography variant="caption" sx={{ color: st.color, fontWeight: 600, flexShrink: 0 }}>{t(st.label)}</Typography>}
                    </Stack>
                    <Typography color="text.secondary" sx={{ display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical', overflow: 'hidden', mb: 1.5, minHeight: 44 }}>
                      {a.status?.detail && a.status.state !== 'idle' ? a.status.detail : a.prompt || t('Chưa có hướng dẫn.')}
                    </Typography>
                    <Stack direction="row" spacing={2} sx={{ color: 'text.secondary' }}>
                      <Box><Typography variant="h6" component="span">{runs}</Typography> <Typography variant="caption">{t('lượt')}</Typography></Box>
                      <Box><Typography variant="h6" component="span">{a.stats?.avg_score != null ? a.stats.avg_score : '—'}</Typography> <Typography variant="caption">{t('điểm TB')}</Typography></Box>
                      <Box><Typography variant="h6" component="span">{fmtNumber(a.spend?.tokens_today ?? 0)}</Typography> <Typography variant="caption">{t('token hôm nay')}</Typography></Box>
                    </Stack>
                    <BudgetBar a={a} />
                    <Stack direction="row" spacing={0.75} useFlexGap sx={{ flexWrap: 'wrap', mt: 1.5 }}>
                      <Chip size="small" label={a.model || t('Model chính')} />
                      {a.judge?.enabled && <Chip size="small" variant="outlined" label={t('Chấm điểm ≥ {n}', { n: a.judge.min_score })} />}
                      {a.skills.slice(0, 3).map((s) => <Chip key={s} size="small" variant="outlined" label={s} />)}
                    </Stack>
                  </CardContent>
                </CardActionArea>
                <CardActions sx={{ px: 2, pb: 2 }}>
                  <Button size="small" variant="contained" startIcon={<MessageText1 size={16} color="currentColor" />} onClick={() => chat(a)}>{t('Trò chuyện')}</Button>
                  <Typography variant="caption" sx={{ flex: 1, textAlign: 'right', mr: 0.5 }}>{a.stats?.last_at ? timeAgo(a.stats.last_at) : ''}</Typography>
                  <IconButton size="small" onClick={() => setEdit(a)}><Edit2 size={16} color="currentColor" /></IconButton>
                  <IconButton size="small" onClick={() => remove(a)}><Trash size={16} color="currentColor" /></IconButton>
                </CardActions>
              </Card>
            </Grid>
          )
        })}
      </Grid>
      {open && <AgentDetail agent={open} tab={tab} onTab={(dt) => show(open.slug, dt)} onClose={() => show(null)} onEdit={() => setEdit(open)} />}
      {edit && (
        <AgentEditor key={edit.slug || 'new'} value={edit} onClose={() => setEdit(null)}
          onSaved={(a) => { setEdit(null); qc.invalidateQueries({ queryKey: ['agents'] }); if (!edit.slug) show(a.slug) }} />
      )}
    </>
  )
}

interface StepState { status: 'wait' | 'run' | 'done' | 'error'; text?: string }

function WorkflowsTab() {
  const qc = useQueryClient()
  const { enqueueSnackbar } = useSnackbar()
  const { confirm, dialog } = useConfirm()
  const [edit, setEdit] = useState<Workflow | null>(null)
  const [running, setRunning] = useState<{ wf: Workflow; steps: StepState[]; final?: string; input: string; started: boolean } | null>(null)
  const workflows = useQuery({ queryKey: ['workflows'], queryFn: () => api.get<Workflow[]>('/workflows') })
  const agents = useQuery({ queryKey: ['agents'], queryFn: () => api.get<Agent[]>('/agents') })

  const save = async () => {
    if (!edit) return
    try {
      await api.post('/workflows', edit)
      setEdit(null)
      qc.invalidateQueries({ queryKey: ['workflows'] })
    } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) }
  }
  const start = async () => {
    if (!running) return
    const { run_id } = await api.post<{ run_id: string }>(`/workflows/${running.wf.slug}/run`, { input: running.input })
    setRunning((r) => r && { ...r, started: true, steps: r.wf.steps.map(() => ({ status: 'wait' })) })
    follow(`/workflows/runs/${run_id}/events`, (ev) => {
      setRunning((r) => {
        if (!r) return r
        const steps = [...r.steps]
        const i = (ev.index as number) - 1
        if (ev.type === 'step_start') steps[i] = { status: 'run' }
        if (ev.type === 'step_done') steps[i] = { status: 'done', text: ev.text as string }
        if (ev.type === 'step_error') steps[i] = { status: 'error', text: ev.message as string }
        return { ...r, steps, final: ev.type === 'workflow_done' ? (ev.text as string) : r.final }
      })
    })
  }
  const remove = async (w: Workflow) => {
    if (!(await confirm(t('Xoá quy trình {name}?', { name: w.name })))) return
    await api.del(`/workflows/${w.slug}`)
    qc.invalidateQueries({ queryKey: ['workflows'] })
  }

  return (
    <>
      {dialog}
      <Stack direction="row" sx={{ justifyContent: 'flex-end', mb: 2 }}><Button variant="contained" startIcon={<Add size={18} color="currentColor" />} onClick={() => setEdit({ slug: '', name: '', description: '', steps: [{ agent: '', prompt: '' }], notes: '' })}>{t('Quy trình mới')}</Button></Stack>
      {workflows.data?.length === 0 && <EmptyState icon={<Hierarchy3 size={26} color="currentColor" />} title={t('Chưa có quy trình')} text={t('Nối nhiều trợ lý thành một chuỗi: kết quả bước trước là đầu vào bước sau.')} />}
      <Grid container spacing={3}>
        {(workflows.data ?? []).map((w) => (
          <Grid key={w.slug} size={{ xs: 12, md: 6 }}>
            <Card>
              <CardContent>
                <Typography variant="h5">{w.name}</Typography>
                <Typography color="text.secondary" sx={{ mb: 1.5 }}>{w.description}</Typography>
                <Stack spacing={0.75}>
                  {w.steps.map((s, i) => (
                    <Stack key={i} direction="row" spacing={1} sx={{ alignItems: 'center' }}>
                      <Avatar sx={{ width: 22, height: 22, fontSize: 12, bgcolor: 'primary.main' }}>{i + 1}</Avatar>
                      <Chip size="small" label={s.agent || 'AgentX'} />
                      <Typography noWrap variant="body2">{s.prompt}</Typography>
                    </Stack>
                  ))}
                </Stack>
              </CardContent>
              <CardActions sx={{ px: 2, pb: 2 }}>
                <Button size="small" variant="contained" startIcon={<Play size={16} color="currentColor" />} onClick={() => setRunning({ wf: w, steps: w.steps.map(() => ({ status: 'wait' })), input: '', started: false })}>{t('Chạy')}</Button>
                <Box sx={{ flex: 1 }} />
                <IconButton size="small" onClick={() => setEdit(w)}><Edit2 size={16} color="currentColor" /></IconButton>
                <IconButton size="small" onClick={() => remove(w)}><Trash size={16} color="currentColor" /></IconButton>
              </CardActions>
            </Card>
          </Grid>
        ))}
      </Grid>

      <Dialog open={!!edit} onClose={() => setEdit(null)} fullWidth maxWidth="md">
        <DialogTitle>{edit?.slug ? t('Sửa {name}', { name: edit.name }) : t('Quy trình mới')}</DialogTitle>
        {edit && (
          <DialogContent>
            <Stack spacing={2} sx={{ mt: 1 }}>
              <TextField label={t('Tên')} value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} />
              <TextField label={t('Mô tả')} value={edit.description} onChange={(e) => setEdit({ ...edit, description: e.target.value })} />
              {edit.steps.map((s, i) => (
                <Stack key={i} direction="row" spacing={1} sx={{ alignItems: 'flex-start' }}>
                  <Avatar sx={{ width: 28, height: 28, fontSize: 13, mt: 1, bgcolor: 'primary.main' }}>{i + 1}</Avatar>
                  <TextField select label={t('Trợ lý')} value={s.agent} sx={{ width: 180 }} onChange={(e) => { const steps = [...edit.steps]; steps[i] = { ...s, agent: e.target.value }; setEdit({ ...edit, steps }) }}>
                    <MenuItem value="">AgentX</MenuItem>
                    {(agents.data ?? []).map((a) => <MenuItem key={a.slug} value={a.slug}>{a.name}</MenuItem>)}
                  </TextField>
                  <TextField label={t('Việc của bước này')} multiline fullWidth value={s.prompt} onChange={(e) => { const steps = [...edit.steps]; steps[i] = { ...s, prompt: e.target.value }; setEdit({ ...edit, steps }) }} />
                  <IconButton onClick={() => setEdit({ ...edit, steps: edit.steps.filter((_, j) => j !== i) })} disabled={edit.steps.length === 1} sx={{ mt: 0.5 }}><Trash size={16} color="currentColor" /></IconButton>
                </Stack>
              ))}
              <Button startIcon={<Add size={16} color="currentColor" />} onClick={() => setEdit({ ...edit, steps: [...edit.steps, { agent: '', prompt: '' }] })} sx={{ alignSelf: 'flex-start' }}>{t('Thêm bước')}</Button>
            </Stack>
          </DialogContent>
        )}
        <DialogActions sx={{ px: 3, pb: 2 }}><Button color="secondary" onClick={() => setEdit(null)}>{t('Huỷ')}</Button><Button variant="contained" onClick={save}>{t('Lưu')}</Button></DialogActions>
      </Dialog>

      <Dialog open={!!running} onClose={() => setRunning(null)} fullWidth maxWidth="md">
        <DialogTitle>{t('Chạy: {name}', { name: running?.wf.name ?? '' })}</DialogTitle>
        {running && (
          <DialogContent>
            {!running.started ? (
              <TextField fullWidth multiline minRows={3} label={t('Đầu vào (không bắt buộc)')} sx={{ mt: 1 }} value={running.input} onChange={(e) => setRunning({ ...running, input: e.target.value })} />
            ) : (
              <Stepper orientation="vertical" activeStep={running.steps.findIndex((s) => s.status !== 'done')}>
                {running.wf.steps.map((s, i) => (
                  <Step key={i} completed={running.steps[i]?.status === 'done'} expanded>
                    <StepLabel error={running.steps[i]?.status === 'error'} icon={running.steps[i]?.status === 'run' ? <CircularProgress size={20} /> : undefined}>{s.agent || 'AgentX'}: {s.prompt.slice(0, 80)}</StepLabel>
                    <StepContent>{running.steps[i]?.text && <Box sx={{ maxHeight: 220, overflow: 'auto', p: 1.5, bgcolor: 'background.default', borderRadius: 2 }}><Markdown>{running.steps[i].text!}</Markdown></Box>}</StepContent>
                  </Step>
                ))}
              </Stepper>
            )}
            {running.final && <Alert severity="success" sx={{ mt: 2 }}>{t('Hoàn tất. Kết quả đã gửi vào hộp thông báo.')}</Alert>}
          </DialogContent>
        )}
        <DialogActions sx={{ px: 3, pb: 2 }}>
          <Button color="secondary" onClick={() => setRunning(null)}>{t('Đóng')}</Button>
          {running && !running.started && <Button variant="contained" startIcon={<Play size={16} color="currentColor" />} onClick={start}>{t('Bắt đầu')}</Button>}
        </DialogActions>
      </Dialog>
    </>
  )
}

export default function Agents() {
  const [tab, setTab] = useState(0)
  return (
    <>
      <PageHeader title={t('Trợ lý & Quy trình')} crumbs={[t('Năng lực')]} subtitle={t('Trợ lý chuyên trách có prompt, model và kỹ năng riêng; quy trình nối nhiều trợ lý thành chuỗi.')} />
      <Tabs value={tab} onChange={(_, v) => setTab(v)} sx={{ mb: 3, borderBottom: 1, borderColor: 'divider' }}>
        <Tab icon={<Profile2User size={18} color="currentColor" />} iconPosition="start" label={t('Trợ lý')} />
        <Tab icon={<Hierarchy3 size={18} color="currentColor" />} iconPosition="start" label={t('Quy trình')} />
      </Tabs>
      {tab === 0 ? <AgentsTab /> : <WorkflowsTab />}
    </>
  )
}
