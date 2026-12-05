import {
  Alert, Box, Button, Card, CardContent, Chip, Dialog, DialogActions, DialogContent, DialogTitle, Grid, IconButton, Link,
  MenuItem, Stack, Switch, TextField, Tooltip, Typography,
} from '@mui/material'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useSnackbar } from 'notistack'
import { Data, Edit2, Login, Refresh2, Trash } from 'iconsax-react'
import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api } from '../api/client'
import type { CatalogItem, Connection } from '../api/types'
import { EmptyState, IconBox, MainCard, PageHeader, SoftChip, useConfirm } from '../components/ui'
import { t } from '../i18n'

const PERM = { readonly: ['Chỉ đọc', '#2CA87F', 'Chỉ dùng tool đọc dữ liệu'], safe: ['An toàn', '#E58A00', 'Đọc và ghi thông thường'], full: ['Toàn quyền', '#DC2626', 'Cả gửi, thanh toán, xoá'] } as const

interface Form { tpl: CatalogItem; name: string; url: string; secret: string; perm: string; client_id: string; client_secret: string }

const callbackUrl = () => `${window.location.origin}/api/connections/oauth/callback`
const statusColor = (s: string) => (s.startsWith('ok') ? '#2CA87F' : s.startsWith('login') ? '#E58A00' : '#DC2626')
const statusText = (s: string) => (s.startsWith('ok') ? s.replace('ok ·', t('hoạt động ·')) : s.replace(/^(login|error):\s*/, '') || '—')

/** Sends the browser to the service's own sign-in page; it comes back to this page with ?login=… */
async function signIn(id: number) {
  const r = await api.post<{ url: string }>(`/connections/${id}/login`, { origin: window.location.origin })
  window.location.href = r.url
}

