// Export agents and teams to one JSON file, and import such a file (here or on another machine).
import {
  Alert, Button, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, Radio, RadioGroup, Stack, Typography,
} from '@mui/material'
import { useQueryClient } from '@tanstack/react-query'
import { useSnackbar } from 'notistack'
import { DocumentDownload, DocumentUpload } from 'iconsax-react'
import { useRef, useState } from 'react'
import { api } from '../../api/client'
import { t } from '../../i18n'

type Bundle = { format?: string; agents?: { name: string }[]; teams?: { name: string }[]; skills?: unknown[] }
type Report = { agents: string[]; replaced: string[]; teams: string[]; skills: string[]; skills_missing: string[] }

/** `teams`: the Teams page exports teams (with their members); the Agents page exports every agent and team. */
export function BundleButtons({ scope }: { scope: 'agents' | 'teams' }) {
  const qc = useQueryClient()
  const { enqueueSnackbar } = useSnackbar()
  const input = useRef<HTMLInputElement>(null)
  const [file, setFile] = useState<{ name: string; data: Bundle } | null>(null)
  const [replace, setReplace] = useState(false)
  const [busy, setBusy] = useState(false)

  const exportUrl = scope === 'teams' ? '/api/agents/export?agents=' : '/api/agents/export'

  const pick = async (f: File | undefined) => {
    if (input.current) input.current.value = ''
    if (!f) return
    try {
      const data = JSON.parse(await f.text()) as Bundle
      if (data.format !== 'agentx-bundle') throw new Error()
      setReplace(false)
      setFile({ name: f.name, data })
    } catch { enqueueSnackbar(t('Tệp không phải bản xuất trợ lý của AgentX'), { variant: 'error' }) }
  }

  const run = async () => {
    if (!file) return
    setBusy(true)
    try {
      const r = await api.post<Report>('/agents/import', { bundle: file.data, replace })
      const n = r.agents.length + r.replaced.length
      enqueueSnackbar(t('Đã nhập {a} trợ lý, {t} đội', { a: n, t: r.teams.length }), { variant: 'success' })
      if (r.skills_missing.length) {
        enqueueSnackbar(t('Thiếu kỹ năng: {list}', { list: r.skills_missing.join(', ') }), { variant: 'warning' })
      }
      qc.invalidateQueries({ queryKey: ['agents'] })
      qc.invalidateQueries({ queryKey: ['teams'] })
      qc.invalidateQueries({ queryKey: ['skills'] })
      setFile(null)
    } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) } finally { setBusy(false) }
  }

  const agents = file?.data.agents ?? []
  const teams = file?.data.teams ?? []
  return (
    <>
      <Button color="secondary" variant="outlined" startIcon={<DocumentDownload size={18} color="currentColor" />}
        href={exportUrl} download>{t('Xuất')}</Button>
      <Button color="secondary" variant="outlined" startIcon={<DocumentUpload size={18} color="currentColor" />}
        onClick={() => input.current?.click()}>{t('Nhập')}</Button>
      <input ref={input} type="file" accept=".json,application/json" hidden onChange={(e) => pick(e.target.files?.[0])} />
      <Dialog open={!!file} onClose={() => !busy && setFile(null)} maxWidth="xs" fullWidth>
        <DialogTitle>{t('Nhập trợ lý và đội')}</DialogTitle>
        <DialogContent>
          <Stack spacing={1.5}>
            <Typography variant="body2" color="text.secondary">{file?.name}</Typography>
            {agents.length > 0 && <Typography variant="body2"><b>{t('{n} trợ lý', { n: agents.length })}:</b> {agents.map((a) => a.name).join(', ')}</Typography>}
            {teams.length > 0 && <Typography variant="body2"><b>{t('{n} đội', { n: teams.length })}:</b> {teams.map((x) => x.name).join(', ')}</Typography>}
            {!!file?.data.skills?.length && <Typography variant="body2">{t('Kèm {n} kỹ năng', { n: file.data.skills.length })}</Typography>}
            <Typography variant="subtitle2" sx={{ pt: 1 }}>{t('Khi trùng tên với cái đã có')}</Typography>
            <RadioGroup value={replace ? 'replace' : 'copy'} onChange={(e) => setReplace(e.target.value === 'replace')}>
              <FormControlLabel value="copy" control={<Radio size="small" />} label={t('Thêm thành bản sao (an toàn)')} />
              <FormControlLabel value="replace" control={<Radio size="small" />} label={t('Thay bằng bản trong tệp')} />
            </RadioGroup>
            {replace && <Alert severity="warning">{t('Prompt, cài đặt và bài học của trợ lý trùng tên sẽ bị thay bằng bản trong tệp.')}</Alert>}
          </Stack>
        </DialogContent>
        <DialogActions sx={{ px: 3, pb: 2 }}>
          <Button color="secondary" onClick={() => setFile(null)} disabled={busy}>{t('Huỷ')}</Button>
          <Button variant="contained" onClick={run} disabled={busy}>{t('Nhập')}</Button>
        </DialogActions>
      </Dialog>
    </>
  )
}
