// Auto model routing: a quick model for small talk, the main model for normal work, a strong one for hard work.
import { Alert, Box, Button, MenuItem, Stack, Switch, TextField, Typography } from '@mui/material'
import { useSnackbar } from 'notistack'
import { Routing } from 'iconsax-react'
import { useEffect, useState } from 'react'
import { api } from '../api/client'
import type { Provider } from '../api/types'
import { t } from '../i18n'
import ModelInput from './ModelInput'
import { IconBox, MainCard, SoftChip } from './ui'

export type RoutingConf = { enabled: boolean; fast: string; deep: string }
const modelsOf = (p?: Provider) => (p ? [...new Set([...p.custom_models, ...p.models])] : [])

function TierPicker({ label, hint, value, providers, onChange }: {
  label: string; hint: string; value: string; providers: Provider[]; onChange: (v: string) => void
}) {
  const [prov, model] = value ? [value.split(':')[0], value.slice(value.indexOf(':') + 1)] : ['', '']
  const p = providers.find((x) => x.id === prov)
  return (
    <Box>
      <Typography sx={{ fontWeight: 600 }}>{label}</Typography>
      <Typography variant="caption" color="text.secondary" component="div" sx={{ mb: 1 }}>{hint}</Typography>
      <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1.5}>
        <TextField select fullWidth size="small" label={t('Nhà cung cấp')} value={prov} slotProps={{ select: { displayEmpty: true }, inputLabel: { shrink: true } }}
          onChange={(e) => { const np = providers.find((x) => x.id === e.target.value); onChange(e.target.value ? `${e.target.value}:${modelsOf(np)[0] ?? ''}` : '') }}>
          <MenuItem value="">{t('Dùng model chính')}</MenuItem>
          {providers.map((x) => <MenuItem key={x.id} value={x.id}>{t(x.name)}{!x.ready && ` · ${t('chưa sẵn sàng')}`}</MenuItem>)}
        </TextField>
        {prov && <ModelInput options={modelsOf(p)} value={model} onChange={(m) => onChange(`${prov}:${m}`)} />}
      </Stack>
    </Box>
  )
}

const TIER: Record<string, string> = { fast: 'Nhanh', main: 'Chính', deep: 'Mạnh' }

export default function RoutingCard({ value, providers, onSaved }: { value: RoutingConf; providers: Provider[]; onSaved: () => void }) {
  const { enqueueSnackbar } = useSnackbar()
  const [v, setV] = useState(value)
  useEffect(() => setV(value), [value])
  const [sample, setSample] = useState('')
  const [tried, setTried] = useState<{ tier: string; model: string } | null>(null)
  const dirty = JSON.stringify(v) !== JSON.stringify(value)
  const save = async () => {
    try {
      await api.put('/models/routing', v)
      enqueueSnackbar(t('Đã lưu'), { variant: 'success' })
      onSaved()
    } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) }
  }
  const tryIt = async () => { if (sample.trim()) setTried(await api.post('/models/routing/try', { text: sample })) }

  return (
    <MainCard>
      <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center', mb: 2 }}>
        <IconBox color="#7265E6"><Routing size={20} color="currentColor" variant="Bulk" /></IconBox>
        <Box sx={{ flex: 1 }}>
          <Typography variant="h5">{t('Tự chọn model theo câu hỏi')}</Typography>
          <Typography variant="caption">{t('Câu ngắn, chào hỏi dùng model nhanh; việc khó như phân tích, lập kế hoạch, viết code dùng model mạnh; còn lại dùng model chính. Cuộc trò chuyện hay trợ lý đã chọn model riêng thì giữ nguyên.')}</Typography>
        </Box>
        <Switch checked={v.enabled} onChange={(e) => setV({ ...v, enabled: e.target.checked })} slotProps={{ input: { 'aria-label': t('Bật tự chọn model') } }} />
      </Stack>
      {v.enabled && (
        <Stack spacing={2}>
          <TierPicker label={t('Model nhanh')} hint={t('Chào hỏi, câu ngắn, tra cứu một dòng. Nên chọn model rẻ và nhanh.')} value={v.fast} providers={providers} onChange={(fast) => setV({ ...v, fast })} />
          <TierPicker label={t('Model mạnh')} hint={t('Phân tích, kế hoạch, viết code, câu hỏi dài, cuộc trò chuyện gắn dự án code.')} value={v.deep} providers={providers} onChange={(deep) => setV({ ...v, deep })} />
          <Stack direction="row" spacing={1}>
            <TextField size="small" fullWidth label={t('Thử một câu')} value={sample} onChange={(e) => { setSample(e.target.value); setTried(null) }}
              onKeyDown={(e) => { if (e.key === 'Enter') tryIt() }} />
            <Button variant="outlined" onClick={tryIt} disabled={!sample.trim() || dirty}>{t('Thử')}</Button>
          </Stack>
          {tried && <Alert severity="info" icon={false}><SoftChip label={t(TIER[tried.tier] ?? tried.tier)} color="#7265E6" /> {tried.model}</Alert>}
        </Stack>
      )}
      <Button variant="contained" sx={{ mt: 2 }} disabled={!dirty} onClick={save}>{t('Lưu')}</Button>
    </MainCard>
  )
}
