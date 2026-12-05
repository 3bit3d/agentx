// Create or edit a team: lead, members with their duty in this team, how the team works and how strict the lead is.
import {
  Alert, Autocomplete, Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, Divider, FormControlLabel, Grid,
  MenuItem, Slider, Stack, Switch, TextField, Typography,
} from '@mui/material'
import { useState } from 'react'
import type { Agent, Team, TeamMode } from '../../api/types'
import { AgentAvatar } from '../agents/AgentAvatar'
import { t } from '../../i18n'

export const EMPTY_TEAM: Team = {
  slug: '', name: '', description: '', lead: '', members: [], approve_plan: false, parallel: true, mode: 'auto',
  max_steps: 6, review: { enabled: true, min_score: 7, retries: 1 }, notes: '',
}

export const MODES: [TeamMode, string, string][] = [
  ['suggest', 'Chỉ đọc', 'Thành viên chỉ đọc, không ghi hay thay đổi gì'],
  ['auto', 'Tự động', 'Đọc và ghi trong bộ não, giao việc, lên lịch'],
  ['full', 'Toàn quyền', 'Thêm lệnh shell và công cụ rủi ro'],
]

export function TeamEditor({ team, agents, onClose, onSave }: {
  team: Team; agents: Agent[]; onClose: () => void; onSave: (t: Team) => Promise<void>
}) {
  const [v, setV] = useState<Team>(team)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const byId = new Map(agents.map((a) => [a.slug, a]))
  const others = v.members.filter((m) => m.agent !== v.lead)
  const set = (patch: Partial<Team>) => setV({ ...v, ...patch })

  const save = async () => {
    setErr('')
    if (!v.name.trim()) return setErr(t('Đội cần có tên'))
    if (!v.lead) return setErr(t('Chọn một trợ lý làm trưởng nhóm'))
    setBusy(true)
    try { await onSave(v) } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }

  const option = (slug: string, withRole = true) => {
    const a = byId.get(slug)
    return a ? (
      <Stack direction="row" spacing={1} sx={{ alignItems: 'center', minWidth: 0 }}>
        <AgentAvatar agent={a} size={24} /><Typography noWrap sx={{ flexShrink: 0, maxWidth: withRole ? undefined : 150 }}>{a.name}</Typography>
        {withRole && a.role && <Typography variant="caption" noWrap>· {a.role}</Typography>}
      </Stack>
    ) : slug
  }

  return (
    <Dialog open onClose={onClose} maxWidth="md" fullWidth>
      <DialogTitle>{team.slug ? t('Sửa đội {name}', { name: team.name }) : t('Tạo đội mới')}</DialogTitle>
      <DialogContent dividers>
        {agents.length < 2 && <Alert severity="info" sx={{ mb: 2 }}>{t('Một đội cần ít nhất 2 trợ lý. Tạo thêm trợ lý ở trang Trợ lý & Quy trình.')}</Alert>}
        <Grid container spacing={2}>
          <Grid size={{ xs: 12, sm: 6 }}>
            <TextField label={t('Tên đội')} fullWidth required value={v.name} onChange={(e) => set({ name: e.target.value })} disabled={!!team.slug} />
          </Grid>
          <Grid size={{ xs: 12, sm: 6 }}>
            <TextField select label={t('Trưởng nhóm')} fullWidth required value={v.lead}
              helperText={t('Lập kế hoạch, chấm từng bước và viết kết quả cuối')}
              onChange={(e) => set({ lead: e.target.value, members: v.members.filter((m) => m.agent !== e.target.value) })}>
              {agents.map((a) => <MenuItem key={a.slug} value={a.slug}>{option(a.slug)}</MenuItem>)}
            </TextField>
          </Grid>
          <Grid size={12}>
            <TextField label={t('Mô tả')} fullWidth value={v.description} onChange={(e) => set({ description: e.target.value })}
              placeholder={t('Đội này làm gì, ví dụ: viết và kiểm tra nội dung marketing')} />
          </Grid>
          <Grid size={12}>
            <Autocomplete multiple options={agents.map((a) => a.slug).filter((s) => s !== v.lead)} value={others.map((m) => m.agent)}
              getOptionLabel={(s) => byId.get(s)?.name ?? s} renderOption={(props, s) => <li {...props} key={s}>{option(s)}</li>}
              onChange={(_, slugs) => set({ members: slugs.map((s) => others.find((m) => m.agent === s) ?? { agent: s, duty: '' }) })}
              noOptionsText={t('Không còn trợ lý nào')}
              renderInput={(p) => <TextField {...p} label={t('Thành viên')} placeholder={t('Chọn trợ lý')} />} />
          </Grid>
          {others.length > 0 && (
            <Grid size={12}>
              <Stack spacing={1}>
                <Typography variant="caption">{t('Việc của từng người trong đội (không bắt buộc, trưởng nhóm dựa vào đây để chia việc)')}</Typography>
                {others.map((m) => (
                  <Stack key={m.agent} direction="row" spacing={1.5} sx={{ alignItems: 'center' }}>
                    <Box sx={{ width: { xs: 140, sm: 190 }, flexShrink: 0, minWidth: 0 }}>{option(m.agent, false)}</Box>
                    <TextField size="small" fullWidth value={m.duty} placeholder={byId.get(m.agent)?.role || t('Ví dụ: tìm số liệu, viết nháp, soát lỗi')}
                      onChange={(e) => set({ members: v.members.map((x) => (x.agent === m.agent ? { ...x, duty: e.target.value } : x)) })} />
                  </Stack>
                ))}
              </Stack>
            </Grid>
          )}
        </Grid>

        <Divider sx={{ my: 2.5 }} />
        <Typography variant="h5" sx={{ mb: 1.5 }}>{t('Cách đội làm việc')}</Typography>
        <Grid container spacing={2}>
          <Grid size={{ xs: 12, sm: 6 }}>
            <TextField select fullWidth label={t('Quyền của thành viên')} value={v.mode} onChange={(e) => set({ mode: e.target.value as TeamMode })}
              helperText={t(MODES.find((m) => m[0] === v.mode)![2])}>
              {MODES.map(([k, l]) => <MenuItem key={k} value={k}>{t(l)}</MenuItem>)}
            </TextField>
          </Grid>
          <Grid size={{ xs: 12, sm: 6 }}>
            <TextField type="number" fullWidth label={t('Tối đa số bước')} value={v.max_steps}
              slotProps={{ htmlInput: { min: 1, max: 10 } }} helperText={t('Trưởng nhóm không chia quá số bước này')}
              onChange={(e) => set({ max_steps: Math.min(10, Math.max(1, Number(e.target.value) || 1)) })} />
          </Grid>
          <Grid size={{ xs: 12, sm: 6 }}>
            <FormControlLabel control={<Switch checked={v.approve_plan} onChange={(e) => set({ approve_plan: e.target.checked })} />}
              label={<Box><Typography>{t('Bạn duyệt kế hoạch trước')}</Typography><Typography variant="caption">{t('Dừng lại sau khi trưởng nhóm chia việc để bạn xem, sửa hoặc huỷ')}</Typography></Box>} />
          </Grid>
          <Grid size={{ xs: 12, sm: 6 }}>
            <FormControlLabel control={<Switch checked={v.parallel} onChange={(e) => set({ parallel: e.target.checked })} />}
              label={<Box><Typography>{t('Làm song song')}</Typography><Typography variant="caption">{t('Các bước không phụ thuộc nhau chạy cùng lúc (tối đa 3)')}</Typography></Box>} />
          </Grid>
          <Grid size={12}>
            <FormControlLabel control={<Switch checked={v.review.enabled} onChange={(e) => set({ review: { ...v.review, enabled: e.target.checked } })} />}
              label={<Box><Typography>{t('Trưởng nhóm chấm từng bước')}</Typography><Typography variant="caption">{t('Bước dưới điểm đạt được làm lại kèm nhận xét; vẫn chưa đạt thì cả việc chờ bạn duyệt')}</Typography></Box>} />
          </Grid>
          {v.review.enabled && (
            <>
              <Grid size={{ xs: 12, sm: 6 }}>
                <Typography variant="caption">{t('Điểm đạt: {n}/10', { n: v.review.min_score })}</Typography>
                <Slider min={1} max={10} step={1} marks value={v.review.min_score} valueLabelDisplay="auto"
                  onChange={(_, n) => set({ review: { ...v.review, min_score: n as number } })} />
              </Grid>
              <Grid size={{ xs: 12, sm: 6 }}>
                <TextField select fullWidth label={t('Số lần làm lại tối đa')} value={v.review.retries}
                  onChange={(e) => set({ review: { ...v.review, retries: Number(e.target.value) } })}>
                  {[0, 1, 2, 3].map((n) => <MenuItem key={n} value={n}>{n === 0 ? t('Không làm lại') : t('{n} lần', { n })}</MenuItem>)}
                </TextField>
              </Grid>
            </>
          )}
          <Grid size={12}>
            <TextField label={t('Ghi chú cho trưởng nhóm')} fullWidth multiline minRows={2} value={v.notes} onChange={(e) => set({ notes: e.target.value })}
              placeholder={t('Ví dụ: luôn có một bước kiểm tra số liệu; viết bằng giọng thân thiện')} />
          </Grid>
        </Grid>
        {err && <Alert severity="error" sx={{ mt: 2 }}>{err}</Alert>}
      </DialogContent>
      <DialogActions sx={{ px: 3, py: 2 }}>
        <Button color="secondary" onClick={onClose}>{t('Huỷ')}</Button>
        <Button variant="contained" onClick={save} disabled={busy}>{t('Lưu')}</Button>
      </DialogActions>
    </Dialog>
  )
}
