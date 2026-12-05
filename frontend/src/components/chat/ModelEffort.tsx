// Composer button: which model answers in this chat and how hard it thinks. Empty = the default from the Models page.
import { Box, Button, Chip, MenuItem, Popover, Stack, TextField, ToggleButton, ToggleButtonGroup, Typography } from '@mui/material'
import { useQuery } from '@tanstack/react-query'
import { Cpu } from 'iconsax-react'
import { useEffect, useState } from 'react'
import { api } from '../../api/client'
import type { ModelChoice, Provider } from '../../api/types'
import { t } from '../../i18n'
import { modelsOf } from '../../pages/Models'
import ModelInput from '../ModelInput'

export interface ModelPick { model: string | null; effort: string }
interface ModelsResp { providers: Provider[]; main: ModelChoice }

export const EFFORT_LABEL: Record<string, string> = { '': 'Tự động', low: 'Thấp', medium: 'Vừa', high: 'Cao', xhigh: 'Rất cao', max: 'Tối đa' }
const EFFORT_HINT: Record<string, string> = {
  '': 'Để model tự chọn mức mặc định',
  low: 'Nhanh, ít tốn: câu hỏi đơn giản',
  medium: 'Cân bằng tốc độ và chất lượng',
  high: 'Suy nghĩ kỹ hơn: việc khó, lập trình',
  xhigh: 'Rất kỹ: việc nhiều bước, lâu hơn',
  max: 'Hết mức: chậm và tốn nhất',
}

/** `inherited`: the assistant's own model (provider:model), used when the chat has no model of its own. */
export default function ModelEffort({ value, onChange, inherited }: { value: ModelPick; onChange: (v: ModelPick) => void; inherited?: string }) {
  const { data } = useQuery({ queryKey: ['models'], queryFn: () => api.get<ModelsResp>('/models'), staleTime: 60_000 })
  const [anchor, setAnchor] = useState<HTMLElement | null>(null)
  const split = (spec: string | null) => (spec && spec.includes(':') ? spec.split(/:(.*)/s).slice(0, 2) : null)
  const current = split(value.model) ?? split(inherited ?? null)
  const [provider, setProvider] = useState('')
  const [model, setModel] = useState('')
  const [effort, setEffort] = useState('')
  useEffect(() => {
    if (!anchor || !data) return
    setProvider(current?.[0] ?? data.main.provider)
    setModel(current?.[1] ?? data.main.model)
    setEffort(value.effort)
  }, [anchor]) // eslint-disable-line react-hooks/exhaustive-deps

  const providers = data?.providers.filter((p) => p.id !== 'demo' && (p.ready || p.id === provider)) ?? []
  const p = data?.providers.find((x) => x.id === provider)
  const levels = p?.efforts ?? []
  const shownProvider = data?.providers.find((x) => x.id === (current?.[0] ?? data?.main.provider))
  const shownModel = current?.[1] ?? data?.main.model ?? ''
  const label = [shownProvider ? t(shownProvider.name) : '', shownModel && shownModel !== 'default' ? shownModel : '',
    value.effort ? t(EFFORT_LABEL[value.effort]) : ''].filter(Boolean).join(' · ')

  const apply = (pick: ModelPick) => { onChange(pick); setAnchor(null) }

  return (
    <>
      <Chip size="small" variant={value.model || value.effort ? 'filled' : 'outlined'} icon={<Cpu size={14} color="currentColor" />}
        label={label || t('Model')} onClick={(e) => setAnchor(e.currentTarget)} sx={{ maxWidth: 260 }} />
      <Popover open={!!anchor} anchorEl={anchor} onClose={() => setAnchor(null)}
        anchorOrigin={{ vertical: 'top', horizontal: 'left' }} transformOrigin={{ vertical: 'bottom', horizontal: 'left' }}>
        <Box sx={{ p: 2, width: 400, maxWidth: '92vw' }}>
          <Typography variant="h6" sx={{ mb: 1.5 }}>{t('Model cho cuộc trò chuyện này')}</Typography>
          <Stack spacing={1.5}>
            <TextField select size="small" label={t('Nhà cung cấp')} value={provider}
              onChange={(e) => { const np = data?.providers.find((x) => x.id === e.target.value); setProvider(e.target.value); setModel(modelsOf(np)[0] ?? '') }}>
              {providers.map((x) => <MenuItem key={x.id} value={x.id}>{t(x.name)}</MenuItem>)}
            </TextField>
            <ModelInput size="small" options={modelsOf(p)} value={model} onChange={setModel} />
            <Box>
              <Typography variant="caption" color="text.secondary">{t('Mức độ suy nghĩ')}</Typography>
              {levels.length ? (
                <>
                  <ToggleButtonGroup size="small" exclusive fullWidth value={levels.includes(effort) ? effort : ''} sx={{ mt: 0.5 }}
                    onChange={(_, v) => { if (v !== null) setEffort(v) }}>
                    {['', ...levels].map((lv) => <ToggleButton key={lv || 'auto'} value={lv} sx={{ textTransform: 'none', px: 0.25, whiteSpace: 'nowrap', fontSize: 12 }}>{t(EFFORT_LABEL[lv])}</ToggleButton>)}
                  </ToggleButtonGroup>
                  <Typography variant="caption" component="div" sx={{ mt: 0.5 }}>{t(EFFORT_HINT[levels.includes(effort) ? effort : ''])}</Typography>
                </>
              ) : <Typography variant="body2" sx={{ mt: 0.5 }}>{t('Nhà cung cấp này không cho chỉnh mức suy nghĩ.')}</Typography>}
            </Box>
          </Stack>
          <Stack direction="row" spacing={1} sx={{ mt: 2, justifyContent: 'flex-end' }}>
            <Button size="small" color="secondary" onClick={() => apply({ model: null, effort: '' })}>{t('Dùng mặc định')}</Button>
            <Button size="small" variant="contained" disabled={!provider || !model}
              onClick={() => apply({ model: `${provider}:${model}`, effort: levels.includes(effort) ? effort : '' })}>{t('Áp dụng')}</Button>
          </Stack>
        </Box>
      </Popover>
    </>
  )
}
