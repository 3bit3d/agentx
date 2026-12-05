import { Box, Button, Card, CardContent, Dialog, DialogActions, DialogContent, DialogTitle, Grid, IconButton, InputAdornment, Stack, Switch, TextField, Typography } from '@mui/material'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useSnackbar } from 'notistack'
import { Add, Book1, DocumentUpload, Edit2, SearchNormal1, Trash } from 'iconsax-react'
import { useRef, useState } from 'react'
import { api, http } from '../api/client'
import type { Skill } from '../api/types'
import { EmptyState, IconBox, PageHeader, useConfirm } from '../components/ui'
import { t } from '../i18n'

export default function Skills() {
  const qc = useQueryClient()
  const { enqueueSnackbar } = useSnackbar()
  const { confirm, dialog } = useConfirm()
  const [q, setQ] = useState('')
  const [edit, setEdit] = useState<Partial<Skill> | null>(null)
  const skills = useQuery({ queryKey: ['skills'], queryFn: () => api.get<Skill[]>('/skills') })
  const list = (skills.data ?? []).filter((s) => `${s.name} ${s.description}`.toLowerCase().includes(q.toLowerCase()))

  const toggle = async (s: Skill, enabled: boolean) => {
    await api.put(`/skills/${s.slug}/enabled`, { enabled })
    qc.invalidateQueries({ queryKey: ['skills'] })
  }
  const save = async () => {
    try {
      await api.post('/skills', { slug: edit?.slug ?? '', name: edit?.name ?? '', description: edit?.description ?? '', body: edit?.body ?? '' })
      setEdit(null)
      qc.invalidateQueries({ queryKey: ['skills'] })
    } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) }
  }
  const fileInput = useRef<HTMLInputElement>(null)
  const [uploading, setUploading] = useState(false)
  /** A skill from this computer: a .zip of the skill folder or a SKILL.md. Asks before replacing one with the same name. */
  const upload = async (file: File | undefined, overwrite = false): Promise<void> => {
    if (!file) return
    setUploading(true)
    try {
      const form = new FormData()
      form.append('file', file)
      form.append('overwrite', String(overwrite))
      const r = await http.post<Skill & { files: number; detail?: string }>('/skills/import', form, { validateStatus: (s) => s < 500 })
      if (r.status === 409) {
        if (await confirm(t('{message} Bản cũ sẽ được chuyển vào thùng rác của bộ não.', { message: r.data.detail ?? '' }))) await upload(file, true)
        return
      }
      if (r.status >= 400) throw new Error(r.data.detail ?? `HTTP ${r.status}`)
      enqueueSnackbar(t('Đã thêm kỹ năng {name} ({n} file)', { name: r.data.name, n: r.data.files }), { variant: 'success' })
      qc.invalidateQueries({ queryKey: ['skills'] })
    } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) } finally { setUploading(false) }
  }
  const remove = async (s: Skill) => {
    if (!(await confirm(t('Xoá kỹ năng {name}?', { name: s.name })))) return
    await api.del(`/skills/${s.slug}`)
    qc.invalidateQueries({ queryKey: ['skills'] })
  }

  return (
    <>
      {dialog}
      <PageHeader title={t('Kỹ năng')} crumbs={[t('Năng lực')]} subtitle={t('Cách làm viết sẵn (SKILL.md). Model nào cũng dùng được, chỉ nạp khi cần.')} actions={<>
        <TextField size="small" placeholder={t('Tìm kỹ năng…')} value={q} onChange={(e) => setQ(e.target.value)} slotProps={{ input: { startAdornment: <InputAdornment position="start"><SearchNormal1 size={16} color="currentColor" /></InputAdornment> } }} />
        <input ref={fileInput} type="file" hidden accept=".zip,.md" onChange={(e) => { upload(e.target.files?.[0]); e.target.value = '' }} />
        <Button variant="outlined" disabled={uploading} startIcon={<DocumentUpload size={18} color="currentColor" />} onClick={() => fileInput.current?.click()}>
          {uploading ? t('Đang tải lên…') : t('Tải skill lên')}
        </Button>
        <Button variant="contained" startIcon={<Add size={18} color="currentColor" />} onClick={() => setEdit({ name: '', description: '', body: t('# Tên kỹ năng\n\n1. Bước một\n2. Bước hai\n') })}>{t('Kỹ năng mới')}</Button>
      </>} />
      <Box sx={{ mb: 3, p: 1.5, color: 'text.secondary', typography: 'body2', textAlign: 'center', border: 1, borderStyle: 'dashed', borderColor: 'divider', borderRadius: 2 }}
        onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); upload(e.dataTransfer.files[0]) }}>
        {t('Tải lên file .zip của thư mục skill (có SKILL.md) hoặc một file SKILL.md. Có thể kéo thả file vào đây.')}
      </Box>
      {list.length === 0 && <EmptyState icon={<Book1 size={26} color="currentColor" />} title={t('Không có kỹ năng')} />}
      <Grid container spacing={3}>
        {list.map((s) => (
          <Grid key={s.slug} size={{ xs: 12, sm: 6, lg: 4 }}>
            <Card sx={{ height: '100%', opacity: s.enabled ? 1 : 0.6 }}>
              <CardContent>
                <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center', mb: 1.5 }}>
                  <IconBox color="#B36AF7"><Book1 size={20} color="currentColor" variant="Bulk" /></IconBox>
                  <Box sx={{ flex: 1, minWidth: 0 }}><Typography variant="h5" noWrap>{s.name}</Typography><Typography variant="caption" sx={{ fontFamily: 'monospace' }}>/{s.slug}</Typography></Box>
                  <Switch checked={s.enabled} onChange={(e) => toggle(s, e.target.checked)} />
                </Stack>
                <Typography color="text.secondary" sx={{ minHeight: 40 }}>{s.description}</Typography>
                <Stack direction="row" sx={{ justifyContent: 'flex-end', mt: 1 }}>
                  <IconButton size="small" aria-label={t('Sửa')} onClick={() => setEdit(s)}><Edit2 size={16} color="currentColor" /></IconButton>
                  <IconButton size="small" aria-label={t('Xoá')} onClick={() => remove(s)}><Trash size={16} color="currentColor" /></IconButton>
                </Stack>
              </CardContent>
            </Card>
          </Grid>
        ))}
      </Grid>
      <Dialog open={!!edit} onClose={() => setEdit(null)} fullWidth maxWidth="md">
        <DialogTitle>{edit?.slug ? t('Sửa {name}', { name: edit.name ?? '' }) : t('Kỹ năng mới')}</DialogTitle>
        {edit && (
          <DialogContent>
            <Stack spacing={2} sx={{ mt: 1 }}>
              <TextField label={t('Tên')} value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} />
              <TextField label={t('Mô tả (khi nào dùng)')} multiline value={edit.description} onChange={(e) => setEdit({ ...edit, description: e.target.value })} helperText={`${edit.description?.length ?? 0}/1024`} error={(edit.description?.length ?? 0) > 1024} />
              <TextField label={t('Hướng dẫn (markdown)')} multiline minRows={10} value={edit.body} onChange={(e) => setEdit({ ...edit, body: e.target.value })} sx={{ '& textarea': { fontFamily: 'monospace', fontSize: 13 } }} />
            </Stack>
          </DialogContent>
        )}
        <DialogActions sx={{ px: 3, pb: 2 }}><Button color="secondary" onClick={() => setEdit(null)}>{t('Huỷ')}</Button><Button variant="contained" onClick={save}>{t('Lưu')}</Button></DialogActions>
      </Dialog>
    </>
  )
}
