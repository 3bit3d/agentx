// A chatbot's settings: which agent speaks, what it may read, its rules and when it hands over.
import {
  Alert, Autocomplete, Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, Divider, FormControlLabel, Grid,
  MenuItem, Stack, Switch, TextField, Typography,
} from '@mui/material'
import { useState } from 'react'
import type { Agent, BotConfig, Chatbot } from '../../api/types'
import { t } from '../../i18n'

export function BotEditor({ bot, agents, defaults, onClose, onSave }: {
  bot: Partial<Chatbot>; agents: Agent[]; defaults: BotConfig; onClose: () => void; onSave: (b: Partial<Chatbot>) => Promise<void>
}) {
  const [v, setV] = useState<Partial<Chatbot> & { config: BotConfig }>({ name: '', agent: agents[0]?.slug ?? '', enabled: false, ...bot, config: { ...defaults, ...bot.config, hours: { ...defaults.hours, ...bot.config?.hours } } })
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const c = v.config
  const set = (patch: Partial<BotConfig>) => setV({ ...v, config: { ...c, ...patch } })
  const save = async () => {
    setErr('')
    if (!v.name?.trim()) return setErr(t('Chatbot cần có tên'))
    setBusy(true)
    try { await onSave(v) } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  const chips = (key: 'knowledge' | 'banned_topics' | 'handoff_keywords', label: string, help: string, options: string[] = []) => (
    <Autocomplete multiple freeSolo options={options} value={c[key]} onChange={(_, val) => set({ [key]: val as string[] })}
      renderInput={(p) => <TextField {...p} label={t(label)} helperText={t(help)} placeholder={t('Gõ rồi Enter')} />} />
  )
  const num = (key: 'max_chars' | 'quiet_seconds' | 'yield_minutes' | 'rate_per_hour', label: string, help: string) => (
    <TextField type="number" fullWidth label={t(label)} helperText={t(help)} value={c[key]}
      onChange={(e) => set({ [key]: Number(e.target.value) || 0 })} />
  )
  return (
    <Dialog open onClose={onClose} maxWidth="md" fullWidth>
      <DialogTitle>{bot.id ? t('Sửa chatbot {name}', { name: bot.name ?? '' }) : t('Tạo chatbot')}</DialogTitle>
      <DialogContent dividers>
        <Grid container spacing={2}>
          <Grid size={{ xs: 12, sm: 6 }}>
            <TextField fullWidth required label={t('Tên bot')} value={v.name} onChange={(e) => setV({ ...v, name: e.target.value })}
              helperText={t('Khách thấy tên này, ví dụ: Trợ lý cửa hàng Mai')} />
          </Grid>
          <Grid size={{ xs: 12, sm: 6 }}>
            <TextField select fullWidth label={t('Tính cách lấy từ trợ lý')} value={v.agent ?? ''} onChange={(e) => setV({ ...v, agent: e.target.value })}
              helperText={t('Lời dặn của trợ lý này là giọng văn và hiểu biết về cửa hàng')}>
              <MenuItem value="">{t('Không dùng trợ lý (nhân viên bán hàng lịch sự)')}</MenuItem>
              {agents.map((a) => <MenuItem key={a.slug} value={a.slug}>{a.name}{a.role ? ` · ${a.role}` : ''}</MenuItem>)}
            </TextField>
          </Grid>
          <Grid size={12}>
            {chips('knowledge', 'Tài liệu bot được đọc', 'Thư mục trong bộ não, ví dụ wiki, sources/san-pham. Bot không bao giờ đọc trí nhớ, trợ lý, quy trình của bạn.', ['wiki', 'sources'])}
          </Grid>
          <Grid size={12}>
            <TextField fullWidth multiline minRows={3} label={t('Quy tắc riêng')} value={c.instructions} onChange={(e) => set({ instructions: e.target.value })}
              placeholder={t('Ví dụ: Xưng "em", gọi khách là "anh/chị". Luôn hỏi số điện thoại trước khi báo phí ship. Không hứa giao trong ngày.')} />
          </Grid>
          <Grid size={{ xs: 12, sm: 6 }}>
            <TextField fullWidth label={t('Lời chào')} value={c.greeting} onChange={(e) => set({ greeting: e.target.value })}
              helperText={t('Hiện đầu khung chat trên website')} />
          </Grid>
          <Grid size={{ xs: 12, sm: 6 }}>
            <TextField select fullWidth label={t('Cuộc trò chuyện mới::bot')} value={c.mode} onChange={(e) => set({ mode: e.target.value as BotConfig['mode'] })}
              helperText={c.mode === 'ai' ? t('Bot tự gửi câu trả lời') : t('Bot viết sẵn, bạn duyệt từng tin rồi mới gửi')}>
              <MenuItem value="ai">{t('Bot tự trả lời')}</MenuItem>
              <MenuItem value="draft">{t('Bot soạn nháp, bạn duyệt')}</MenuItem>
            </TextField>
          </Grid>
        </Grid>

        <Divider sx={{ my: 2.5 }} />
        <Typography variant="h5" sx={{ mb: 1.5 }}>{t('Giới hạn và chuyển cho người')}</Typography>
        <Grid container spacing={2}>
          <Grid size={12}>{chips('banned_topics', 'Chủ đề bot không bàn', 'Ví dụ: chính trị, giá của đối thủ, giảm giá ngoài chương trình')}</Grid>
          <Grid size={{ xs: 12, sm: 6 }}>{chips('handoff_keywords', 'Từ khoá gọi nhân viên', 'Khách gõ một trong các từ này thì bot chuyển cho bạn ngay')}</Grid>
          <Grid size={{ xs: 12, sm: 6 }}>
            <TextField fullWidth label={t('Tin báo khi chuyển cho người')} value={c.handoff_message} onChange={(e) => set({ handoff_message: e.target.value })}
              helperText={t('Bot cũng tự chuyển khi khách bực, đòi hoàn tiền hoặc bot thiếu thông tin')} />
          </Grid>
          <Grid size={{ xs: 12, sm: 6 }}>{num('max_chars', 'Độ dài tối đa (ký tự)', 'Câu trả lời dài hơn bị cắt ở cuối câu')}</Grid>
          <Grid size={{ xs: 12, sm: 6 }}>{num('rate_per_hour', 'Tối đa tin bot gửi mỗi giờ cho một khách', 'Vượt mức thì dừng và báo bạn, chặn spam tốn tiền')}</Grid>
          <Grid size={{ xs: 12, sm: 6 }}>{num('quiet_seconds', 'Chờ khách gõ xong (giây)', 'Khách nhắn nhiều tin liền nhau thì bot trả lời một lần')}</Grid>
          <Grid size={{ xs: 12, sm: 6 }}>{num('yield_minutes', 'Bot nhường bạn (phút)', 'Khi bạn nhắn khách hoặc bot chuyển nhân viên, bot đứng ngoài cuộc đó chừng này phút rồi tự trả lời lại')}</Grid>
        </Grid>

        <Divider sx={{ my: 2.5 }} />
        <FormControlLabel control={<Switch checked={c.hours.enabled} onChange={(e) => set({ hours: { ...c.hours, enabled: e.target.checked } })} />}
          label={<Box><Typography>{t('Chỉ trả lời trong giờ làm việc')}</Typography><Typography variant="caption">{t('Ngoài giờ, bot gửi tin báo vắng một lần rồi để cuộc trò chuyện chờ bạn')}</Typography></Box>} />
        {c.hours.enabled && (
          <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2} sx={{ mt: 1.5 }}>
            <TextField type="time" label={t('Từ')} value={c.hours.from} onChange={(e) => set({ hours: { ...c.hours, from: e.target.value } })} slotProps={{ inputLabel: { shrink: true } }} />
            <TextField type="time" label={t('Đến')} value={c.hours.to} onChange={(e) => set({ hours: { ...c.hours, to: e.target.value } })} slotProps={{ inputLabel: { shrink: true } }} />
            <TextField fullWidth label={t('Tin báo ngoài giờ')} value={c.hours.away_message} onChange={(e) => set({ hours: { ...c.hours, away_message: e.target.value } })} />
          </Stack>
        )}
        <Divider sx={{ my: 2.5 }} />
        <FormControlLabel control={<Switch checked={!!v.enabled} onChange={(e) => setV({ ...v, enabled: e.target.checked })} />}
          label={<Box><Typography>{t('Bật bot')}</Typography><Typography variant="caption">{t('Nên bấm "Thử" để nói chuyện với bot trước khi bật')}</Typography></Box>} />
        {err && <Alert severity="error" sx={{ mt: 2 }}>{err}</Alert>}
      </DialogContent>
      <DialogActions sx={{ px: 3, py: 2 }}>
        <Button color="secondary" onClick={onClose}>{t('Huỷ')}</Button>
        <Button variant="contained" onClick={save} disabled={busy}>{t('Lưu')}</Button>
      </DialogActions>
    </Dialog>
  )
}
