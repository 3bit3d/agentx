// Real terminals for a project (xterm.js over a WebSocket). They keep running when the page closes and replay
// their recent output when it comes back.
import { Box, Button, IconButton, Stack, Tab, Tabs, Tooltip, Typography } from '@mui/material'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Add, CloseCircle } from 'iconsax-react'
import { useSnackbar } from 'notistack'
import { useEffect, useRef, useState } from 'react'
import { FitAddon } from '@xterm/addon-fit'
import { Terminal } from '@xterm/xterm'
import '@xterm/xterm/css/xterm.css'
import { api } from '../api/client'
import { t } from '../i18n'
import { P, type TermInfo } from './api'

function Screen({ id, visible }: { id: string; visible: boolean }) {
  const host = useRef<HTMLDivElement>(null)
  const fit = useRef<FitAddon | null>(null)
  const sock = useRef<WebSocket | null>(null)

  useEffect(() => {
    const term = new Terminal({
      fontFamily: 'ui-monospace, "Cascadia Code", Consolas, monospace', fontSize: 13, cursorBlink: true, scrollback: 5000,
      theme: { background: '#0E1116', foreground: '#D7DEE6', cursor: '#7CC4FF', selectionBackground: '#264F78' },
    })
    const f = new FitAddon()
    term.loadAddon(f)
    term.open(host.current!)
    fit.current = f
    let closed = false
    let retry: ReturnType<typeof setTimeout>
    const connect = () => {
      const ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/api/code/terminals/${id}/ws`)
      sock.current = ws
      let first = true
      ws.onopen = () => { try { f.fit() } catch { /* hidden */ } ws.send(JSON.stringify({ type: 'resize', cols: term.cols, rows: term.rows })) }
      ws.onmessage = (m) => {
        const msg = JSON.parse(m.data)
        if (msg.type === 'out') {
          if (first) { term.reset(); first = false }  // replay after reconnect: start clean
          term.write(msg.data)
        } else if (msg.type === 'exit') term.write(`\r\n\x1b[90m[${t('Đã thoát, mã {code}', { code: msg.code })}]\x1b[0m\r\n`)
      }
      ws.onclose = (e) => {
        if (closed || e.code === 4404) return
        retry = setTimeout(connect, 2000)
      }
    }
    connect()
    const input = term.onData((d) => sock.current?.readyState === 1 && sock.current.send(JSON.stringify({ type: 'in', data: d })))
    const resize = term.onResize(({ cols, rows }) => sock.current?.readyState === 1 && sock.current.send(JSON.stringify({ type: 'resize', cols, rows })))
    const ro = new ResizeObserver(() => { try { f.fit() } catch { /* not laid out */ } })
    ro.observe(host.current!)
    return () => { closed = true; clearTimeout(retry); ro.disconnect(); input.dispose(); resize.dispose(); sock.current?.close(); term.dispose() }
  }, [id])

  useEffect(() => { if (visible) setTimeout(() => { try { fit.current?.fit() } catch { /* */ } }, 30) }, [visible])

  return <Box ref={host} sx={{ display: visible ? 'block' : 'none', height: '100%', px: 1, pt: 0.5, '& .xterm': { height: '100%' } }} />
}

export function TerminalPanel({ pid }: { pid: string }) {
  const qc = useQueryClient()
  const { enqueueSnackbar } = useSnackbar()
  const terms = useQuery({ queryKey: ['code-terms', pid], queryFn: () => api.get<TermInfo[]>(`${P(pid)}/terminals`) })
  const [active, setActive] = useState<string | null>(null)
  const list = terms.data ?? []
  const current = list.find((x) => x.id === active)?.id ?? list[0]?.id ?? null

  const open = async () => {
    try {
      const term = await api.post<TermInfo>(`${P(pid)}/terminals`)
      await qc.invalidateQueries({ queryKey: ['code-terms', pid] })
      setActive(term.id)
    } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) }
  }
  const close = async (id: string) => {
    await api.del(`/code/terminals/${id}`)
    qc.invalidateQueries({ queryKey: ['code-terms', pid] })
  }

  return (
    <Box sx={{ height: '100%', display: 'flex', flexDirection: 'column', bgcolor: '#0E1116' }}>
      <Stack direction="row" sx={{ alignItems: 'center', borderBottom: '1px solid #222831', minHeight: 34 }}>
        <Tabs value={current ?? false} onChange={(_, v) => setActive(v)} variant="scrollable" sx={{ minHeight: 34, '& .MuiTab-root': { minHeight: 34, py: 0, color: '#8996A4', textTransform: 'none', fontSize: 12.5 }, '& .Mui-selected': { color: '#D7DEE6 !important' } }}>
          {list.map((x) => (
            <Tab key={x.id} value={x.id} label={<Stack direction="row" spacing={0.5} sx={{ alignItems: 'center' }}>
              <span>{x.title}{x.alive ? '' : ' ✕'}</span>
              <Box component="span" role="button" aria-label={t('Đóng terminal')} onClick={(e) => { e.stopPropagation(); close(x.id) }} sx={{ display: 'flex', opacity: 0.6, '&:hover': { opacity: 1 } }}><CloseCircle size={13} color="currentColor" /></Box>
            </Stack>} />
          ))}
        </Tabs>
        <Tooltip title={t('Terminal mới')}><IconButton size="small" onClick={open} aria-label={t('Terminal mới')} sx={{ color: '#8996A4' }}><Add size={16} color="currentColor" /></IconButton></Tooltip>
      </Stack>
      <Box sx={{ flex: 1, minHeight: 0 }}>
        {list.map((x) => <Screen key={x.id} id={x.id} visible={x.id === current} />)}
        {!list.length && !terms.isLoading && (
          <Stack spacing={1} sx={{ height: '100%', alignItems: 'center', justifyContent: 'center' }}>
            <Typography sx={{ color: '#8996A4', fontSize: 13 }}>{t('Terminal chạy trong thư mục dự án, không mang theo khoá bí mật của AgentX.')}</Typography>
            <Button size="small" variant="outlined" onClick={open} startIcon={<Add size={16} color="currentColor" />}>{t('Mở terminal')}</Button>
          </Stack>
        )}
      </Box>
    </Box>
  )
}
