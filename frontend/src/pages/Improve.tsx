import {
  Alert, Box, Button, Checkbox, Chip, Dialog, DialogActions, DialogContent, DialogTitle, Grid, IconButton, LinearProgress, List,
  ListItemButton, ListItemText, ListSubheader, Stack, Tab, Table, TableBody, TableCell, TableHead, TableRow, Tabs, TextField,
  Tooltip, Typography,
} from '@mui/material'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useSnackbar } from 'notistack'
import { Add, Edit2, Magicpen, Trash, TrendUp } from 'iconsax-react'
import { Fragment, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api } from '../api/client'
import { DiffView } from '../code/Editor'
import { EmptyState, MainCard, PageHeader, SoftChip, timeAgo, useConfirm } from '../components/ui'
import { locale, t } from '../i18n'

type Kind = 'agent' | 'skill'
interface Target { kind: Kind; slug: string; name: string; description: string; cases: number; last: { status: string; verdict: string } | null }
interface Case { id: string; prompt: string; criteria: string[]; source?: string }
interface CaseResult {
  id: string; practice: boolean; held: boolean; regressed?: boolean
  base?: number | null; cand?: number | null; base_note?: string; cand_note?: string; base_answer?: string; cand_answer?: string
}
interface Experiment {
  id: number; kind: Kind; target: string; goal: string; status: string; progress: string; change_note: string
  cases: Case[]; results: CaseResult[]; held_out: string[]; base_score: number | null; cand_score: number | null
  verdict: string; error: string; created_at: number; finished_at: number | null; applied_at: number | null
  base_text?: string; candidate_text?: string | null
}

const VERDICT: Record<string, [string, string]> = {
  better: ['Tốt hơn', '#2CA87F'], same: ['Không rõ hơn', '#5B6B79'], worse: ['Kém hơn', '#DC2626'],
  nothing: ['Đã đạt hết', '#4680FF'], unknown: ['Chưa kết luận', '#5B6B79'],
}
const STATUS: Record<string, [string, string]> = {
  running: ['Đang chạy', '#E58A00'], done: ['Xong', '#4680FF'], applied: ['Đã áp dụng', '#2CA87F'],
  reverted: ['Đã hoàn tác', '#5B6B79'], failed: ['Lỗi', '#DC2626'], cancelled: ['Đã huỷ', '#5B6B79'],
}
const pct = (v: number | null | undefined) => (v == null ? '—' : `${Math.round(v * 100)}%`)

