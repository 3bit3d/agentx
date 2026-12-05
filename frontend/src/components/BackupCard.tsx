import { Alert, Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, Divider, LinearProgress, List, ListItem, ListItemText, MenuItem, Stack, Switch, TextField, Typography } from '@mui/material'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useSnackbar } from 'notistack'
import { useEffect, useState } from 'react'
import { Link as RouterLink } from 'react-router-dom'
import { api } from '../api/client'
import { locale, t } from '../i18n'
import { MainCard, SoftChip, timeAgo, useConfirm } from './ui'

interface BackupStatus {
  github: boolean; login: string; repo: string; auto: boolean; busy: boolean
  brains: Record<string, { at?: number; sha?: string; error?: string }>; branches: Record<string, string>
}
interface Version { sha: string; at: number; label: string }

/** Settings card: back every brain up to a private GitHub repository, and restore an older version. */
export function BackupCard() {
  const qc = useQueryClient()
  const { enqueueSnackbar } = useSnackbar()
  const { confirm, dialog } = useConfirm()
  const st = useQuery({ queryKey: ['backup'], queryFn: () => api.get<BackupStatus>('/backup') })
  const [repo, setRepo] = useState('')
  const [busy, setBusy] = useState(false)
  const [restoring, setRestoring] = useState<string | null>(null)
  const [versions, setVersions] = useState<Version[] | null>(null)
  const [pick, setPick] = useState('')
  useEffect(() => { if (st.data) setRepo(st.data.repo) }, [st.data])
  const s = st.data
  const refresh = () => qc.invalidateQueries({ queryKey: ['backup'] })

  const save = async (auto: boolean) => {
    setBusy(true)
    try { await api.put('/backup', { repo, auto }); refresh(); enqueueSnackbar(t('Đã lưu'), { variant: 'success' }) }
    catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) } finally { setBusy(false) }
  }
  const run = async () => {
    setBusy(true)
    try {
      const r = await api.post<{ results: { brain: string; pushed?: boolean; error?: string }[] }>('/backup/run')
      const bad = r.results.filter((x) => x.error)
      enqueueSnackbar(bad.length ? bad.map((x) => `${x.brain}: ${x.error}`).join('; ') : t('Đã sao lưu {n} bộ não', { n: r.results.length }), { variant: bad.length ? 'error' : 'success' })
    } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) } finally { setBusy(false); refresh() }
  }
  const openRestore = async (brain: string) => {
    setRestoring(brain); setVersions(null); setPick('')
    try { const v = await api.get<Version[]>(`/backup/${encodeURIComponent(brain)}/versions`); setVersions(v); setPick(v[0]?.sha ?? '') }
    catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }); setRestoring(null) }
  }
  const restore = async () => {
    if (!restoring || !pick) return
    if (!(await confirm(t('Khôi phục bộ não “{name}”?', { name: restoring }), t('Ghi chú hiện tại được lưu một mốc trước khi khôi phục, nên vẫn lấy lại được.')))) return
    setBusy(true)
    try { await api.post(`/backup/${encodeURIComponent(restoring)}/restore`, { sha: pick }); enqueueSnackbar(t('Đã khôi phục'), { variant: 'success' }); setRestoring(null); qc.invalidateQueries() }
    catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) } finally { setBusy(false) }
  }

  return (
    <MainCard title={t('Sao lưu bộ não lên GitHub')}>
      {dialog}
      {!s ? null : !s.github ? (
        <Alert severity="info" action={<Button component={RouterLink} to="/code" size="small">{t('Kết nối')}</Button>}>{t('Kết nối GitHub ở trang Lập trình trước, rồi quay lại đây chọn kho sao lưu.')}</Alert>
      ) : (
        <Stack spacing={2}>
          <Typography color="text.secondary">{t('Mỗi bộ não được đẩy lên một nhánh riêng của một kho riêng tư (private). Kho công khai bị từ chối vì bộ não chứa ký ức và ghi chú của bạn.')}</Typography>
          <Stack direction="row" spacing={1}>
            <TextField size="small" fullWidth label={t('Kho (chủ/tên-kho)')} placeholder={`${s.login}/agentx-brain`} value={repo} onChange={(e) => setRepo(e.target.value)} />
            <Button variant="outlined" disabled={busy || repo === s.repo} onClick={() => save(s.auto)}>{t('Lưu')}</Button>
          </Stack>
          <Stack direction="row" sx={{ alignItems: 'center' }}>
            <Box sx={{ flex: 1 }}><Typography variant="h6">{t('Tự sao lưu mỗi ngày')}</Typography><Typography variant="caption">{t('Lỗi thì báo vào hộp thông báo')}</Typography></Box>
            <Switch checked={s.auto} disabled={!s.repo || busy} onChange={(e) => save(e.target.checked)} />
          </Stack>
          {busy && <LinearProgress />}
          {s.repo && (
            <>
              <Divider />
              <List dense disablePadding>
                {Object.entries(s.branches).map(([brain, branch]) => {
                  const b = s.brains[brain] ?? {}
                  return (
                    <ListItem key={brain} divider secondaryAction={<Button size="small" disabled={busy} onClick={() => openRestore(brain)}>{t('Khôi phục…')}</Button>}>
                      <ListItemText primary={<Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}><span>{brain}</span>{b.error && <SoftChip label={t('Lỗi')} color="#DC2626" />}</Stack>}
                        secondary={b.error ? b.error : b.at ? t('Lần cuối {x} · nhánh {b}', { x: timeAgo(b.at), b: branch }) : t('Chưa sao lưu · nhánh {b}', { b: branch })} />
                    </ListItem>
                  )
                })}
              </List>
              <Stack direction="row" sx={{ justifyContent: 'flex-end' }}><Button variant="contained" disabled={busy} onClick={run}>{t('Sao lưu ngay')}</Button></Stack>
            </>
          )}
        </Stack>
      )}
      <Dialog open={!!restoring} onClose={() => setRestoring(null)} fullWidth maxWidth="xs">
        <DialogTitle>{t('Khôi phục “{name}”', { name: restoring ?? '' })}</DialogTitle>
        <DialogContent>
          {versions === null ? <LinearProgress sx={{ mt: 2 }} /> : versions.length === 0 ? <Typography sx={{ mt: 1 }}>{t('Chưa có bản sao lưu nào trên GitHub.')}</Typography> : (
            <TextField select fullWidth sx={{ mt: 1 }} label={t('Phiên bản')} value={pick} onChange={(e) => setPick(e.target.value)}>
              {versions.map((v) => <MenuItem key={v.sha} value={v.sha}>{new Date(v.at * 1000).toLocaleString(locale())} · {v.sha.slice(0, 7)}</MenuItem>)}
            </TextField>
          )}
        </DialogContent>
        <DialogActions sx={{ px: 3, pb: 2 }}><Button color="secondary" onClick={() => setRestoring(null)}>{t('Huỷ')}</Button><Button variant="contained" disabled={!pick || busy} onClick={restore}>{t('Khôi phục')}</Button></DialogActions>
      </Dialog>
    </MainCard>
  )
}