export default function Connections() {
  const qc = useQueryClient()
  const { enqueueSnackbar } = useSnackbar()
  const { confirm, dialog } = useConfirm()
  const [params, setParams] = useSearchParams()
  const [form, setForm] = useState<Form | null>(null)
  const [edit, setEdit] = useState<{ conn: Connection; url: string; secret: string } | null>(null)
  const [busy, setBusy] = useState(false)
  const catalog = useQuery({ queryKey: ['catalog'], queryFn: () => api.get<CatalogItem[]>('/connections/catalog') })
  const conns = useQuery({ queryKey: ['connections'], queryFn: () => api.get<Connection[]>('/connections') })
  const refresh = () => { qc.invalidateQueries({ queryKey: ['connections'] }); qc.invalidateQueries({ queryKey: ['tools'] }) }
  const tplOf = (c: Connection) => catalog.data?.find((x) => x.id === c.template)

  useEffect(() => {  // back from a sign-in page
    const login = params.get('login')
    if (login === null) return
    enqueueSnackbar(login === 'ok' ? t('Đã đăng nhập, kết nối hoạt động') : login, { variant: login === 'ok' ? 'success' : 'error' })
    params.delete('login')
    setParams(params, { replace: true })
    refresh()
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const report = (c: Connection) => enqueueSnackbar(
    c.status.startsWith('ok') ? t('Đã kết nối: {status}', { status: statusText(c.status) }) : t('Đã lưu nhưng chưa gọi được: {status}', { status: statusText(c.status) }),
    { variant: c.status.startsWith('ok') ? 'success' : 'warning' })

  /** login: go to the sign-in page right after saving (OAuth services, or "Đăng nhập" on Composio/Zapier). */
  const connect = async (login: boolean) => {
    if (!form) return
    setBusy(true)
    try {
      const c = await api.post<Connection>('/connections', {
        template: form.tpl.id, name: form.name, url: form.url, secret: login ? '' : form.secret, perm: form.perm,
        client_id: form.client_id, client_secret: form.client_secret,
      })
      refresh()
      if (login && !c.status.startsWith('ok')) { await signIn(c.id); return }
      report(c)
      setForm(null)
    } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) } finally { setBusy(false) }
  }
  const login = async (c: Connection) => {
    try { await signIn(c.id) } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) }
  }
  const saveKey = async () => {
    if (!edit) return
    setBusy(true)
    try {
      const c = await api.put<Connection>(`/connections/${edit.conn.id}/key`, { url: edit.url, secret: edit.secret })
      report(c)
      setEdit(null)
      refresh()
    } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) } finally { setBusy(false) }
  }
  const patch = async (c: Connection, body: object) => { await api.patch(`/connections/${c.id}`, body); refresh() }
  const recheck = async (c: Connection) => { const r = await api.post<Connection>(`/connections/${c.id}/refresh`); enqueueSnackbar(statusText(r.status), { variant: r.status.startsWith('ok') ? 'success' : 'error' }); refresh() }
  const remove = async (c: Connection) => { if (await confirm(t('Gỡ kết nối {name}?', { name: c.name }))) { await api.del(`/connections/${c.id}`); refresh() } }

  const tpl = form?.tpl
  const keyMode = tpl?.auth === 'header'
  const oauthOnly = tpl?.auth === 'oauth'

  return (
    <>
      {dialog}
      <PageHeader title={t('Kết nối MCP')} crumbs={[t('Kết nối')]} subtitle={t('Nối AgentX với dữ liệu thật qua Model Context Protocol. Mọi model đều dùng được các kết nối này.')} />
      <Typography variant="h5" sx={{ mb: 2 }}>{t('Đã kết nối')}</Typography>
      {conns.data?.length === 0 && <MainCard sx={{ mb: 3 }}><EmptyState icon={<Data size={26} color="currentColor" />} title={t('Chưa có kết nối')} text={t('Chọn một dịch vụ bên dưới.')} /></MainCard>}
      <Grid container spacing={3} sx={{ mb: 4 }}>
        {(conns.data ?? []).map((c) => {
          const needsLogin = c.status.startsWith('login')
          const ctpl = tplOf(c)
          return (
            <Grid key={c.id} size={{ xs: 12, md: 6 }}>
              <Card>
                <CardContent>
                  <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center', mb: 1.5 }}>
                    <IconBox color="#4680FF"><Data size={20} color="currentColor" variant="Bulk" /></IconBox>
                    <Box sx={{ flex: 1, minWidth: 0 }}><Typography variant="h5" noWrap>{c.name}</Typography><Typography variant="caption" noWrap>{c.url}</Typography></Box>
                    <Switch checked={c.enabled} onChange={(e) => patch(c, { enabled: e.target.checked })} />
                  </Stack>
                  <Stack direction="row" spacing={1} sx={{ alignItems: 'center', mb: 1.5 }}>
                    <Tooltip title={c.status}><Box sx={{ minWidth: 0, maxWidth: '50%' }}><SoftChip label={statusText(c.status)} color={statusColor(c.status)} /></Box></Tooltip>
                    <TextField select size="small" value={c.perm} onChange={(e) => patch(c, { perm: e.target.value })} sx={{ minWidth: 140 }}>
                      {Object.entries(PERM).map(([k, [l]]) => <MenuItem key={k} value={k}>{t(l)}</MenuItem>)}
                    </TextField>
                    <Box sx={{ flex: 1 }} />
                    {ctpl?.auth !== 'oauth' && <Tooltip title={t('Đổi key hoặc địa chỉ')}><IconButton onClick={() => setEdit({ conn: c, url: c.url, secret: '' })}><Edit2 size={16} color="currentColor" /></IconButton></Tooltip>}
                    <Tooltip title={t('Kiểm tra lại')}><IconButton onClick={() => recheck(c)}><Refresh2 size={16} color="currentColor" /></IconButton></Tooltip>
                    <IconButton aria-label={t('Gỡ kết nối')} onClick={() => remove(c)}><Trash size={16} color="currentColor" /></IconButton>
                  </Stack>
                  {(needsLogin || c.signed_in) && (
                    <Button size="small" variant={needsLogin ? 'contained' : 'text'} startIcon={<Login size={16} color="currentColor" />} sx={{ mb: 1.5 }} onClick={() => login(c)}>
                      {needsLogin ? t('Đăng nhập {name}', { name: ctpl?.name ?? c.name }) : t('Đăng nhập lại')}
                    </Button>
                  )}
                  <Stack direction="row" spacing={0.5} useFlexGap sx={{ flexWrap: 'wrap' }}>
                    {c.tools.slice(0, 14).map((tool) => <Chip key={tool.name} size="small" variant="outlined" label={tool.name} color={tool.read_only ? 'default' : 'warning'} />)}
                    {c.tools.length > 14 && <Chip size="small" label={`+${c.tools.length - 14}`} />}
                  </Stack>
                </CardContent>
              </Card>
            </Grid>
          )
        })}
      </Grid>

      <Typography variant="h5" sx={{ mb: 2 }}>{t('Dịch vụ có sẵn')}</Typography>
      <Grid container spacing={3}>
        {(catalog.data ?? []).map((item) => (
          <Grid key={item.id} size={{ xs: 12, sm: 6, lg: 3 }}>
            <Card sx={{ height: '100%', display: 'flex', flexDirection: 'column' }}>
              <CardContent sx={{ flex: 1 }}>
                <Stack direction="row" sx={{ justifyContent: 'space-between', alignItems: 'center' }}>
                  <Typography variant="caption">{t(item.category)}</Typography>
                  <Typography variant="caption" color="text.secondary">
                    {item.auth === 'oauth' ? t('Đăng nhập') : item.auth === 'none' ? t('Không cần key') : item.login ? t('Đăng nhập hoặc key') : t('API key')}
                  </Typography>
                </Stack>
                <Typography variant="h5" sx={{ mb: 0.75 }}>{t(item.name)}</Typography>
                <Typography color="text.secondary">{t(item.description)}</Typography>
              </CardContent>
              <Box sx={{ px: 2.5, pb: 2 }}><Button fullWidth variant="outlined" onClick={() => setForm({ tpl: item, name: item.name, url: item.url, secret: '', perm: 'readonly', client_id: '', client_secret: '' })}>{t('Kết nối::button')}</Button></Box>
            </Card>
          </Grid>
        ))}
      </Grid>

      <Dialog open={!!form} onClose={() => setForm(null)} fullWidth maxWidth="sm">
        <DialogTitle>{t('Kết nối {name}', { name: tpl?.name ?? '' })}</DialogTitle>
        {form && tpl && (
          <DialogContent><Stack spacing={2} sx={{ mt: 1 }}>
            {tpl.help && <Alert severity="info">{t(tpl.help)}</Alert>}
            <TextField label={t('Tên hiển thị')} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} helperText={t('Đặt tên riêng nếu bạn nối nhiều tài khoản cùng dịch vụ')} />
            <TextField label={t('Địa chỉ MCP (Streamable HTTP)')} value={form.url} onChange={(e) => setForm({ ...form, url: e.target.value })} placeholder="https://…/mcp" />
            {keyMode && <TextField label={tpl.key_label ? t(tpl.key_label) : 'API key / token'} type="password" value={form.secret}
              onChange={(e) => setForm({ ...form, secret: e.target.value })}
              helperText={<>{tpl.login && <>{t('Để trống nếu bạn bấm Đăng nhập.')} </>}{tpl.key_url ? <Link href={tpl.key_url} target="_blank" rel="noreferrer">{t('Lấy key ở đây')}</Link> : t('Được mã hoá trên máy chủ')}</>} />}
            {tpl.manual_client && (
              <>
                <TextField label={t('Redirect URL (dán vào ứng dụng bạn tạo)')} value={callbackUrl()} slotProps={{ input: { readOnly: true } }}
                  helperText={tpl.key_url ? <Link href={tpl.key_url} target="_blank" rel="noreferrer">{t('Tạo ứng dụng ở đây')}</Link> : undefined} />
                <TextField label="Client ID" value={form.client_id} onChange={(e) => setForm({ ...form, client_id: e.target.value })} />
                <TextField label="Client secret" type="password" value={form.client_secret} onChange={(e) => setForm({ ...form, client_secret: e.target.value })} />
              </>
            )}
            <TextField select label={t('Quyền')} value={form.perm} onChange={(e) => setForm({ ...form, perm: e.target.value })}>
              {Object.entries(PERM).map(([k, [l, , d]]) => <MenuItem key={k} value={k}>{t(l)} · {t(d)}</MenuItem>)}
            </TextField>
            <Alert severity="warning" icon={false}>{t('Quyền được AgentX kiểm trong code: kết nối “Chỉ đọc” không thể dùng để gửi, trả tiền hay đăng bài, dù model có yêu cầu. Muốn trợ lý đăng bài thì chọn “An toàn” hoặc “Toàn quyền”.')}</Alert>
          </Stack></DialogContent>
        )}
        <DialogActions sx={{ px: 3, pb: 2 }}>
          <Button color="secondary" onClick={() => setForm(null)}>{t('Huỷ')}</Button>
          {(oauthOnly || tpl?.login) && (
            <Button variant={oauthOnly || !form?.secret ? 'contained' : 'outlined'} startIcon={<Login size={16} color="currentColor" />} onClick={() => connect(true)}
              disabled={busy || (tpl?.manual_client && !form?.client_id)}>
              {t('Đăng nhập {name}', { name: tpl?.name ?? '' })}
            </Button>
          )}
          {!oauthOnly && (
            <Button variant={tpl?.login && !form?.secret ? 'outlined' : 'contained'} onClick={() => connect(false)}
              disabled={busy || (tpl?.login && !form?.secret && tpl?.id !== 'custom')}>
              {busy ? t('Đang kết nối…') : keyMode && tpl?.login ? t('Kết nối bằng key') : t('Kết nối::button')}
            </Button>
          )}
        </DialogActions>
      </Dialog>

      <Dialog open={!!edit} onClose={() => setEdit(null)} fullWidth maxWidth="sm">
        <DialogTitle>{t('Đổi key hoặc địa chỉ: {name}', { name: edit?.conn.name ?? '' })}</DialogTitle>
        {edit && (
          <DialogContent><Stack spacing={2} sx={{ mt: 1 }}>
            <TextField label={t('Địa chỉ MCP (Streamable HTTP)')} value={edit.url} onChange={(e) => setEdit({ ...edit, url: e.target.value })} />
            <TextField label={t('Key mới')} type="password" value={edit.secret} onChange={(e) => setEdit({ ...edit, secret: e.target.value })}
              helperText={t('Để trống để giữ key cũ')} />
          </Stack></DialogContent>
        )}
        <DialogActions sx={{ px: 3, pb: 2 }}>
          <Button color="secondary" onClick={() => setEdit(null)}>{t('Huỷ')}</Button>
          <Button variant="contained" onClick={saveKey} disabled={busy}>{busy ? t('Đang kết nối…') : t('Lưu và kiểm tra')}</Button>
        </DialogActions>
      </Dialog>
    </>
  )
}