function Cases({ kind, slug }: { kind: Kind; slug: string }) {
  const qc = useQueryClient()
  const { enqueueSnackbar } = useSnackbar()
  const { confirm, dialog } = useConfirm()
  const q = useQuery({ queryKey: ['improve-cases', kind, slug], queryFn: () => api.get<{ name: string; cases: Case[] }>(`/improve/cases/${kind}/${slug}`) })
  const [edit, setEdit] = useState<{ index: number; prompt: string; criteria: string } | null>(null)
  const [drafts, setDrafts] = useState<(Case & { pick: boolean })[] | null>(null)
  const [busy, setBusy] = useState(false)
  const cases = q.data?.cases ?? []

  const save = async (next: Case[]) => {
    try {
      await api.put(`/improve/cases/${kind}/${slug}`, { cases: next })
      qc.invalidateQueries({ queryKey: ['improve-cases', kind, slug] })
      qc.invalidateQueries({ queryKey: ['improve-targets'] })
      return true
    } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }); return false }
  }
  const saveEdit = async () => {
    if (!edit) return
    const item: Case = { id: edit.index >= 0 ? cases[edit.index].id : '', prompt: edit.prompt.trim(), criteria: edit.criteria.split('\n').map((x) => x.trim()).filter(Boolean), source: edit.index >= 0 ? cases[edit.index].source : 'owner' }
    const next = edit.index >= 0 ? cases.map((c, i) => (i === edit.index ? item : c)) : [...cases, item]
    if (await save(next)) setEdit(null)
  }
  const remove = async (i: number) => {
    if (!(await confirm(t('Xoá ca kiểm thử này?'), cases[i].prompt.slice(0, 120)))) return
    await save(cases.filter((_, j) => j !== i))
  }
  const suggest = async () => {
    setBusy(true)
    try { setDrafts((await api.post<Case[]>(`/improve/cases/${kind}/${slug}/suggest`)).map((c) => ({ ...c, pick: true }))) }
    catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) } finally { setBusy(false) }
  }
  const accept = async () => {
    if (!drafts) return
    if (await save([...cases, ...drafts.filter((d) => d.pick).map(({ pick: _p, ...c }) => c)])) setDrafts(null)
  }

  return (
    <>
      {dialog}
      <Stack direction="row" spacing={1} sx={{ mb: 2, justifyContent: 'flex-end' }}>
        <Button variant="outlined" startIcon={<Magicpen size={16} color="currentColor" />} disabled={busy} onClick={suggest}>{t('AI gợi ý ca')}</Button>
        <Button variant="contained" startIcon={<Add size={16} color="currentColor" />} onClick={() => setEdit({ index: -1, prompt: '', criteria: '' })}>{t('Thêm ca')}</Button>
      </Stack>
      {busy && <LinearProgress sx={{ mb: 2 }} />}
      {cases.length === 0 ? (
        <EmptyState title={t('Chưa có ca kiểm thử')} text={t('Mỗi ca là một yêu cầu thật bạn hay gửi, kèm vài điều câu trả lời tốt phải làm được. Cần ít nhất 3 ca; từ 6 ca trở lên, một phần được giữ kín để kiểm tra công bằng.')} />
      ) : (
        <List disablePadding>
          {cases.map((c, i) => (
            <Box key={c.id} sx={{ py: 1.5, borderBottom: 1, borderColor: 'divider', display: 'flex', gap: 1 }}>
              <Box sx={{ flex: 1, minWidth: 0 }}>
                <Typography sx={{ whiteSpace: 'pre-wrap', mb: 0.75 }}>{c.prompt}</Typography>
                <Stack direction="row" spacing={0.5} useFlexGap sx={{ flexWrap: 'wrap' }}>
                  {c.criteria.map((cr, k) => <Chip key={k} size="small" variant="outlined" label={cr} />)}
                  {c.source === 'ai' && <SoftChip label={t('AI gợi ý')} color="#B36AF7" />}
                </Stack>
              </Box>
              <Box sx={{ whiteSpace: 'nowrap' }}>
                <IconButton size="small" onClick={() => setEdit({ index: i, prompt: c.prompt, criteria: c.criteria.join('\n') })}><Edit2 size={16} color="currentColor" /></IconButton>
                <IconButton size="small" onClick={() => remove(i)}><Trash size={16} color="currentColor" /></IconButton>
              </Box>
            </Box>
          ))}
        </List>
      )}

      <Dialog open={!!edit} onClose={() => setEdit(null)} fullWidth maxWidth="sm">
        <DialogTitle>{edit?.index === -1 ? t('Thêm ca kiểm thử') : t('Sửa ca kiểm thử')}</DialogTitle>
        {edit && (
          <DialogContent>
            <Stack spacing={2} sx={{ mt: 1 }}>
              <TextField label={t('Yêu cầu')} multiline minRows={3} value={edit.prompt} onChange={(e) => setEdit({ ...edit, prompt: e.target.value })} autoFocus />
              <TextField label={t('Câu trả lời tốt phải (mỗi dòng một ý)')} multiline minRows={3} value={edit.criteria} onChange={(e) => setEdit({ ...edit, criteria: e.target.value })}
                placeholder={t('Có tiêu đề\nDưới 150 chữ\nNhắc đúng giá sản phẩm')} />
            </Stack>
          </DialogContent>
        )}
        <DialogActions sx={{ px: 3, pb: 2 }}>
          <Button color="secondary" onClick={() => setEdit(null)}>{t('Huỷ')}</Button>
          <Button variant="contained" disabled={!edit?.prompt.trim() || !edit.criteria.trim()} onClick={saveEdit}>{t('Lưu')}</Button>
        </DialogActions>
      </Dialog>

      <Dialog open={!!drafts} onClose={() => setDrafts(null)} fullWidth maxWidth="md">
        <DialogTitle>{t('Ca kiểm thử AI gợi ý')}</DialogTitle>
        <DialogContent>
          <Typography color="text.secondary" sx={{ mb: 1 }}>{t('Chọn những ca đúng với cách bạn dùng. Có thể sửa sau khi thêm.')}</Typography>
          {(drafts ?? []).map((d, i) => (
            <Stack key={d.id} direction="row" spacing={1} sx={{ py: 1, borderBottom: 1, borderColor: 'divider', alignItems: 'flex-start' }}>
              <Checkbox checked={d.pick} onChange={(e) => setDrafts(drafts!.map((x, j) => (j === i ? { ...x, pick: e.target.checked } : x)))} />
              <Box sx={{ minWidth: 0 }}>
                <Typography sx={{ whiteSpace: 'pre-wrap' }}>{d.prompt}</Typography>
                <Stack direction="row" spacing={0.5} useFlexGap sx={{ flexWrap: 'wrap', mt: 0.5 }}>{d.criteria.map((cr, k) => <Chip key={k} size="small" variant="outlined" label={cr} />)}</Stack>
              </Box>
            </Stack>
          ))}
        </DialogContent>
        <DialogActions sx={{ px: 3, pb: 2 }}>
          <Button color="secondary" onClick={() => setDrafts(null)}>{t('Huỷ')}</Button>
          <Button variant="contained" disabled={!drafts?.some((d) => d.pick)} onClick={accept}>{t('Thêm {n} ca', { n: drafts?.filter((d) => d.pick).length ?? 0 })}</Button>
        </DialogActions>
      </Dialog>
    </>
  )
}

