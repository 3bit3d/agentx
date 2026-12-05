import { Alert, Box, Button, Stack, TextField, Typography } from '@mui/material'
import { useEffect, useRef, useState } from 'react'
import { postStream } from '../api/client'
import { PageHeader } from '../components/ui'
import { t } from '../i18n'

interface Line { kind: 'cmd' | 'out' | 'exit' | 'err'; text: string }

export default function Terminal() {
  const [lines, setLines] = useState<Line[]>(() => [{ kind: 'out', text: t('AgentX terminal · lệnh chạy trong thư mục bộ não đang dùng.') + '\n' }])
  const [cmd, setCmd] = useState('')
  const [history, setHistory] = useState<string[]>([])
  const [hIndex, setHIndex] = useState(-1)
  const [abort, setAbort] = useState<AbortController | null>(null)
  const screen = useRef<HTMLDivElement>(null)
  useEffect(() => { screen.current?.scrollTo({ top: screen.current.scrollHeight }) }, [lines])

  const run = async () => {
    const command = cmd.trim()
    if (!command || abort) return
    if (command === 'clear' || command === 'cls') { setLines([]); setCmd(''); return }
    setHistory((h) => [command, ...h].slice(0, 100))
    setHIndex(-1)
    setCmd('')
    setLines((l) => [...l, { kind: 'cmd', text: command }])
    const ctrl = new AbortController()
    setAbort(ctrl)
    try {
      await postStream('/terminal/exec', { command }, (ev) => {
        if (ev.type === 'output') setLines((l) => [...l, { kind: 'out', text: ev.text as string }])
        if (ev.type === 'exit') setLines((l) => [...l, { kind: 'exit', text: `exit ${ev.code}` }])
      }, ctrl.signal)
    } catch (e) {
      if ((e as Error).name !== 'AbortError') setLines((l) => [...l, { kind: 'err', text: (e as Error).message }])
    } finally {
      setAbort(null)
    }
  }

  return (
    <>
      <PageHeader title="Terminal" crumbs={[t('Năng lực')]} subtitle={t('Dòng lệnh chạy thẳng trên máy đang chạy AgentX.')} />
      <Alert severity="warning" sx={{ mb: 2 }}>{t('Lệnh chạy với quyền của tài khoản hệ thống đang chạy AgentX. Chỉ chủ máy mới truy cập được trang này.')}</Alert>
      <Box sx={{ bgcolor: '#0E1116', borderRadius: 3, border: 1, borderColor: '#222831', overflow: 'hidden' }}>
        <Stack direction="row" spacing={0.75} sx={{ px: 2, py: 1.25, borderBottom: '1px solid #222831' }}>
          {['#FF5F57', '#FEBC2E', '#28C840'].map((c) => <Box key={c} sx={{ width: 11, height: 11, borderRadius: '50%', bgcolor: c }} />)}
          <Typography sx={{ color: '#8996A4', fontSize: 12, ml: 1 }}>agentx — shell</Typography>
        </Stack>
        <Box ref={screen} onClick={() => document.getElementById('term-input')?.focus()} sx={{ height: 'calc(100vh - 360px)', minHeight: 300, overflow: 'auto', p: 2, fontFamily: 'ui-monospace, Consolas, monospace', fontSize: 13, color: '#D7DEE6', whiteSpace: 'pre-wrap', wordBreak: 'break-all' }}>
          {lines.map((l, i) => (
            <Box key={i} component="span" sx={{ color: l.kind === 'cmd' ? '#7CC4FF' : l.kind === 'exit' ? '#8996A4' : l.kind === 'err' ? '#FF7B72' : 'inherit', display: l.kind === 'out' ? 'inline' : 'block' }}>
              {l.kind === 'cmd' ? `❯ ${l.text}` : l.text}
            </Box>
          ))}
          <Stack direction="row" sx={{ alignItems: 'center', mt: 0.5 }}>
            <Typography component="span" sx={{ color: '#28C840', fontFamily: 'inherit', fontSize: 13, mr: 1 }}>❯</Typography>
            <TextField id="term-input" variant="standard" fullWidth autoFocus value={cmd} onChange={(e) => setCmd(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') run()
                if (e.key === 'ArrowUp' && history.length) { const i = Math.min(hIndex + 1, history.length - 1); setHIndex(i); setCmd(history[i]) }
                if (e.key === 'ArrowDown') { const i = Math.max(hIndex - 1, -1); setHIndex(i); setCmd(i < 0 ? '' : history[i]) }
                if (e.key === 'c' && e.ctrlKey && abort) abort.abort()
              }}
              slotProps={{ input: { disableUnderline: true, sx: { color: '#fff', fontFamily: 'inherit', fontSize: 13, bgcolor: 'transparent', p: 0 } } }} />
            {abort && <Button size="small" color="error" onClick={() => abort.abort()}>{t('Dừng')}</Button>}
          </Stack>
        </Box>
      </Box>
    </>
  )
}
