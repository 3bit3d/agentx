// Create or edit an agent: identity, model and skills, avatar, budget and the judge that scores its tasks.
import {
  Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, Divider, FormControlLabel, Grid, InputAdornment,
  MenuItem, Slider, Stack, Switch, TextField, Typography,
} from '@mui/material'
import { useQuery } from '@tanstack/react-query'
import { useSnackbar } from 'notistack'
import { Gallery } from 'iconsax-react'
import { useRef, useState } from 'react'
import { api, http } from '../../api/client'
import type { Agent, Provider, Skill } from '../../api/types'
import { AgentAvatar } from './AgentAvatar'
import { t } from '../../i18n'

export const EMPTY_AGENT: Agent = {
  slug: '', name: '', role: '', model: '', color: '#4680FF', skills: [], prompt: '', avatar: '',
  budget: { daily_tokens: 0, monthly_usd: 0 }, judge: { enabled: true, min_score: 6, retry: false, auto_approve: false },
  auto: { enabled: false, every_hours: 24, focus: '' },
}
const COLORS = ['#4680FF', '#2CA87F', '#E58A00', '#DC2626', '#B36AF7', '#3EC9D6', '#5B6B79']
const EMOJIS = ['🤖', '🦊', '🦉', '🐙', '🧠', '📈', '🔎', '✍️', '💼', '🛠️', '🎨', '📚']

function Section({ title, text }: { title: string; text?: string }) {
  return (
    <Grid size={12}>
      <Divider sx={{ my: 0.5 }} />
      <Typography variant="h6" sx={{ mt: 1.5 }}>{title}</Typography>
      {text && <Typography variant="caption">{text}</Typography>}
    </Grid>
  )
}