function Detail({ id, onClose }: { id: number; onClose: () => void }) {
  const qc = useQueryClient()
  const { enqueueSnackbar } = useSnackbar()
  const { confirm, dialog } = useConfirm()
  const q = useQuery({ queryKey: ['improve-exp', id], queryFn: () => api.get<Experiment>(`/improve/experiments/${id}`) })
  const [open, setOpen] = useState<string | null>(null)
  const e = q.data
  const refresh = () => { qc.invalidateQueries({ queryKey: ['improve-exp', id] }); qc.invalidateQueries({ queryKey: ['improve-exps'] }); qc.invalidateQueries({ queryKey: ['improve-targets'] }) }

  const apply = async () => {
    if (!e) return
    if (e.verdict !== 'better' && !(await confirm(t('Áp dụng dù không rõ là tốt hơn?'), t('Điểm trên các ca giữ kín không tăng rõ rệt.')))) return
    try { await api.post(`/improve/experiments/${id}/apply`); enqueueSnackbar(t('Đã áp dụng bản cải tiến'), { variant: 'success' }) }
    catch (err) { enqueueSnackbar((err as Error).message, { variant: 'error' }) } finally { refresh() }
  }
  const revert = async (force = false) => {
    try { await api.post(`/improve/experiments/${id}/revert`, { force }); enqueueSnackbar(t('Đã đưa về bản cũ'), { variant: 'success' }) }
    catch (err) {
      const msg = (err as Error).message
      if (!force && msg.includes('sửa thêm') && (await confirm(t('Vẫn hoàn tác?'), msg))) return revert(true)
      if (force || !msg.includes('sửa thêm')) enqueueSnackbar(msg, { variant: 'error' })
    } finally { refresh() }
  }

  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="lg">
      {dialog}
      <DialogTitle>{t('Thí nghiệm #{id}', { id })}</DialogTitle>
      <DialogContent>
        {!e ? <LinearProgress /> : (
          <Stack spacing={2}>
            <Stack direction="row" spacing={1} sx={{ alignItems: 'center', flexWrap: 'wrap' }} useFlexGap>
              {VERDICT[e.verdict] && <SoftChip label={t(VERDICT[e.verdict][0])} color={VERDICT[e.verdict][1]} />}
              <Typography>{t('Điểm trên ca giữ kín: {a} → {b}', { a: pct(e.base_score), b: pct(e.cand_score) })}</Typography>
              {e.held_out.length === 0 && <Typography variant="caption">{t('(dưới 6 ca nên không có ca giữ kín; kết quả chỉ để tham khảo)')}</Typography>}
            </Stack>
            {e.change_note && <Alert severity="info">{e.change_note}</Alert>}
            {e.error && <Alert severity="error">{e.error}</Alert>}
            {e.candidate_text && e.base_text != null && (
              <>
                <Stack direction="row" sx={{ justifyContent: 'space-between' }}><Typography variant="subtitle2">{t('Bản cũ')}</Typography><Typography variant="subtitle2">{t('Bản cải tiến')}</Typography></Stack>
                <DiffView before={e.base_text} after={e.candidate_text} path="instructions.md" height={320} wrap />
              </>
            )}
            <Table size="small">
              <TableHead><TableRow><TableCell>{t('Ca')}</TableCell><TableCell>{t('Nhóm')}</TableCell><TableCell align="right">{t('Bản cũ')}</TableCell><TableCell align="right">{t('Bản mới')}</TableCell></TableRow></TableHead>
              <TableBody>
                {e.results.map((r) => {
                  const c = e.cases.find((x) => x.id === r.id)
                  return (
                    <Fragment key={r.id}>
                      <TableRow hover onClick={() => setOpen(open === r.id ? null : r.id)} sx={{ cursor: 'pointer' }}>
                        <TableCell sx={{ maxWidth: 420 }}><Typography noWrap>{c?.prompt}</Typography></TableCell>
                        <TableCell>{e.held_out.length === 0 ? '—' : r.held ? <SoftChip label={t('Giữ kín')} color="#B36AF7" /> : <SoftChip label={t('Luyện tập')} color="#5B6B79" />}</TableCell>
                        <TableCell align="right">{pct(r.base)}</TableCell>
                        <TableCell align="right" sx={{ color: r.regressed ? 'error.main' : undefined }}>{pct(r.cand)}{r.regressed ? ` · ${t('tụt')}` : ''}</TableCell>
                      </TableRow>
                      {open === r.id && (
                        <TableRow>
                          <TableCell colSpan={4}>
                            <Grid container spacing={2}>
                              {(['base', 'cand'] as const).map((side) => (
                                <Grid key={side} size={{ xs: 12, md: 6 }}>
                                  <Typography variant="subtitle2">{side === 'base' ? t('Bản cũ trả lời') : t('Bản mới trả lời')}</Typography>
                                  {(r[`${side}_note`]) && <Typography variant="caption" color="error.main" sx={{ display: 'block' }}>{r[`${side}_note`]}</Typography>}
                                  <Box sx={{ whiteSpace: 'pre-wrap', fontSize: 13, maxHeight: 240, overflow: 'auto', bgcolor: 'action.hover', p: 1, borderRadius: 1 }}>{r[`${side}_answer`] || '—'}</Box>
                                </Grid>
                              ))}
                            </Grid>
                          </TableCell>
                        </TableRow>
                      )}
                    </Fragment>
                  )
                })}
              </TableBody>
            </Table>
          </Stack>
        )}
      </DialogContent>
      <DialogActions sx={{ px: 3, pb: 2 }}>
        <Button color="secondary" onClick={onClose}>{t('Đóng')}</Button>
        {e?.status === 'applied' && <Button color="warning" variant="outlined" onClick={() => revert()}>{t('Hoàn tác')}</Button>}
        {e?.status === 'done' && e.candidate_text && e.verdict !== 'worse' && <Button variant="contained" onClick={apply}>{t('Áp dụng')}</Button>}
      </DialogActions>
    </Dialog>
  )
}

