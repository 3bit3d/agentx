// Project file tree: folders load when opened; right-click or the row buttons for new, rename and delete.
import { Box, CircularProgress, IconButton, ListItemIcon, Menu, MenuItem, Stack, Tooltip, Typography } from '@mui/material'
import { useQuery } from '@tanstack/react-query'
import { ArrowDown2, ArrowRight2, DocumentText, Edit2, Folder2, FolderAdd, DocumentText1, Trash, Refresh } from 'iconsax-react'
import { useState } from 'react'
import { api } from '../api/client'
import { t } from '../i18n'
import { KIND_COLOR, P, type TreeEntry } from './api'

export type TreeAction = { kind: 'new-file' | 'new-folder' | 'rename' | 'delete'; entry: TreeEntry | null }

function Folder({ pid, path, depth, open, toggle, selected, onOpen, onAction, marks }: {
  pid: string; path: string; depth: number; open: Set<string>; toggle: (p: string) => void; selected: string | null
  onOpen: (p: string) => void; onAction: (a: TreeAction, el?: HTMLElement) => void; marks: Record<string, string>
}) {
  const q = useQuery({ queryKey: ['code-tree', pid, path], queryFn: () => api.get<TreeEntry[]>(`${P(pid)}/tree`, { path }) })
  if (q.isLoading) return <Box sx={{ pl: 2 + depth * 1.5, py: 0.5 }}><CircularProgress size={12} /></Box>
  if (q.error) return <Typography color="error" sx={{ pl: 2 + depth * 1.5, fontSize: 12 }}>{(q.error as Error).message}</Typography>
  return (
    <>
      {(q.data ?? []).map((e) => {
        const isOpen = open.has(e.path)
        const mark = marks[e.path] ?? (e.dir && Object.keys(marks).some((m) => m.startsWith(e.path + '/')) ? 'dot' : '')
        return (
          <Box key={e.path}>
            <Stack direction="row" onClick={() => (e.dir ? toggle(e.path) : onOpen(e.path))}
              onContextMenu={(ev) => { ev.preventDefault(); onAction({ kind: 'rename', entry: e }, ev.currentTarget) }}
              sx={{
                alignItems: 'center', pl: 1 + depth * 1.5, pr: 0.5, py: 0.35, cursor: 'pointer', borderRadius: 1, userSelect: 'none',
                bgcolor: selected === e.path ? 'action.selected' : 'transparent', '&:hover': { bgcolor: 'action.hover' },
                '&:hover .tree-act': { visibility: 'visible' }, opacity: e.heavy ? 0.55 : 1,
              }}>
              <Box sx={{ width: 16, display: 'flex', color: 'text.secondary' }}>{e.dir && (isOpen ? <ArrowDown2 size={12} color="currentColor" /> : <ArrowRight2 size={12} color="currentColor" />)}</Box>
              <Box sx={{ mr: 0.75, display: 'flex', color: e.dir ? '#E58A00' : 'text.secondary' }}>{e.dir ? <Folder2 size={15} color="currentColor" variant="Bold" /> : <DocumentText size={15} color="currentColor" />}</Box>
              <Typography noWrap sx={{ flex: 1, fontSize: 13, color: mark && mark !== 'dot' ? KIND_COLOR[mark] : 'text.primary' }}>{e.name}</Typography>
              {mark === 'dot' && <Box sx={{ width: 6, height: 6, borderRadius: '50%', bgcolor: '#E58A00', mr: 0.5 }} />}
              <IconButton className="tree-act" size="small" aria-label={t('Thao tác')} onClick={(ev) => { ev.stopPropagation(); onAction({ kind: 'rename', entry: e }, ev.currentTarget) }} sx={{ visibility: 'hidden', p: 0.25 }}>
                <Edit2 size={12} color="currentColor" />
              </IconButton>
            </Stack>
            {e.dir && isOpen && <Folder pid={pid} path={e.path} depth={depth + 1} open={open} toggle={toggle} selected={selected} onOpen={onOpen} onAction={onAction} marks={marks} />}
          </Box>
        )
      })}
      {!q.data?.length && depth > 0 && <Typography sx={{ pl: 3 + depth * 1.5, fontSize: 12, color: 'text.secondary' }}>{t('(trống)')}</Typography>}
    </>
  )
}

export function FileTree({ pid, selected, onOpen, onAction, onRefresh, marks }: {
  pid: string; selected: string | null; onOpen: (p: string) => void; onAction: (a: TreeAction) => void; onRefresh: () => void; marks: Record<string, string>
}) {
  const [open, setOpen] = useState<Set<string>>(new Set())
  const [menu, setMenu] = useState<{ el: HTMLElement; entry: TreeEntry } | null>(null)
  const toggle = (p: string) => setOpen((s) => { const n = new Set(s); if (n.has(p)) n.delete(p); else n.add(p); return n })
  const pick = (kind: TreeAction['kind']) => { if (menu) onAction({ kind, entry: menu.entry }); setMenu(null) }
  return (
    <Box sx={{ height: '100%', display: 'flex', flexDirection: 'column' }}>
      <Stack direction="row" sx={{ alignItems: 'center', px: 1.5, py: 0.75 }}>
        <Typography variant="overline" sx={{ flex: 1, color: 'text.secondary' }}>{t('Tệp')}</Typography>
        <Tooltip title={t('Tệp mới')}><IconButton size="small" aria-label={t('Tệp mới')} onClick={() => onAction({ kind: 'new-file', entry: null })}><DocumentText1 size={15} color="currentColor" /></IconButton></Tooltip>
        <Tooltip title={t('Thư mục mới')}><IconButton size="small" aria-label={t('Thư mục mới')} onClick={() => onAction({ kind: 'new-folder', entry: null })}><FolderAdd size={15} color="currentColor" /></IconButton></Tooltip>
        <Tooltip title={t('Làm mới')}><IconButton size="small" aria-label={t('Làm mới')} onClick={onRefresh}><Refresh size={15} color="currentColor" /></IconButton></Tooltip>
      </Stack>
      <Box sx={{ flex: 1, overflow: 'auto', px: 0.5, pb: 2 }}>
        <Folder pid={pid} path="" depth={0} open={open} toggle={toggle} selected={selected} onOpen={onOpen} onAction={(a, el) => el && a.entry && setMenu({ el, entry: a.entry })} marks={marks} />
      </Box>
      <Menu anchorEl={menu?.el} open={!!menu} onClose={() => setMenu(null)}>
        {menu?.entry.dir && <MenuItem onClick={() => pick('new-file')}><ListItemIcon><DocumentText1 size={16} color="currentColor" /></ListItemIcon>{t('Tệp mới trong này')}</MenuItem>}
        {menu?.entry.dir && <MenuItem onClick={() => pick('new-folder')}><ListItemIcon><FolderAdd size={16} color="currentColor" /></ListItemIcon>{t('Thư mục mới trong này')}</MenuItem>}
        <MenuItem onClick={() => pick('rename')}><ListItemIcon><Edit2 size={16} color="currentColor" /></ListItemIcon>{t('Đổi tên / di chuyển')}</MenuItem>
        <MenuItem onClick={() => pick('delete')} sx={{ color: 'error.main' }}><ListItemIcon><Trash size={16} color="#DC2626" /></ListItemIcon>{t('Xoá')}</MenuItem>
      </Menu>
    </Box>
  )
}