function ModelSelect({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const { data } = useQuery({ queryKey: ['models'], queryFn: () => api.get<{ providers: Provider[] }>('/models') })
  const options = (data?.providers ?? []).filter((p) => p.ready).flatMap((p) => [...p.models, ...p.custom_models].map((m) => ({ v: `${p.id}:${m}`, l: `${p.name} · ${m}` })))
  return (
    <TextField select fullWidth label={t('Model riêng')} value={value} onChange={(e) => onChange(e.target.value)} helperText={t('Để trống = dùng model chính')}>
      <MenuItem value="">{t('Model chính (mặc định)')}</MenuItem>
      {options.map((o) => <MenuItem key={o.v} value={o.v}>{o.l}</MenuItem>)}
    </TextField>
  )
}

/** Mount with a ``key`` per agent: the form copies ``value`` once and edits its own copy. */
export function AgentEditor({ value, onClose, onSaved }: { value: Agent; onClose: () => void; onSaved: (a: Agent) => void }) {
  const { enqueueSnackbar } = useSnackbar()
  const [edit, setEdit] = useState<Agent>(() => ({ ...EMPTY_AGENT, ...value }))
  const [saving, setSaving] = useState(false)
  const file = useRef<HTMLInputElement>(null)
  const skills = useQuery({ queryKey: ['skills'], queryFn: () => api.get<Skill[]>('/skills') })

  const set = (patch: Partial<Agent>) => setEdit({ ...edit, ...patch })
  const auto = edit.auto ?? { enabled: false, every_hours: 24, focus: '' }
  const upload = async (files: FileList | null) => {
    if (!files?.[0]) return
    const form = new FormData()
    form.append('folder', 'agents/avatars')
    form.append('files', files[0])
    try {
      const res = await http.post<{ path: string }[]>('/files/upload', form)
      set({ avatar: res.data[0].path })
    } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) }
  }
  const save = async () => {
    if (!edit.name.trim()) { enqueueSnackbar(t('Hãy đặt tên cho trợ lý'), { variant: 'warning' }); return }
    setSaving(true)
    try {
      const saved = await api.post<Agent>('/agents', edit)
      onSaved(saved)
    } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) } finally { setSaving(false) }
  }

  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="md">
      <DialogTitle>{edit.slug ? t('Sửa {name}', { name: edit.name }) : t('Trợ lý mới')}</DialogTitle>
      <DialogContent>
        <Grid container spacing={2} sx={{ mt: 0.5 }}>
          <Grid size={{ xs: 12, sm: 6 }}><TextField fullWidth label={t('Tên')} value={edit.name} onChange={(e) => set({ name: e.target.value })} /></Grid>
          <Grid size={{ xs: 12, sm: 6 }}><TextField fullWidth label={t('Vai trò')} value={edit.role} onChange={(e) => set({ role: e.target.value })} /></Grid>
          <Grid size={{ xs: 12, sm: 6 }}><ModelSelect value={edit.model} onChange={(v) => set({ model: v })} /></Grid>
          <Grid size={{ xs: 12, sm: 6 }}>
            <TextField select fullWidth label={t('Kỹ năng được dùng')} slotProps={{ select: { multiple: true } }} value={edit.skills} onChange={(e) => set({ skills: e.target.value as unknown as string[] })} helperText={t('Để trống = mọi kỹ năng')}>
              {(skills.data ?? []).map((s) => <MenuItem key={s.slug} value={s.slug}>{s.name}</MenuItem>)}
            </TextField>
          </Grid>
          <Grid size={12}><TextField fullWidth multiline minRows={6} label={t('Hướng dẫn (system prompt)')} value={edit.prompt} onChange={(e) => set({ prompt: e.target.value })} /></Grid>

          <Section title={t('Hình đại diện')} text={t('Chọn emoji, tải ảnh lên, hoặc để trống để dùng chữ cái đầu trên nền màu.')} />
          <Grid size={12}>
            <Stack direction="row" spacing={2} sx={{ alignItems: 'center' }}>
              <AgentAvatar agent={edit} size={64} />
              <Box sx={{ flex: 1 }}>
                <Stack direction="row" spacing={0.5} useFlexGap sx={{ flexWrap: 'wrap', mb: 1 }}>
                  {EMOJIS.map((e) => (
                    <Box key={e} onClick={() => set({ avatar: e })} sx={{
                      width: 36, height: 36, display: 'grid', placeItems: 'center', fontSize: 20, borderRadius: 2, cursor: 'pointer',
                      border: 1, borderColor: edit.avatar === e ? 'primary.main' : 'divider', bgcolor: edit.avatar === e ? 'action.selected' : 'transparent',
                    }}>{e}</Box>
                  ))}
                </Stack>
                <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
                  <input ref={file} type="file" accept="image/*" hidden onChange={(e) => { upload(e.target.files); e.target.value = '' }} />
                  <Button size="small" variant="outlined" startIcon={<Gallery size={16} color="currentColor" />} onClick={() => file.current?.click()}>{t('Tải ảnh lên')}</Button>
                  {edit.avatar && <Button size="small" color="secondary" onClick={() => set({ avatar: '' })}>{t('Bỏ hình')}</Button>}
                  <Box sx={{ flex: 1 }} />
                  {COLORS.map((c) => (
                    <Box key={c} onClick={() => set({ color: c })} sx={{ width: 22, height: 22, borderRadius: '50%', bgcolor: c, cursor: 'pointer', outline: edit.color === c ? '2px solid' : 'none', outlineColor: c, outlineOffset: 2 }} />
                  ))}
                </Stack>
              </Box>
            </Stack>
          </Grid>

          <Section title={t('Ngân sách')} text={t('Hết hạn mức thì trợ lý dừng nhận việc và báo vào hộp thông báo. Để 0 là không giới hạn.')} />
          <Grid size={{ xs: 12, sm: 6 }}>
            <TextField fullWidth type="number" label={t('Token mỗi ngày')} value={edit.budget.daily_tokens || ''} placeholder={t('Không giới hạn')}
              onChange={(e) => set({ budget: { ...edit.budget, daily_tokens: Math.max(0, Number(e.target.value) || 0) } })}
              slotProps={{ input: { endAdornment: <InputAdornment position="end">{t('token')}</InputAdornment> }, htmlInput: { min: 0, step: 1000 } }} />
          </Grid>
          <Grid size={{ xs: 12, sm: 6 }}>
            <TextField fullWidth type="number" label={t('Chi phí mỗi tháng')} value={edit.budget.monthly_usd || ''} placeholder={t('Không giới hạn')}
              onChange={(e) => set({ budget: { ...edit.budget, monthly_usd: Math.max(0, Number(e.target.value) || 0) } })}
              slotProps={{ input: { startAdornment: <InputAdornment position="start">$</InputAdornment> }, htmlInput: { min: 0, step: 0.5 } }} />
          </Grid>

          <Section title={t('Chấm điểm nhiệm vụ')} text={t('Sau mỗi nhiệm vụ, model nền chấm kết quả theo thang 1–10 (đúng mục tiêu, chính xác, đầy đủ, rõ ràng). Điểm thấp kèm bài học rút ra.')} />
          <Grid size={12}>
            <FormControlLabel control={<Switch checked={edit.judge.enabled} onChange={(e) => set({ judge: { ...edit.judge, enabled: e.target.checked } })} />} label={t('Bật chấm điểm')} />
          </Grid>
          {edit.judge.enabled && (
            <>
              <Grid size={{ xs: 12, sm: 6 }}>
                <Typography variant="body2" sx={{ mb: 0.5 }}>{t('Điểm đạt:')} <b>{edit.judge.min_score}/10</b></Typography>
                <Slider value={edit.judge.min_score} min={1} max={10} step={1} marks onChange={(_, v) => set({ judge: { ...edit.judge, min_score: v as number } })} />
              </Grid>
              <Grid size={{ xs: 12, sm: 6 }}>
                <Stack>
                  <FormControlLabel control={<Switch checked={edit.judge.retry} onChange={(e) => set({ judge: { ...edit.judge, retry: e.target.checked } })} />}
                    label={<Box><Typography variant="body2">{t('Làm lại một lần khi điểm thấp')}</Typography><Typography variant="caption">{t('Gửi kèm nhận xét để trợ lý sửa')}</Typography></Box>} />
                  <FormControlLabel control={<Switch checked={edit.judge.auto_approve} onChange={(e) => set({ judge: { ...edit.judge, auto_approve: e.target.checked } })} />}
                    label={<Box><Typography variant="body2">{t('Tự duyệt khi đạt điểm')}</Typography><Typography variant="caption">{t('Nhiệm vụ đạt chuyển thẳng sang Xong')}</Typography></Box>} />
                </Stack>
              </Grid>
            </>
          )}

          <Section title={t('Chế độ tự làm việc')} text={t('Cứ vài giờ trợ lý tự xem bộ não và bảng việc, chọn một việc hữu ích trong vai trò của mình để làm hoặc đưa lên bảng việc, rồi báo vào hộp thông báo. Trợ lý không nhắn cho ai, không xoá, không tiêu tiền.')} />
          <Grid size={{ xs: 12, sm: 5 }}>
            <FormControlLabel control={<Switch checked={!!auto.enabled} onChange={(e) => set({ auto: { ...auto, enabled: e.target.checked } })} />} label={t('Bật tự làm việc')} />
          </Grid>
          {auto.enabled && (
            <>
              <Grid size={{ xs: 12, sm: 7 }}>
                <TextField select fullWidth size="small" label={t('Bao lâu một lần')} value={auto.every_hours} onChange={(e) => set({ auto: { ...auto, every_hours: Number(e.target.value) } })}>
                  {[2, 4, 6, 12, 24, 48, 168].map((h) => <MenuItem key={h} value={h}>{h === 168 ? t('Mỗi tuần') : h === 24 ? t('Mỗi ngày') : h === 48 ? t('Hai ngày một lần') : t('Mỗi {n} giờ', { n: h })}</MenuItem>)}
                </TextField>
              </Grid>
              <Grid size={12}>
                <TextField fullWidth multiline minRows={2} label={t('Tập trung vào (không bắt buộc)')} value={auto.focus} placeholder={t('Ví dụ: theo dõi giá đối thủ, cập nhật wiki sản phẩm')}
                  onChange={(e) => set({ auto: { ...auto, focus: e.target.value } })} slotProps={{ htmlInput: { maxLength: 500 } }} />
              </Grid>
            </>
          )}
        </Grid>
      </DialogContent>
      <DialogActions sx={{ px: 3, pb: 2 }}>
        <Button color="secondary" onClick={onClose}>{t('Huỷ')}</Button>
        <Button variant="contained" onClick={save} disabled={saving}>{t('Lưu')}</Button>
      </DialogActions>
    </Dialog>
  )
}