function Experiments({ kind, slug, cases }: { kind: Kind; slug: string; cases: number }) {
  const qc = useQueryClient()
  const { enqueueSnackbar } = useSnackbar()
  const [goal, setGoal] = useState('')
  const [detail, setDetail] = useState<number | null>(null)
  const list = useQuery({ queryKey: ['improve-exps', kind, slug], queryFn: () => api.get<Experiment[]>('/improve/experiments', { kind, slug }) })
  const running = (list.data ?? []).some((e) => e.status === 'running')
  const calls = cases * 4 + 1

  const start = async () => {
    try {
      await api.post('/improve/experiments', { kind, slug, goal })
      setGoal('')
      qc.invalidateQueries({ queryKey: ['improve-exps'] })
    } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) }
  }
  const cancel = async (id: number) => { await api.post(`/improve/experiments/${id}/cancel`); qc.invalidateQueries({ queryKey: ['improve-exps'] }) }
  const { confirm, dialog } = useConfirm()
  const remove = async (id: number, applied: boolean) => {
    if (!(await confirm(t('Xoá thí nghiệm #{n}?', { n: id }), applied ? t('Bản cải tiến vẫn được giữ, nhưng sau khi xoá sẽ không hoàn tác từ đây được nữa.') : ''))) return
    try { await api.del(`/improve/experiments/${id}`); qc.invalidateQueries({ queryKey: ['improve-exps'] }); qc.invalidateQueries({ queryKey: ['improve-targets'] }) }
    catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) }
  }

  return (
    <>
      <Stack spacing={1.5} sx={{ mb: 3 }}>
        <TextField size="small" label={t('Muốn cải thiện điều gì? (không bắt buộc)')} value={goal} onChange={(e) => setGoal(e.target.value)} placeholder={t('ví dụ: trả lời ngắn hơn, luôn hỏi lại khi thiếu thông tin')} />
        <Stack direction="row" spacing={2} sx={{ alignItems: 'center' }}>
          <Button variant="contained" sx={{ flexShrink: 0, whiteSpace: "nowrap" }} startIcon={<TrendUp size={16} color="currentColor" />} disabled={running || cases < 3} onClick={start}>{t('Chạy thí nghiệm')}</Button>
          <Typography variant="caption">{cases < 3 ? t('Cần ít nhất 3 ca kiểm thử') : t('Khoảng {n} lượt gọi model, chạy nền. Không thay đổi gì cho tới khi bạn bấm Áp dụng.', { n: calls })}</Typography>
        </Stack>
      </Stack>
      {(list.data ?? []).length === 0 ? <EmptyState title={t('Chưa có thí nghiệm')} /> : (
        <Stack spacing={1.5}>
          {(list.data ?? []).map((e) => (
            <Box key={e.id} sx={{ p: 2, border: 1, borderColor: 'divider', borderRadius: 2 }}>
              <Stack direction="row" spacing={1} sx={{ alignItems: 'center', flexWrap: 'wrap' }} useFlexGap>
                <Typography variant="h6">#{e.id}</Typography>
                <SoftChip label={t((STATUS[e.status] ?? [e.status])[0])} color={(STATUS[e.status] ?? ['', '#5B6B79'])[1]} />
                {VERDICT[e.verdict] && <SoftChip label={t(VERDICT[e.verdict][0])} color={VERDICT[e.verdict][1]} />}
                {e.base_score != null && <Typography>{pct(e.base_score)} → {pct(e.cand_score)}</Typography>}
                <Box sx={{ flex: 1 }} />
                <Typography variant="caption">{timeAgo(e.created_at)}</Typography>
                {e.status === 'running' ? <Button size="small" color="error" onClick={() => cancel(e.id)}>{t('Dừng')}</Button>
                  : <>
                    <Button size="small" onClick={() => setDetail(e.id)}>{t('Xem')}</Button>
                    <Tooltip title={t('Xoá')}><IconButton size="small" aria-label={t('Xoá')} onClick={() => remove(e.id, e.status === 'applied')}><Trash size={16} color="currentColor" /></IconButton></Tooltip>
                  </>}
              </Stack>
              {e.goal && <Typography variant="caption" sx={{ display: 'block', mt: 0.5 }}>{t('Mục tiêu: {g}', { g: e.goal })}</Typography>}
              {e.status === 'running' && <><LinearProgress sx={{ mt: 1 }} /><Typography variant="caption">{t(e.progress.replace(/ \d+\/\d+$/, ''))}{e.progress.match(/ \d+\/\d+$/)?.[0] ?? ''}</Typography></>}
              {e.change_note && e.status !== 'running' && <Typography variant="body2" color="text.secondary" sx={{ mt: 0.75 }}>{e.change_note}</Typography>}
              {e.error && <Typography variant="body2" color="error.main" sx={{ mt: 0.75 }}>{e.error}</Typography>}
              {e.applied_at && <Typography variant="caption" sx={{ display: 'block', mt: 0.5 }}>{t('Áp dụng lúc {x}', { x: new Date(e.applied_at * 1000).toLocaleString(locale()) })}</Typography>}
            </Box>
          ))}
        </Stack>
      )}
      {detail != null && <Detail id={detail} onClose={() => setDetail(null)} />}
      {dialog}
    </>
  )
}

