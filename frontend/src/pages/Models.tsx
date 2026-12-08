import {
  Alert, Box, Button, Card, CardContent, Chip, Dialog, IconButton, DialogActions, DialogContent, DialogTitle, Grid, Link, MenuItem, Stack, TextField, Tooltip, Typography,
} from '@mui/material'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useSnackbar } from 'notistack'
import { Cpu, Flash, Key, Login, Moon, Refresh2 } from 'iconsax-react'
import { useEffect, useState } from 'react'
import { api } from '../api/client'
import type { ModelChoice, Provider } from '../api/types'
import CliLogin from '../components/CliLogin'
import { PlanAccounts } from '../components/PlanAccounts'
import ModelInput from '../components/ModelInput'
import RoutingCard, { type RoutingConf } from '../components/RoutingCard'
import { IconBox, MainCard, PageHeader, SoftChip, timeAgo } from '../components/ui'
import { useSearchParams } from 'react-router-dom'
import { t } from '../i18n'

interface ModelsResp { providers: Provider[]; main: ModelChoice; background: ModelChoice; routing: RoutingConf }
const KIND = { cli: 'Gói thuê bao (CLI)', api: 'API key', local: 'Chạy trên máy' } as const

export const modelsOf = (p?: Provider) => (p ? [...new Set([...p.custom_models, ...p.models])] : [])

function ModelPicker({ label, hint, icon, value, providers, onSave }: {
  label: string; hint: string; icon: React.ReactNode; value: ModelChoice; providers: Provider[]; onSave: (v: ModelChoice) => Promise<void>
}) {
  const [v, setV] = useState(value)
  useEffect(() => setV(value), [value])
  const [testing, setTesting] = useState(false)
  const [result, setResult] = useState<{ ok: boolean; reply?: string; error?: string; ms?: number } | null>(null)
  const p = providers.find((x) => x.id === v.provider)
  const dirty = v.provider !== value.provider || v.model !== value.model
  const test = async () => {
    setTesting(true); setResult(null)
    try { setResult(await api.post('/models/test', v)) } finally { setTesting(false) }
  }
  return (
    <MainCard>
      <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center', mb: 2 }}>
        <IconBox>{icon}</IconBox>
        <Box><Typography variant="h5">{label}</Typography><Typography variant="caption">{hint}</Typography></Box>
      </Stack>
      <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1.5}>
        <TextField select fullWidth label={t('Nhà cung cấp')} value={v.provider} onChange={(e) => { const np = providers.find((x) => x.id === e.target.value); setV({ provider: e.target.value, model: modelsOf(np)[0] ?? '' }) }}>
          {providers.map((x) => <MenuItem key={x.id} value={x.id}>{t(x.name)}{!x.ready && ` · ${t('chưa sẵn sàng')}`}</MenuItem>)}
        </TextField>
        <ModelInput options={modelsOf(p)} value={v.model} onChange={(m) => setV((cur) => ({ ...cur, model: m }))} />
      </Stack>
      <Stack direction="row" spacing={1} sx={{ mt: 2 }}>
        <Button variant="contained" disabled={!dirty} onClick={() => onSave(v)}>{t('Lưu')}</Button>
        <Button variant="outlined" onClick={test} disabled={testing}>{testing ? t('Đang thử…') : t('Thử kết nối')}</Button>
      </Stack>
      {result && <Alert sx={{ mt: 2 }} severity={result.ok ? 'success' : 'error'}>{result.ok ? t('Trả lời “{reply}” sau {ms} ms', { reply: result.reply ?? '', ms: result.ms ?? 0 }) : result.error}</Alert>}
    </MainCard>
  )
}

