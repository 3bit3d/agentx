// Teams: pick a team on the left, give it a job, follow its jobs on the right. A job opens in a side panel.
import {
  AvatarGroup, Box, Button, Card, CardActionArea, Chip, Grid, IconButton, LinearProgress, Stack, TextField, Tooltip, Typography,
} from '@mui/material'
import { alpha } from '@mui/material/styles'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useSnackbar } from 'notistack'
import { Add, Crown1, Edit2, People, Send2, Trash } from 'iconsax-react'
import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api } from '../api/client'
import type { Agent, Team, TeamRun } from '../api/types'
import { AgentAvatar } from '../components/agents/AgentAvatar'
import { BundleButtons } from '../components/agents/BundleButtons'
import { ACTIVE, RUN_STATUS, RunView, StatusPill } from '../components/teams/RunView'
import { EMPTY_TEAM, MODES, TeamEditor } from '../components/teams/TeamEditor'
import { EmptyState, MainCard, PageHeader, timeAgo, useConfirm } from '../components/ui'
import { t } from '../i18n'

function TeamCard({ team, agents, selected, onSelect, onEdit, onDelete }: {
  team: Team; agents: Map<string, Agent>; selected: boolean; onSelect: () => void; onEdit: () => void; onDelete: () => void
}) {
  const lead = agents.get(team.lead)
  const mode = MODES.find((m) => m[0] === team.mode)
  return (
    <Card sx={{ borderColor: selected ? 'primary.main' : undefined, boxShadow: selected ? (th) => `0 0 0 1px ${th.palette.primary.main}` : 'none' }}>
      <CardActionArea onClick={onSelect} sx={{ p: 2 }}>
        <Stack direction="row" spacing={1.5} sx={{ alignItems: 'flex-start' }}>
          <Box sx={{ flex: 1, minWidth: 0 }}>
            <Typography variant="h5" noWrap>{team.name}</Typography>
            <Typography variant="caption" sx={{ display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical', overflow: 'hidden' }}>
              {team.description || t('{n} thành viên', { n: team.members.length })}
            </Typography>
          </Box>
          {!!team.active && <Chip size="small" color="primary" label={t('{n} việc đang mở', { n: team.active })} />}
        </Stack>
        <Stack direction="row" spacing={1} sx={{ alignItems: 'center', mt: 1.5 }}>
          <AvatarGroup max={6} sx={{ '& .MuiAvatar-root': { width: 30, height: 30, fontSize: 13, border: 2, borderColor: 'background.paper' } }}>
            {team.members.map((m) => {
              const a = agents.get(m.agent)
              return a ? <Tooltip key={m.agent} title={`${a.name}${m.agent === team.lead ? ' · ' + t('Trưởng nhóm') : ''}`}><Box><AgentAvatar agent={a} size={30} /></Box></Tooltip> : null
            })}
          </AvatarGroup>
          <Box sx={{ flex: 1 }} />
          {lead && <Chip size="small" variant="outlined" icon={<Crown1 size={14} color="#E58A00" variant="Bold" />} label={lead.name} />}
        </Stack>
        <Stack direction="row" spacing={0.5} useFlexGap sx={{ mt: 1.25, flexWrap: 'wrap' }}>
          {mode && <Chip size="small" label={t(mode[1])} />}
          {team.review.enabled && <Chip size="small" label={t('Chấm ≥ {n}', { n: team.review.min_score })} />}
          {team.approve_plan && <Chip size="small" label={t('Duyệt kế hoạch')} />}
          {team.parallel && <Chip size="small" label={t('Song song')} />}
        </Stack>
      </CardActionArea>
      <Stack direction="row" sx={{ justifyContent: 'flex-end', px: 1, pb: 1, mt: -1 }}>
        <Tooltip title={t('Sửa')}><IconButton size="small" onClick={onEdit}><Edit2 size={16} color="currentColor" /></IconButton></Tooltip>
        <Tooltip title={t('Xoá')}><IconButton size="small" onClick={onDelete}><Trash size={16} color="currentColor" /></IconButton></Tooltip>
      </Stack>
    </Card>
  )
}

function RunRow({ run, onOpen }: { run: TeamRun; onOpen: () => void }) {
  const total = run.steps_total ?? 0
  return (
    <Box onClick={onOpen} sx={{ px: 2.5, py: 1.75, borderBottom: 1, borderColor: 'divider', cursor: 'pointer', '&:hover': { bgcolor: 'action.hover' }, '&:last-child': { borderBottom: 0 } }}>
      <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center' }}>
        <Box sx={{ flex: 1, minWidth: 0 }}>
          <Typography variant="subtitle1" noWrap>{run.title}</Typography>
          <Typography variant="caption" noWrap component="div">
            {t('giao {ago}', { ago: timeAgo(run.created_at) })}{total > 0 && ` · ${t('{done}/{total} bước', { done: run.steps_done ?? 0, total })}`}
          </Typography>
        </Box>
        <StatusPill status={run.status} map={RUN_STATUS} />
      </Stack>
      {ACTIVE.includes(run.status) && <LinearProgress variant={total ? 'determinate' : 'indeterminate'} value={total ? ((run.steps_done ?? 0) / total) * 100 : 0} sx={{ mt: 1 }} />}
    </Box>
  )
}

export default function Teams() {
  const qc = useQueryClient()
  const { enqueueSnackbar } = useSnackbar()
  const { confirm, dialog } = useConfirm()
  const [params, setParams] = useSearchParams()
  const [edit, setEdit] = useState<Team | null>(null)
  const [goal, setGoal] = useState('')
  const [busy, setBusy] = useState(false)
  const teams = useQuery({ queryKey: ['teams'], queryFn: () => api.get<Team[]>('/teams') })
  const agents = useQuery({ queryKey: ['agents'], queryFn: () => api.get<Agent[]>('/agents') })
  const runParam = Number(params.get('run')) || null
  const selected = params.get('team') || teams.data?.[0]?.slug || ''
  const team = teams.data?.find((x) => x.slug === selected)
  const runs = useQuery({
    queryKey: ['team-runs', selected], queryFn: () => api.get<TeamRun[]>('/teams/runs', { team: selected }), enabled: !!selected,
    refetchInterval: (q) => ((q.state.data ?? []).some((r) => ACTIVE.includes(r.status)) ? 4000 : false),
  })
  const byId = new Map((agents.data ?? []).map((a) => [a.slug, a]))

  // a link to a job (from a notification) also selects its team
  const linked = useQuery({ queryKey: ['team-run', runParam], queryFn: () => api.get<TeamRun>(`/teams/runs/${runParam}`), enabled: !!runParam && !params.get('team') })
  useEffect(() => {
    if (linked.data && !params.get('team')) setParams((p) => { const n = new URLSearchParams(p); n.set('team', linked.data!.team); return n }, { replace: true })
  }, [linked.data, params, setParams])

  const setParam = (k: string, v: string | null) => setParams((p) => {
    const n = new URLSearchParams(p)
    if (v) n.set(k, v); else n.delete(k)
    return n
  }, { replace: true })

  const save = async (v: Team) => {
    const saved = await api.post<Team>('/teams', v)
    setEdit(null)
    qc.invalidateQueries({ queryKey: ['teams'] })
    setParam('team', saved.slug)
    enqueueSnackbar(t('Đã lưu'), { variant: 'success' })
  }
  const remove = async (x: Team) => {
    if (!(await confirm(t('Xoá đội {name}?', { name: x.name }), t('Tệp của đội vào thùng rác của bộ não. Trợ lý và lịch sử việc vẫn giữ nguyên.')))) return
    await api.del(`/teams/${x.slug}`)
    if (selected === x.slug) setParam('team', null)
    qc.invalidateQueries({ queryKey: ['teams'] })
  }
  const start = async () => {
    if (!team || !goal.trim()) return
    setBusy(true)
    try {
      const run = await api.post<TeamRun>(`/teams/${team.slug}/runs`, { goal })
      setGoal('')
      qc.invalidateQueries({ queryKey: ['team-runs'] })
      qc.invalidateQueries({ queryKey: ['teams'] })
      setParam('run', String(run.id))
    } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) } finally { setBusy(false) }
  }

  const header = (
    <PageHeader title={t('Đội nhóm')} crumbs={[t('Năng lực')]}
      subtitle={t('Nhiều trợ lý cùng làm một việc: trưởng nhóm chia việc, thành viên làm song song, trưởng nhóm chấm và cho làm lại, rồi viết kết quả cuối.')}
      actions={<Stack direction="row" spacing={1}><BundleButtons scope="teams" />
        <Button variant="contained" startIcon={<Add size={18} color="currentColor" />} onClick={() => setEdit(EMPTY_TEAM)}>{t('Tạo đội')}</Button></Stack>} />
  )

  if (teams.isLoading) return <>{header}<LinearProgress /></>
  return (
    <>
      {header}
      {!teams.data?.length ? (
        <MainCard>
          <EmptyState icon={<People size={40} color="currentColor" variant="Bulk" />} title={t('Chưa có đội nào')}
            text={t('Gom vài trợ lý thành một đội, chọn trưởng nhóm, rồi giao cho cả đội một việc lớn: viết báo cáo, nghiên cứu, làm nội dung…')}
            action={<Button variant="contained" startIcon={<Add size={18} color="currentColor" />} onClick={() => setEdit(EMPTY_TEAM)}>{t('Tạo đội đầu tiên')}</Button>} />
        </MainCard>
      ) : (
        <Grid container spacing={3}>
          <Grid size={{ xs: 12, md: 5, lg: 4 }}>
            <Stack spacing={2}>
              {teams.data.map((x) => (
                <TeamCard key={x.slug} team={x} agents={byId} selected={x.slug === selected} onSelect={() => setParam('team', x.slug)}
                  onEdit={() => setEdit(x)} onDelete={() => remove(x)} />
              ))}
            </Stack>
          </Grid>
          <Grid size={{ xs: 12, md: 7, lg: 8 }}>
            {team && (
              <Stack spacing={3}>
                <MainCard title={t('Giao việc cho {name}::team', { name: team.name })}>
                  <TextField fullWidth multiline minRows={3} maxRows={10} value={goal} onChange={(e) => setGoal(e.target.value)}
                    placeholder={t('Mô tả việc cần làm và kết quả bạn muốn nhận, ví dụ: Nghiên cứu 3 đối thủ chính và viết báo cáo so sánh giá, tính năng, điểm mạnh.')}
                    onKeyDown={(e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) start() }} />
                  <Stack direction="row" spacing={1} sx={{ alignItems: 'center', mt: 1.5 }}>
                    <Typography variant="caption" sx={{ flex: 1 }}>
                      {team.approve_plan ? t('Trưởng nhóm sẽ lập kế hoạch rồi chờ bạn duyệt.') : t('Trưởng nhóm lập kế hoạch rồi cả đội bắt đầu làm ngay.')} {t('Ctrl + Enter để giao.')}
                    </Typography>
                    <Button variant="contained" endIcon={<Send2 size={16} color="currentColor" />} disabled={!goal.trim() || busy} onClick={start}>{t('Giao việc')}</Button>
                  </Stack>
                </MainCard>
                <MainCard title={t('Việc của đội')} content={false}>
                  {runs.isLoading ? <LinearProgress /> : !runs.data?.length ? (
                    <EmptyState title={t('Đội chưa nhận việc nào')} text={t('Việc bạn giao sẽ hiện ở đây cùng tiến độ từng bước.')} />
                  ) : runs.data.map((r) => <RunRow key={r.id} run={r} onOpen={() => setParam('run', String(r.id))} />)}
                </MainCard>
                <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                  {team.members.map((m) => {
                    const a = byId.get(m.agent)
                    if (!a) return <Chip key={m.agent} size="small" color="error" variant="outlined" label={t('{name} không còn tồn tại', { name: m.agent })} />
                    return (
                      <Chip key={m.agent} variant="outlined" avatar={<Box sx={{ display: 'flex' }}><AgentAvatar agent={a} size={24} /></Box>}
                        label={`${a.name}${m.agent === team.lead ? ' · ' + t('Trưởng nhóm') : m.duty ? ' · ' + m.duty : ''}`}
                        sx={{ maxWidth: 360, bgcolor: m.agent === team.lead ? (th) => alpha(th.palette.warning.main, 0.08) : undefined }} />
                    )
                  })}
                </Box>
              </Stack>
            )}
          </Grid>
        </Grid>
      )}
      {edit && <TeamEditor team={edit} agents={agents.data ?? []} onClose={() => setEdit(null)} onSave={save} />}
      {runParam && <RunView id={runParam} teams={teams.data ?? []} agents={agents.data ?? []} onClose={() => setParam('run', null)} />}
      {dialog}
    </>
  )
}