export default function Improve() {
  const [params, setParams] = useSearchParams()
  const kind = params.get('kind') as Kind | null
  const slug = params.get('slug')
  const tab = params.get('tab') === 'runs' ? 1 : 0
  const targets = useQuery({ queryKey: ['improve-targets'], queryFn: () => api.get<Target[]>('/improve/targets') })
  const current = (targets.data ?? []).find((x) => x.kind === kind && x.slug === slug)
  const pick = (x: Target) => setParams({ kind: x.kind, slug: x.slug, ...(x.cases >= 3 ? { tab: 'runs' } : {}) })

  const group = (k: Kind, label: string) => {
    const rows = (targets.data ?? []).filter((x) => x.kind === k)
    return (
      <>
        <ListSubheader disableSticky sx={{ bgcolor: 'transparent', lineHeight: '32px' }}>{label}</ListSubheader>
        {rows.length === 0 && <Typography variant="caption" sx={{ px: 2, display: 'block' }}>{t('Chưa có')}</Typography>}
        {rows.map((x) => (
          <ListItemButton key={x.slug} selected={x.kind === kind && x.slug === slug} onClick={() => pick(x)} sx={{ borderRadius: 2 }}>
            <ListItemText primary={x.name} secondary={t('{n} ca kiểm thử', { n: x.cases })} slotProps={{ primary: { noWrap: true } }} />
            {x.last && VERDICT[x.last.verdict] && <Tooltip title={t('Thí nghiệm gần nhất')}><span><SoftChip label={t(x.last.status === 'applied' ? 'Đã áp dụng' : VERDICT[x.last.verdict][0])} color={x.last.status === 'applied' ? '#2CA87F' : VERDICT[x.last.verdict][1]} /></span></Tooltip>}
          </ListItemButton>
        ))}
      </>
    )
  }

  return (
    <>
      <PageHeader title={t('Tự cải tiến')} crumbs={[t('Năng lực')]} subtitle={t('Thử bản hướng dẫn tốt hơn cho trợ lý và kỹ năng, đo trên ca kiểm thử của bạn, chỉ áp dụng khi bạn đồng ý.')} />
      <Grid container spacing={3}>
        <Grid size={{ xs: 12, md: 4, lg: 3 }}>
          <MainCard content={false}><List sx={{ p: 1 }}>{group('agent', t('Trợ lý'))}{group('skill', t('Kỹ năng'))}</List></MainCard>
        </Grid>
        <Grid size={{ xs: 12, md: 8, lg: 9 }}>
          {!current || !kind || !slug ? (
            <MainCard>
              <EmptyState icon={<TrendUp size={28} color="currentColor" />} title={t('Chọn một trợ lý hoặc kỹ năng')}
                text={t('1. Viết vài ca kiểm thử: yêu cầu thật và điều câu trả lời tốt phải có. 2. Chạy thí nghiệm: AgentX đo bản hiện tại, viết bản tốt hơn từ những ca trượt, rồi đo lại trên cả những ca nó chưa từng thấy. 3. Xem khác biệt và bấm Áp dụng nếu thấy ổn; hoàn tác được.')} />
            </MainCard>
          ) : (
            <MainCard title={current.name}>
              <Tabs value={tab} onChange={(_, v) => setParams({ kind, slug, ...(v ? { tab: 'runs' } : {}) })} sx={{ mb: 2, borderBottom: 1, borderColor: 'divider' }}>
                <Tab label={t('Ca kiểm thử ({n})', { n: current.cases })} /><Tab label={t('Thí nghiệm')} />
              </Tabs>
              {tab === 0 ? <Cases kind={kind} slug={slug} /> : <Experiments kind={kind} slug={slug} cases={current.cases} />}
            </MainCard>
          )}
        </Grid>
      </Grid>
    </>
  )
}
