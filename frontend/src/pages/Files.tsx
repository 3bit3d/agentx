import {
  Box, Breadcrumbs, Button, Dialog, DialogActions, DialogContent, DialogTitle, Grid, IconButton, InputAdornment, Link,
  List, ListItemButton, ListItemIcon, ListItemText, Stack, Tab, Tabs, TextField, Tooltip, Typography,
} from '@mui/material'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useSnackbar } from 'notistack'
import { DocumentDownload, DocumentText, DocumentUpload, Edit2, Folder2, FolderAdd, Add, SearchNormal1, Share, Trash } from 'iconsax-react'
import { useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api, http } from '../api/client'
import type { FileEntry } from '../api/types'
import { ShareDialog } from '../components/share/ShareDialog'
import { EmptyState, MainCard, Markdown, PageHeader, timeAgo, useConfirm } from '../components/ui'
import { t } from '../i18n'

const TEXT = /\.(md|txt|json|ya?ml|csv|html|css|js|ts|py|toml|xml)$/i
const IMAGE = /\.(png|jpe?g|gif|webp|svg)$/i

export default function Files() {
  const qc = useQueryClient()
  const { enqueueSnackbar } = useSnackbar()
  const { confirm, dialog } = useConfirm()
  const [params, setParams] = useSearchParams()
  const [dir, setDir] = useState('')
  const [open, setOpen] = useState<string | null>(params.get('open'))
  const [draft, setDraft] = useState<string | null>(null)
  const [tab, setTab] = useState<'preview' | 'edit'>('preview')
  const [query, setQuery] = useState('')
  const [ask, setAsk] = useState<{ kind: 'file' | 'folder' | 'rename'; value: string } | null>(null)
  const upInput = useRef<HTMLInputElement>(null)
  const [sharing, setSharing] = useState(false)

  useEffect(() => {
    const p = params.get('open')
    if (p) { setOpen(p); setDir(p.split('/').slice(0, -1).join('/')); setParams({}, { replace: true }) }
  }, [params, setParams])

  const tree = useQuery({ queryKey: ['files', dir], queryFn: () => api.get<FileEntry[]>('/files/tree', { path: dir }) })
  const hits = useQuery({ queryKey: ['files-search', query], queryFn: () => api.get<{ path: string; title: string; snippet: string }[]>('/files/search', { q: query }), enabled: query.length > 1 })
  const file = useQuery({ queryKey: ['file', open], queryFn: () => api.get<{ content: string }>('/files/read', { path: open }), enabled: !!open && TEXT.test(open) })
  useEffect(() => { setDraft(null); setTab('preview') }, [open])

  const refresh = () => qc.invalidateQueries({ queryKey: ['files'] })
  const save = async () => {
    if (!open || draft === null) return
    await api.put('/files/write', { path: open, content: draft })
    enqueueSnackbar(t('Đã lưu'), { variant: 'success' })
    qc.invalidateQueries({ queryKey: ['file', open] })
    setDraft(null)
    setTab('preview')
  }
  const remove = async (path: string) => {
    if (!(await confirm(t('Xoá mục này?'), t('{path} sẽ được chuyển vào .trash của bộ não (khôi phục được).', { path })))) return
    await api.del('/files', { path })
    if (open === path) setOpen(null)
    refresh()
  }
  const submitAsk = async () => {
    if (!ask?.value.trim()) return
    const target = [dir, ask.value.trim()].filter(Boolean).join('/')
    try {
      if (ask.kind === 'folder') await api.post('/files/mkdir', { path: target })
      else if (ask.kind === 'file') {
        const path = /\.\w+$/.test(target) ? target : `${target}.md`
        await api.put('/files/write', { path, content: `# ${ask.value.trim()}\n` })
        setOpen(path)
      } else if (open) {
        const res = await api.post<{ path: string }>('/files/move', { src: open, dst: [open.split('/').slice(0, -1).join('/'), ask.value.trim()].filter(Boolean).join('/') })
        setOpen(res.path)
      }
      setAsk(null)
      refresh()
    } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) }
  }
  const upload = async (files: FileList | null) => {
    if (!files?.length) return
    const form = new FormData()
    form.append('folder', dir)
    Array.from(files).forEach((f) => form.append('files', f))
    await http.post('/files/upload', form)
    enqueueSnackbar(t('Đã tải lên {n} file', { n: files.length }), { variant: 'success' })
    refresh()
  }

  const crumbs = dir ? dir.split('/') : []
  const content = draft ?? file.data?.content ?? ''
  return (
    <>
      {dialog}
      <PageHeader title={t('Tệp tin')} crumbs={[t('Bộ não')]} subtitle={t('Bộ não là một thư mục markdown, mở được bằng Obsidian.')} actions={<>
        <Button variant="outlined" startIcon={<FolderAdd size={18} color="currentColor" />} onClick={() => setAsk({ kind: 'folder', value: '' })}>{t('Thư mục')}</Button>
        <Button variant="outlined" startIcon={<DocumentUpload size={18} color="currentColor" />} onClick={() => upInput.current?.click()}>{t('Tải lên')}</Button>
        <Button variant="contained" startIcon={<Add size={18} color="currentColor" />} onClick={() => setAsk({ kind: 'file', value: '' })}>{t('Ghi chú mới')}</Button>
        <input ref={upInput} type="file" hidden multiple onChange={(e) => { upload(e.target.files); e.target.value = '' }} />
      </>} />
      <Grid container spacing={3}>
        <Grid size={{ xs: 12, md: 4 }}>
          <MainCard content={false} sx={{ height: 'calc(100vh - 230px)', display: 'flex', flexDirection: 'column' }}>
            <Box sx={{ p: 2, borderBottom: 1, borderColor: 'divider' }}>
              <TextField size="small" fullWidth placeholder={t('Tìm theo tên hoặc nội dung…')} value={query} onChange={(e) => setQuery(e.target.value)}
                slotProps={{ input: { startAdornment: <InputAdornment position="start"><SearchNormal1 size={16} color="currentColor" /></InputAdornment> } }} />
              {!query && (
                <Breadcrumbs sx={{ mt: 1.5, fontSize: 13 }}>
                  <Link component="button" onClick={() => setDir('')} underline="hover">{t('Gốc')}</Link>
                  {crumbs.map((c, i) => <Link key={i} component="button" underline="hover" onClick={() => setDir(crumbs.slice(0, i + 1).join('/'))}>{c}</Link>)}
                </Breadcrumbs>
              )}
            </Box>
            <List sx={{ flex: 1, overflow: 'auto', p: 1 }} onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); upload(e.dataTransfer.files) }}>
              {query.length > 1
                ? (hits.data ?? []).map((h) => (
                  <ListItemButton key={h.path} onClick={() => setOpen(h.path)} selected={open === h.path}>
                    <ListItemText primary={h.title} secondary={h.snippet} slotProps={{ secondary: { noWrap: true } }} />
                  </ListItemButton>
                ))
                : (tree.data ?? []).map((f) => (
                  <ListItemButton key={f.path} selected={open === f.path} onClick={() => (f.type === 'dir' ? setDir(f.path) : setOpen(f.path))} sx={{ '&:hover .del': { opacity: 1 } }}>
                    <ListItemIcon sx={{ minWidth: 34 }}>{f.type === 'dir' ? <Folder2 size={18} color="#E58A00" variant="Bulk" /> : <DocumentText size={18} color="#4680FF" variant="Bulk" />}</ListItemIcon>
                    <ListItemText primary={f.name} secondary={f.type === 'file' ? timeAgo(f.modified) : undefined} />
                    <IconButton className="del" size="small" aria-label={t('Xoá')} sx={{ opacity: 0 }} onClick={(e) => { e.stopPropagation(); remove(f.path) }}><Trash size={14} color="currentColor" /></IconButton>
                  </ListItemButton>
                ))}
              {!query && tree.data?.length === 0 && <EmptyState title={t('Thư mục trống')} text={t('Kéo thả file vào đây để tải lên.')} />}
            </List>
          </MainCard>
        </Grid>
        <Grid size={{ xs: 12, md: 8 }}>
          <MainCard content={false} sx={{ height: 'calc(100vh - 230px)', display: 'flex', flexDirection: 'column' }}>
            {!open ? <EmptyState icon={<DocumentText size={26} color="currentColor" />} title={t('Chọn một file')} text={t('Xem, sửa, đổi tên hoặc tải về.')} /> : (
              <>
                <Stack direction="row" spacing={1} sx={{ alignItems: 'center', px: 2.5, py: 1, borderBottom: 1, borderColor: 'divider' }}>
                  <Typography variant="h5" noWrap sx={{ flex: 1 }}>{open}</Typography>
                  {TEXT.test(open) && <Tabs value={tab} onChange={(_, v) => setTab(v)}><Tab value="preview" label={t('Xem')} /><Tab value="edit" label={t('Sửa')} /></Tabs>}
                  {TEXT.test(open) && <Tooltip title={t('Chia sẻ link chỉ xem')}><IconButton onClick={() => setSharing(true)}><Share size={18} color="currentColor" /></IconButton></Tooltip>}
                  <Tooltip title={t('Đổi tên')}><IconButton onClick={() => setAsk({ kind: 'rename', value: open.split('/').pop() ?? '' })}><Edit2 size={18} color="currentColor" /></IconButton></Tooltip>
                  <Tooltip title={t('Tải về')}><IconButton component="a" href={`/api/files/raw?path=${encodeURIComponent(open)}`}><DocumentDownload size={18} color="currentColor" /></IconButton></Tooltip>
                  <Tooltip title={t('Xoá')}><IconButton onClick={() => remove(open)}><Trash size={18} color="currentColor" /></IconButton></Tooltip>
                </Stack>
                <Box sx={{ flex: 1, overflow: 'auto', p: tab === 'edit' ? 0 : 3 }}>
                  {IMAGE.test(open) ? <Box component="img" src={`/api/files/raw?path=${encodeURIComponent(open)}`} sx={{ maxWidth: '100%', m: 3 }} />
                    : !TEXT.test(open) ? <EmptyState title={t('Không xem trước được')} text={t('Tải file về để mở.')} />
                    : tab === 'edit'
                      ? <TextField multiline fullWidth value={content} onChange={(e) => setDraft(e.target.value)} onKeyDown={(e) => { if ((e.ctrlKey || e.metaKey) && e.key === 's') { e.preventDefault(); save() } }}
                          sx={{ '& .MuiOutlinedInput-root': { fontFamily: 'ui-monospace, Consolas, monospace', fontSize: 13, alignItems: 'flex-start', minHeight: '100%', borderRadius: 0 }, '& fieldset': { border: 'none' }, height: '100%' }} />
                      : open.endsWith('.md') ? <Markdown>{content}</Markdown> : <Box component="pre" sx={{ m: 0, fontSize: 13, whiteSpace: 'pre-wrap' }}>{content}</Box>}
                </Box>
                {draft !== null && (
                  <Stack direction="row" spacing={1} sx={{ justifyContent: 'flex-end', p: 1.5, borderTop: 1, borderColor: 'divider' }}>
                    <Button color="secondary" onClick={() => setDraft(null)}>{t('Huỷ')}</Button>
                    <Button variant="contained" onClick={save}>{t('Lưu (Ctrl+S)')}</Button>
                  </Stack>
                )}
              </>
            )}
          </MainCard>
        </Grid>
      </Grid>
      <Dialog open={!!ask} onClose={() => setAsk(null)} maxWidth="xs" fullWidth>
        <DialogTitle>{ask?.kind === 'folder' ? t('Thư mục mới') : ask?.kind === 'file' ? t('Ghi chú mới') : t('Đổi tên')}</DialogTitle>
        <DialogContent><TextField autoFocus fullWidth sx={{ mt: 1 }} value={ask?.value ?? ''} onChange={(e) => ask && setAsk({ ...ask, value: e.target.value })} onKeyDown={(e) => e.key === 'Enter' && submitAsk()}
          helperText={ask?.kind !== 'rename' ? t('Trong: /{dir}', { dir }) : undefined} /></DialogContent>
        <DialogActions sx={{ px: 3, pb: 2 }}><Button color="secondary" onClick={() => setAsk(null)}>{t('Huỷ')}</Button><Button variant="contained" onClick={submitAsk}>{t('Xong')}</Button></DialogActions>
      </Dialog>
      {open && <ShareDialog open={sharing} onClose={() => setSharing(false)} kind="note" id={open} />}
    </>
  )
}