export default function Models() {
  const qc = useQueryClient()
  const { enqueueSnackbar } = useSnackbar()
  const { data } = useQuery({ queryKey: ['models'], queryFn: () => api.get<ModelsResp>('/models') })
  const [edit, setEdit] = useState<{ p: Provider; api_key: string; base_url: string; models: string } | null>(null)
  const [login, setLogin] = useState<Provider | null>(null)
  const [accounts, setAccounts] = useState<Provider | null>(null)
  const [refreshing, setRefreshing] = useState('')
  const [params, setParams] = useSearchParams()
  useEffect(() => {
    const r = params.get('openrouter')
    if (!r) return
    enqueueSnackbar(r === 'ok' ? t('Đã đăng nhập OpenRouter') : r, { variant: r === 'ok' ? 'success' : 'error' })
    setParams({}, { replace: true })
  }, [params]) // eslint-disable-line react-hooks/exhaustive-deps
  if (!data) return null

  const reportList = (p: Provider) => {
    if (p.models_error) enqueueSnackbar(p.models_error, { variant: 'error' })
    else enqueueSnackbar(t('{name}: {n} model', { name: t(p.name), n: p.models.length }), { variant: 'success' })
  }
  const refreshList = async (p: Provider) => {
    setRefreshing(p.id)
    try { reportList(await api.post<Provider>(`/models/providers/${p.id}/refresh`)) } finally { setRefreshing('') }
    qc.invalidateQueries({ queryKey: ['models'] })
  }
  const openrouterLogin = async () => {
    const r = await api.post<{ url: string }>('/models/openrouter/login', { origin: window.location.origin })
    window.location.href = r.url
  }

  const saveChoice = (kind: 'main' | 'background') => async (v: ModelChoice) => {
    await api.put(`/models/${kind}`, v)
    enqueueSnackbar(t('Đã lưu'), { variant: 'success' })
    qc.invalidateQueries({ queryKey: ['models'] })
    qc.invalidateQueries({ queryKey: ['overview'] })
  }
  const saveProvider = async () => {
    if (!edit) return
    const body: Record<string, unknown> = { base_url: edit.base_url, models: edit.models.split(/[,\n]+/).map((s) => s.trim()).filter(Boolean) }
    if (edit.api_key) body.api_key = edit.api_key
    const saved = await api.put<Provider>(`/models/providers/${edit.p.id}`, body)
    setEdit(null)
    reportList(saved)
    qc.invalidateQueries({ queryKey: ['models'] })
  }

  return (
    <>
      <PageHeader title={t('Mô hình AI')} crumbs={[t('Kết nối')]} subtitle={t('Dùng gói Claude/ChatGPT có sẵn qua CLI, hoặc API key của bất kỳ nhà cung cấp nào. Có thể chọn model riêng cho từng trợ lý.')} />
      <Grid container spacing={3} sx={{ mb: 3 }}>
        <Grid size={{ xs: 12, md: 6 }}>
          <ModelPicker label={t('Model chính')} hint={t('Dùng cho trò chuyện và nhiệm vụ')} icon={<Flash size={20} color="currentColor" variant="Bulk" />} value={data.main} providers={data.providers} onSave={saveChoice('main')} />
        </Grid>
        <Grid size={{ xs: 12, md: 6 }}>
          <ModelPicker label={t('Model nền')} hint={t('Tự học, đặt tên cuộc trò chuyện: nên chọn model rẻ')} icon={<Moon size={20} color="currentColor" variant="Bulk" />} value={data.background} providers={data.providers} onSave={saveChoice('background')} />
        </Grid>
        <Grid size={{ xs: 12 }}>
          <RoutingCard value={data.routing} providers={data.providers} onSaved={() => qc.invalidateQueries({ queryKey: ['models'] })} />
        </Grid>
      </Grid>

      <Typography variant="h5" sx={{ mb: 2 }}>{t('Nhà cung cấp::heading')}</Typography>
      <Grid container spacing={3}>
        {data.providers.map((p) => (
          <Grid key={p.id} size={{ xs: 12, sm: 6, lg: 4 }}>
            <Card sx={{ height: '100%', display: 'flex', flexDirection: 'column' }}>
              <CardContent sx={{ flex: 1 }}>
                <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center', mb: 1.5 }}>
                  <IconBox color={p.ready ? '#2CA87F' : '#5B6B79'}><Cpu size={20} color="currentColor" variant="Bulk" /></IconBox>
                  <Box sx={{ flex: 1, minWidth: 0 }}><Typography variant="h5" noWrap>{t(p.name)}</Typography><Typography variant="caption">{t(KIND[p.kind])}</Typography></Box>
                  <SoftChip label={t(p.status)} color={p.ready ? '#2CA87F' : '#E58A00'} />
                </Stack>
                <Typography color="text.secondary" sx={{ mb: 1.5 }}>{t(p.description)}</Typography>
                {p.kind === 'cli' && p.installed === false && <Alert severity="info" sx={{ mb: 1.5 }}>{p.id === 'claude-cli' ? t('Cài Claude Code: mở PowerShell và chạy npm install -g @anthropic-ai/claude-code') : t('Cài Codex: mở PowerShell và chạy npm install -g @openai/codex')}</Alert>}
                {p.kind === 'cli' && p.logged_in && p.login_detail && <Typography variant="caption" component="div" sx={{ mb: 1 }}>{t('Tài khoản: {plan}', { plan: p.login_detail })}</Typography>}
                {p.models_error && p.id !== 'demo' && <Alert severity="warning" sx={{ mb: 1.5 }}>{p.models_error}</Alert>}
                <Stack direction="row" spacing={0.5} useFlexGap sx={{ flexWrap: 'wrap' }}>
                  {modelsOf(p).slice(0, 6).map((m) => <Chip key={m} size="small" variant="outlined" label={m} />)}
                  {modelsOf(p).length > 6 && <Chip size="small" label={t('+{n} model', { n: modelsOf(p).length - 6 })} />}
                </Stack>
                {p.id !== 'demo' && (
                  <Stack direction="row" spacing={0.5} sx={{ alignItems: 'center', mt: 1 }}>
                    <Typography variant="caption" color="text.secondary">
                      {p.models_at ? t('Danh sách model lấy từ {name} {ago}', { name: t(p.name), ago: timeAgo(p.models_at) }) : t('Danh sách model mặc định')}
                    </Typography>
                    <Tooltip title={t('Lấy danh sách model mới nhất')}>
                      <span><IconButton size="small" disabled={refreshing === p.id} onClick={() => refreshList(p)}><Refresh2 size={14} color="currentColor" /></IconButton></span>
                    </Tooltip>
                  </Stack>
                )}
              </CardContent>
              {p.id !== 'demo' && (
                <Stack direction="row" spacing={1} sx={{ px: 2.5, pb: 2 }}>
                  {p.kind === 'cli' && p.installed && (
                    <Button fullWidth variant={p.logged_in === false ? 'contained' : 'outlined'} startIcon={<Login size={16} color="currentColor" />} onClick={() => setLogin(p)}>
                      {p.logged_in ? t('Đăng nhập lại') : t('Đăng nhập')}
                    </Button>
                  )}
                  {p.kind === 'cli' && p.installed && (
                    <Button fullWidth variant="outlined" color="secondary" onClick={() => setAccounts(p)}>{t('Tài khoản gói')}</Button>
                  )}
                  {p.id === 'openrouter' && (
                    <Button fullWidth variant={p.ready ? 'outlined' : 'contained'} startIcon={<Login size={16} color="currentColor" />} onClick={openrouterLogin}>
                      {p.ready ? t('Đăng nhập lại') : t('Đăng nhập')}
                    </Button>
                  )}
                  <Button fullWidth variant={p.needs_key && !p.ready && p.id !== 'openrouter' ? 'contained' : 'outlined'} startIcon={p.needs_key ? <Key size={16} color="currentColor" /> : undefined}
                    onClick={() => setEdit({ p, api_key: '', base_url: p.configured_base_url, models: p.custom_models.join(', ') })}>
                    {p.needs_key ? (p.ready ? t('Đổi API key') : t('Thêm API key')) : t('Cấu hình')}
                  </Button>
                </Stack>
              )}
            </Card>
          </Grid>
        ))}
      </Grid>

      {login && <CliLogin provider={login} onClose={() => setLogin(null)} onDone={() => qc.invalidateQueries({ queryKey: ['models'] })} />}
      {accounts && <PlanAccounts provider={accounts} onClose={() => setAccounts(null)} />}
      <Dialog open={!!edit} onClose={() => setEdit(null)} fullWidth maxWidth="sm">
        <DialogTitle>{t(edit?.p.name ?? "")}</DialogTitle>
        {edit && (
          <DialogContent><Stack spacing={2} sx={{ mt: 1 }}>
            {edit.p.needs_key && <TextField label="API key" type="password" value={edit.api_key} onChange={(e) => setEdit({ ...edit, api_key: e.target.value })}
              placeholder={edit.p.ready ? t('Đã lưu: để trống để giữ nguyên') : ''}
              helperText={edit.p.key_url ? <Link href={edit.p.key_url} target="_blank" rel="noreferrer">{t('Lấy API key')}</Link> : t('Được mã hoá trên máy chủ')} />}
            {edit.p.kind !== 'cli' && <TextField label="Base URL" value={edit.base_url} onChange={(e) => setEdit({ ...edit, base_url: e.target.value })} placeholder={edit.p.base_url} />}
            <TextField label={t('Model thêm')} value={edit.models} onChange={(e) => setEdit({ ...edit, models: e.target.value })} helperText={t('Ngăn cách bằng dấu phẩy, ví dụ: llama3.1, qwen2.5')} />
          </Stack></DialogContent>
        )}
        <DialogActions sx={{ px: 3, pb: 2 }}>
          {edit?.p.ready && edit.p.needs_key && <Button color="error" sx={{ mr: 'auto' }} onClick={async () => { await api.del(`/models/providers/${edit.p.id}`); setEdit(null); qc.invalidateQueries({ queryKey: ['models'] }) }}>{t('Xoá key')}</Button>}
          <Button color="secondary" onClick={() => setEdit(null)}>{t('Huỷ')}</Button><Button variant="contained" onClick={saveProvider}>{t('Lưu')}</Button>
        </DialogActions>
      </Dialog>
    </>
  )
}
