// "Tiến trình" block: the tools a turn used, as numbered steps. Open while the turn runs, folded to one line after.
// A step that created something (memory, task, schedule) gets an Undo link, so a wrong guess costs one click.
import { Box, Button, CircularProgress, Collapse, Stack, Typography } from '@mui/material'
import { ArrowRight2 } from 'iconsax-react'
import { useEffect, useState } from 'react'
import { useSnackbar } from 'notistack'
import { useQueryClient } from '@tanstack/react-query'
import { api } from '../../api/client'
import type { ToolTrace } from '../../api/types'
import { t as tr } from '../../i18n'

const MAX_DRAWN = 30

const LABEL: Record<string, string> = {
  datetime_now: 'Xem giờ', brain_search: 'Tìm trong bộ não', brain_read: 'Đọc ghi chú', brain_list: 'Xem thư mục',
  brain_write: 'Ghi ghi chú', memory_save: 'Ghi nhớ', memory_list: 'Xem trí nhớ', skill_read: 'Đọc kỹ năng',
  task_create: 'Giao việc nền', task_list: 'Xem nhiệm vụ', schedule_create: 'Đặt lịch', notify_owner: 'Gửi thông báo',
  web_fetch: 'Đọc trang web', run_command: 'Chạy lệnh', image_generate: 'Tạo ảnh', shell: 'Chạy lệnh',
}
const label = (name: string) => { const l = LABEL[name.replace(/^mcp__agentx__/, '')]; return l ? tr(l) : name }

/** What a successful step created, and how to take it back. */
export function undoOf(t: ToolTrace): { what: string; run: () => Promise<unknown>; key: string } | null {
  if (!t.ok || !t.result) return null
  const name = t.name.replace(/^mcp__agentx__/, '')
  if (name === 'memory_save') {
    const m = /memory\/facts\/([^\s)]+)\.md/.exec(t.result)
    return m ? { what: tr('Đã nhớ'), key: 'memory', run: () => api.del(`/memory/${encodeURIComponent(m[1])}`) } : null
  }
  if (name === 'task_create') {
    const m = /Task #(\d+)/.exec(t.result)
    return m ? { what: tr('Đã giao việc #{id}', { id: m[1] }), key: 'tasks', run: () => api.del(`/tasks/${m[1]}`) } : null
  }
  if (name === 'schedule_create') {
    const m = /Schedule #(\d+)/.exec(t.result)
    return m ? { what: tr('Đã đặt lịch'), key: 'schedules', run: () => api.del(`/schedules/${m[1]}`) } : null
  }
  return null
}

const UNDONE_KEY = 'agentx.undone'
const undone = (): string[] => { try { return JSON.parse(localStorage.getItem(UNDONE_KEY) || '[]') } catch { return [] } }

function UndoLine({ t }: { t: ToolTrace }) {
  const u = undoOf(t)
  const mark = `${t.name}:${t.result}`
  const [done, setDoneState] = useState(() => undone().includes(mark))
  const setDone = (v: boolean) => { setDoneState(v); if (v) localStorage.setItem(UNDONE_KEY, JSON.stringify([...undone(), mark].slice(-200))) }
  const qc = useQueryClient()
  const { enqueueSnackbar } = useSnackbar()
  if (!u) return null
  return (
    <Stack direction="row" spacing={1} sx={{ alignItems: 'center', mt: 0.5 }}>
      <Typography variant="caption" sx={{ color: done ? 'text.disabled' : 'success.main', fontWeight: 600, textDecoration: done ? 'line-through' : 'none' }}>✓ {u.what}</Typography>
      {done ? <Typography variant="caption">{tr('Đã hoàn tác')}</Typography> : (
        <Button size="small" sx={{ minWidth: 0, p: 0, fontSize: 12 }} onClick={async () => {
          try { await u.run(); setDone(true); qc.invalidateQueries({ queryKey: [u.key] }) } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) }
        }}>{tr('Hoàn tác')}</Button>
      )}
    </Stack>
  )
}

function Step({ t, n }: { t: ToolTrace; n: number }) {
  const [open, setOpen] = useState(false)
  const color = t.ok === undefined ? '#E58A00' : t.ok ? '#2CA87F' : '#DC2626'
  const args = JSON.stringify(t.args ?? {})
  return (
    <Box sx={{ pl: 1.5, borderLeft: 2, borderColor: 'divider', ml: 0.75, pb: 0.75 }}>
      <Stack direction="row" spacing={1} onClick={() => setOpen(!open)} sx={{ alignItems: 'center', cursor: 'pointer', position: 'relative' }}>
        <Box sx={{ position: 'absolute', left: -19, width: 10, height: 10, borderRadius: '50%', bgcolor: 'background.paper', border: 2, borderColor: color }} />
        {t.ok === undefined && <CircularProgress size={11} />}
        <Typography sx={{ fontSize: 13, fontWeight: 600 }}>{n}. {label(t.name)}</Typography>
        <Typography variant="caption" noWrap sx={{ flex: 1, fontFamily: 'monospace' }}>{args === '{}' ? '' : args.slice(0, 80)}</Typography>
      </Stack>
      <Collapse in={open}>
        <Box component="pre" sx={{ m: 0, mt: 0.5, px: 1.25, py: 1, bgcolor: 'background.default', borderRadius: 1.5, fontSize: 12, whiteSpace: 'pre-wrap', maxHeight: 260, overflow: 'auto' }}>
          {t.name}{'\n'}{JSON.stringify(t.args, null, 2)}{t.result !== undefined ? `\n\n→ ${t.result}` : ''}
        </Box>
      </Collapse>
    </Box>
  )
}

export function Steps({ tools, running }: { tools: ToolTrace[]; running?: boolean }) {
  const [open, setOpen] = useState(!!running)
  useEffect(() => { if (running) setOpen(true) }, [running])
  if (!tools.length) return null
  const failed = tools.filter((t) => t.ok === false).length
  const drawn = tools.slice(-MAX_DRAWN)
  const undoable = tools.filter((t) => undoOf(t))
  return (
    <Box sx={{ mb: 1 }}>
      <Stack direction="row" spacing={0.75} onClick={() => setOpen(!open)} sx={{ alignItems: 'center', cursor: 'pointer', color: 'text.secondary', mb: 0.5 }}>
        {running ? <CircularProgress size={12} /> : <ArrowRight2 size={14} color="currentColor" style={{ transform: open ? 'rotate(90deg)' : 'none', transition: '.15s' }} />}
        <Typography variant="caption" sx={{ fontWeight: 600 }}>
          {running ? tr('Đang làm · bước {n}', { n: tools.length }) : tr('Tiến trình · {n} bước', { n: tools.length })}{failed ? ' · ' + tr('{n} lỗi', { n: failed }) : ''}
        </Typography>
      </Stack>
      <Collapse in={open}>
        <Box sx={{ pt: 0.5 }}>
          {tools.length > MAX_DRAWN && <Typography variant="caption" sx={{ ml: 2 }}>… {tr('{n} bước trước đó', { n: tools.length - MAX_DRAWN })}</Typography>}
          {drawn.map((t, i) => <Step key={t.id || i} t={t} n={tools.length - drawn.length + i + 1} />)}
        </Box>
      </Collapse>
      {!running && undoable.map((t) => <Box key={t.id} sx={{ ml: 2 }}><UndoLine t={t} /></Box>)}
    </Box>
  )
}
