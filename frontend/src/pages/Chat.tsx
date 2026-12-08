import {
  Alert, AvatarGroup, Box, Button, ButtonBase, Chip, CircularProgress, Divider, IconButton, InputAdornment, List, ListItemButton,
  ListItemText, Menu, MenuItem, MenuList, Paper, Stack, TextField, ToggleButton, ToggleButtonGroup, Tooltip, Typography,
} from '@mui/material'
import { alpha } from '@mui/material/styles'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useSnackbar } from 'notistack'
import { Add, Call, Category, CloseCircle, DocumentDownload, Edit2, Paperclip2, SearchNormal1, Send2, Share, Star1, Stop, Trash, Profile2User } from 'iconsax-react'
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { api, follow, http, type StreamEvent } from '../api/client'
import type { Agent, ChatMessage, ChatSession, Reaction, ToolTrace } from '../api/types'
import ModelEffort, { type ModelPick } from '../components/chat/ModelEffort'
import { XMark } from '../components/Logo'
import { brainUrl, timeAgo, useConfirm } from '../components/ui'
import { Message } from '../components/chat/Message'
import { CodeTurnCard, ProjectPicker } from '../components/chat/CodeTurn'
import { ShareDialog } from '../components/share/ShareDialog'
import { PlanChip } from '../components/PlanMeter'
import { MarksRail, PinBar } from '../components/chat/Rail'
import { AgentAvatar, STATE } from '../components/agents/AgentAvatar'
import { GroupDialog } from '../components/chat/GroupDialog'
import { CallPanel } from '../components/voice/CallPanel'
import { LiveCallPanel } from '../components/voice/LiveCallPanel'
import { MicButton } from '../components/voice/MicButton'
import { useVoiceOptions } from '../voice/options'
import { t } from '../i18n'

const ROUTED: Record<string, string> = { fast: 'nhanh', main: 'chính', deep: 'mạnh' }

type Mode = 'suggest' | 'auto' | 'full'
type SessionDetail = ChatSession & { messages: ChatMessage[]; active_run: string | null }
interface LiveTurn { text: string; tools: ToolTrace[]; error?: string; model?: string; name?: string }
interface Pending { text: string; attachments: string[] }

const IMAGE = /\.(png|jpe?g|webp|gif)$/i
const DEFAULT_AGENT = '-'
const SLASH = [
  ['/new', 'Cuộc trò chuyện mới'], ['/stop', 'Dừng câu trả lời'], ['/retry', 'Trả lời lại câu cuối'],
  ['/compact', 'Tóm tắt phần cũ cho gọn ngữ cảnh'], ['/agent <slug>', 'Đổi trợ lý cho cuộc này'],
  ['/model <provider:model>', 'Ghim model cho cuộc này'], ['/export', 'Tải cuộc trò chuyện (.md)'], ['/help', 'Danh sách lệnh'],
]

export default function Chat() {
  const { sessionId } = useParams()
  const navigate = useNavigate()
  // A new chat is only a draft (/chat?agent=…&project=…) until its first message: empty chats are never saved.
  const [searchParams] = useSearchParams()
  const draftAgent = sessionId ? null : searchParams.get('agent') || null
  const draftProject = sessionId ? null : searchParams.get('project') || null
  const draftMembers = sessionId ? [] : (searchParams.get('members') || '').split(',').filter(Boolean)
  const [grouping, setGrouping] = useState(false)
  const qc = useQueryClient()
  const { enqueueSnackbar } = useSnackbar()
  const { confirm, dialog } = useConfirm()
  const [text, setText] = useState('')
  const [sharing, setSharing] = useState(false)
  const [mode, setMode] = useState<Mode>(() => (localStorage.getItem('agentx.mode.run') as Mode) || 'auto')
  const [live, setLive] = useState<LiveTurn | null>(null)
  const [runId, setRunId] = useState<string | null>(null)
  const [pending, setPending] = useState<Pending | null>(null)
  const [attachments, setAttachments] = useState<string[]>([])
  const [quote, setQuote] = useState('')
  const [suggestion, setSuggestion] = useState('')
  const [search, setSearch] = useState('')
  const [agentMenu, setAgentMenu] = useState<HTMLElement | null>(null)
  const [call, setCall] = useState(false)
  const [dictating, setDictating] = useState('')
  const voiceOptions = useVoiceOptions()
  const runRef = useRef<string | null>(null)
  const scroller = useRef<HTMLDivElement>(null)
  const input = useRef<HTMLTextAreaElement>(null)
  const closeStream = useRef<() => void>(() => {})
  const fileInput = useRef<HTMLInputElement>(null)

  // model + effort for a chat not created yet: the last choice, kept for the next new chat
  const [draftPick, setDraftPick] = useState<ModelPick>(() => {
    try { return { model: null, effort: '', ...JSON.parse(localStorage.getItem('agentx.chat.pick') || '{}') } } catch { return { model: null, effort: '' } }
  })
  const choosePick = async (pick: ModelPick) => {
    setDraftPick(pick)
    localStorage.setItem('agentx.chat.pick', JSON.stringify(pick))
    if (!sessionId) return
    await api.patch(`/chat/sessions/${sessionId}`, { model: pick.model, effort: pick.effort })
    qc.invalidateQueries({ queryKey: ['session', sessionId] })
  }
  const sessions = useQuery({ queryKey: ['sessions'], queryFn: () => api.get<ChatSession[]>('/chat/sessions') })
  const searchHits = useQuery({ queryKey: ['chat-search', search], queryFn: () => api.get<{ session_id: string; title: string; snippet: string }[]>('/chat/search', { q: search }), enabled: search.trim().length > 1 })
  const session = useQuery({
    queryKey: ['session', sessionId],
    queryFn: () => api.get<SessionDetail>(`/chat/sessions/${sessionId}`),
    enabled: !!sessionId,
  })
  const agents = useQuery({ queryKey: ['agents'], queryFn: () => api.get<Agent[]>('/agents') })

  // Which assistant's chats the list shows: 'all', DEFAULT_AGENT (AgentX itself) or an agent slug.
  const [agentFilter, setAgentFilterState] = useState<string>(() => localStorage.getItem('agentx.chat.agent') || 'all')
  const setAgentFilter = (v: string) => { setAgentFilterState(v); localStorage.setItem('agentx.chat.agent', v) }
  const agentBySlug = new Map((agents.data ?? []).map((a) => [a.slug, a]))
  const agentKey = (s: ChatSession) => s.agent || DEFAULT_AGENT
  const counts = new Map<string, number>()
  for (const s of sessions.data ?? []) counts.set(agentKey(s), (counts.get(agentKey(s)) ?? 0) + 1)
  // a filter on an assistant that was deleted and has no chats left falls back to all
  const filter = agentFilter === 'all' || agentFilter === DEFAULT_AGENT || agentBySlug.has(agentFilter) || counts.has(agentFilter) ? agentFilter : 'all'
  const shownSessions = (sessions.data ?? []).filter((s) => filter === 'all' || agentKey(s) === filter)
  const filterAgent = filter === 'all' || filter === DEFAULT_AGENT ? undefined : filter

  const scrollDown = useCallback(() => {
    requestAnimationFrame(() => scroller.current?.scrollTo({ top: scroller.current.scrollHeight, behavior: 'smooth' }))
  }, [])

  const suggestNext = useCallback(async (sid: string) => {
    try {
      const r = await api.post<{ text: string }>(`/chat/sessions/${sid}/suggest`)
      setSuggestion((cur) => (cur === '' ? r.text : cur))
    } catch { /* a missing suggestion is not worth a toast */ }
  }, [])

  const attach = useCallback((rid: string, sid: string) => {
    closeStream.current()
    setRunId(rid)
    setSuggestion('')
    setLive({ text: '', tools: [] })
    let failed = false
    closeStream.current = follow(`/chat/runs/${rid}/events`, (ev: StreamEvent) => {
      if (ev.type === 'error') failed = true
      if (ev.type === 'saved' && ev.agent) { setPending(null); qc.invalidateQueries({ queryKey: ['session', sid] }) }
      setLive((cur) => {
        const t = cur ?? { text: '', tools: [] }
        switch (ev.type) {
          // a group chat: each agent's answer is its own bubble; a finished one is saved and shown from the server
          case 'agent_turn': return { text: '', tools: [], name: ev.name as string }
          case 'agent_pass': return { text: '', tools: [] }
          case 'saved': return ev.agent ? { text: '', tools: [] } : t
          case 'start': return { ...t, model: `${ev.provider}${ev.model ? ' · ' + ev.model : ''}` }
          case 'text': return { ...t, text: t.text + (ev.text as string) }
          case 'tool_call': return t.tools.some((x) => x.id === ev.id) ? t : { ...t, tools: [...t.tools, { id: ev.id as string, name: ev.name as string, args: ev.args as Record<string, unknown> }] }
          case 'tool_result': return { ...t, tools: t.tools.map((x) => (x.id === ev.id ? { ...x, ok: ev.ok as boolean, result: ev.result as string } : x)) }
          case 'error': return { ...t, error: ev.message as string }
          default: return t
        }
      })
      scrollDown()
    }, async () => {
      await qc.invalidateQueries({ queryKey: ['session', sid] })
      qc.invalidateQueries({ queryKey: ['sessions'] })
      setLive(null)
      setRunId(null)
      setPending(null)
      if (!failed) suggestNext(sid)
    })
  }, [qc, scrollDown, suggestNext])

  // Re-attach to a turn still running on the server (after a reload or switching chats).
  useEffect(() => {
    if (session.data?.active_run && session.data.active_run !== runId && sessionId) attach(session.data.active_run, sessionId)
  }, [session.data?.active_run]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => closeStream.current(), [])
  useEffect(() => { closeStream.current(); setLive(null); setRunId(null); setPending(null); setSuggestion(''); setQuote('') }, [sessionId])
  useEffect(() => { scrollDown() }, [session.data?.messages.length, scrollDown])

  const stop = useCallback(async () => {
    if (runId) await api.post(`/chat/runs/${runId}/stop`)
  }, [runId])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape' && runId) stop() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [runId, stop])

  const refresh = () => sessionId && qc.invalidateQueries({ queryKey: ['session', sessionId] })
  /** Change one message in the cached session at once, so a pin or reaction does not wait for a refetch. */
  const patchMessage = (id: number, change: Partial<ChatMessage>) =>
    qc.setQueryData<SessionDetail>(['session', sessionId], (d) => d && { ...d, messages: d.messages.map((m) => (m.id === id ? { ...m, ...change } : m)) })

  /** Open an empty draft; nothing is stored until the first message is sent. */
  const newChat = (agent?: string | null, project?: string | null, members?: string[]) => {
    const q = new URLSearchParams()
    if (members?.length) q.set('members', members.join(','))
    else if (agent) q.set('agent', agent)
    if (project) q.set('project', project)
    const qs = q.toString()
    navigate(qs ? `/chat?${qs}` : '/chat')
  }
  /** Store the draft as a real chat: called by the first message (or a voice call that starts speaking). */
  const createSession = async () => {
    const s = await api.post<ChatSession>('/chat/sessions', { agent: draftAgent, project_id: draftProject, model: draftPick.model, effort: draftPick.effort, members: draftMembers })
    qc.invalidateQueries({ queryKey: ['sessions'] })
    navigate(`/chat/${s.id}`, { replace: true })
    return s
  }

  /** Send a message. Text and files default to the composer; replies, retries and buttons pass their own. */
  const send = async (raw?: string, files?: string[], opts?: { voice?: boolean }) => {
    const fromComposer = raw === undefined
    let body = (raw ?? text).trim()
    if (!body || runId) return
    if (fromComposer && body.startsWith('/') && (await runSlash(body))) { setText(''); return }
    if (fromComposer && quote) body = `${quote.split('\n').map((l) => `> ${l}`).join('\n')}\n\n${body}`
    const sendFiles = files ?? (fromComposer ? attachments : [])
    const sid = sessionId ?? (await createSession()).id
    if (fromComposer) { setText(''); setQuote('') }
    setSuggestion('')
    setPending({ text: body, attachments: sendFiles })
    scrollDown()
    try {
      const { run_id } = await api.post<{ run_id: string }>(`/chat/sessions/${sid}/messages`, { text: body, mode, attachments: sendFiles, voice: !!opts?.voice })
      if (fromComposer) setAttachments([])
      attach(run_id, sid)
    } catch (e) {
      setPending(null)
      if (fromComposer) setText(raw ?? text)
      enqueueSnackbar((e as Error).message, { variant: 'error' })
    }
  }

  runRef.current = runId
  /** One spoken turn from a call. Talking over an answer that is still being written stops it first. */
  const sayInCall = async (spoken: string) => {
    if (runRef.current) {
      await stop()
      for (let i = 0; i < 50 && runRef.current; i++) await new Promise((r) => setTimeout(r, 100))
    }
    await send(spoken, [], { voice: true })
  }
  const startCall = () => setCall(true)  // the chat is created by the first spoken turn

  const rewind = (messageId: number) =>
    api.post<{ removed: number; text: string; attachments: string[] }>(`/chat/sessions/${sessionId}/rewind`, { message_id: messageId })

  /** Drop the last answer and ask the same question again. */
  const regenerate = async () => {
    const msgs = session.data?.messages ?? []
    const lastUser = [...msgs].reverse().find((m) => m.role === 'user')
    if (!lastUser || runId) return
    try {
      const r = await rewind(lastUser.id)
      await qc.invalidateQueries({ queryKey: ['session', sessionId] })
      send(r.text, r.attachments)
    } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) }
  }

  /** Take a question back into the composer; it and everything after it leave the chat. */
  const editMessage = async (m: ChatMessage) => {
    const after = (session.data?.messages ?? []).filter((x) => x.id > m.id).length
    if (after > 1 && !(await confirm(t('Sửa câu hỏi này?'), t('Câu hỏi và {n} tin nhắn sau nó sẽ bị gỡ khỏi cuộc trò chuyện để bạn sửa rồi gửi lại.', { n: after })))) return
    try {
      const r = await rewind(m.id)
      setText(r.text)
      setAttachments(r.attachments)
      setQuote('')
      await refresh()
      input.current?.focus()
    } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) }
  }

  const pin = async (m: ChatMessage, pinned: boolean) => {
    patchMessage(m.id, { pinned })
    try { await api.put(`/chat/sessions/${sessionId}/messages/${m.id}/pin`, { pinned }) } catch (e) { refresh(); enqueueSnackbar((e as Error).message, { variant: 'error' }) }
  }
  const react = async (m: ChatMessage, r: Reaction | null) => {
    patchMessage(m.id, { reaction: r })
    try {
      await api.put(`/chat/sessions/${sessionId}/messages/${m.id}/reaction`, r ?? { value: null })
      if (r && (r.reasons.length || r.comment)) enqueueSnackbar(t('Cảm ơn góp ý. AgentX sẽ học từ đây.'), { variant: 'success' })
    } catch (e) { refresh(); enqueueSnackbar((e as Error).message, { variant: 'error' }) }
  }

  const runSlash = async (raw: string): Promise<boolean> => {
    const [cmd, ...rest] = raw.trim().split(/\s+/)
    const arg = rest.join(' ')
    switch (cmd) {
      case '/new': newChat(sessionId ? session.data?.agent : draftAgent); return true
      case '/stop': await stop(); return true
      case '/help': enqueueSnackbar(SLASH.map((s) => s[0]).join('  '), { variant: 'info' }); return true
      case '/export': if (sessionId) window.open(`/api/chat/sessions/${sessionId}/export`); return true
      case '/retry': await regenerate(); return true
      case '/compact': {
        if (!sessionId) return true
        try {
          const r = await api.post<{ compacted: number }>(`/chat/sessions/${sessionId}/compact`)
          enqueueSnackbar(r.compacted ? t('Đã tóm tắt {n} tin nhắn cũ', { n: r.compacted }) : t('Cuộc trò chuyện còn ngắn, chưa cần tóm tắt'), { variant: r.compacted ? 'success' : 'info' })
          refresh()
        } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) }
        return true
      }
      case '/agent': case '/model': {
        if (!sessionId) {  // a draft keeps the choice until its first message creates the chat
          if (cmd === '/agent') newChat(arg || null, draftProject)
          else choosePick({ ...draftPick, model: arg || null })
          enqueueSnackbar(cmd === '/agent' ? t('Trợ lý: {v}', { v: arg || t('mặc định') }) : t('Model: {v}', { v: arg || t('mặc định') }), { variant: 'success' })
          return true
        }
        const sid = sessionId
        try {
          await api.patch(`/chat/sessions/${sid}`, cmd === '/agent' ? { agent: arg || null } : { model: arg || null })
        } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }); return true }
        qc.invalidateQueries({ queryKey: ['session', sid] })
        qc.invalidateQueries({ queryKey: ['sessions'] })
        enqueueSnackbar(cmd === '/agent' ? t('Trợ lý: {v}', { v: arg || t('mặc định') }) : t('Model: {v}', { v: arg || t('mặc định') }), { variant: 'success' })
        return true
      }
      default: return false
    }
  }

  const upload = async (files: FileList | null) => {
    if (!files?.length) return
    const form = new FormData()
    form.append('folder', 'inbox')
    Array.from(files).forEach((f) => form.append('files', f))
    try {
      const res = await http.post<{ path: string }[]>('/files/upload', form)
      setAttachments((a) => [...a, ...res.data.map((r) => r.path)])
    } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) }
  }

  const rename = async (s: ChatSession) => {
    const title = prompt(t('Tên cuộc trò chuyện'), s.title)
    if (title === null) return
    await api.patch(`/chat/sessions/${s.id}`, { title })
    qc.invalidateQueries({ queryKey: ['sessions'] })
  }
  const remove = async (s: ChatSession) => {
    if (!(await confirm(t('Xoá cuộc trò chuyện?'), t('“{title}” sẽ bị xoá vĩnh viễn.', { title: s.title || t('Không tên') })))) return
    await api.del(`/chat/sessions/${s.id}`)
    qc.invalidateQueries({ queryKey: ['sessions'] })
    if (s.id === sessionId) navigate('/chat')
  }
  const togglePin = async (s: ChatSession) => {
    await api.patch(`/chat/sessions/${s.id}`, { pinned: !s.pinned })
    qc.invalidateQueries({ queryKey: ['sessions'] })
  }

  const messages = session.data?.messages ?? []
  const compacted = session.data?.compact_count ?? 0
  const lastAssistant = [...messages].reverse().find((m) => m.role === 'assistant')
  const currentAgent = agents.data?.find((a) => a.slug === (sessionId ? session.data?.agent : draftAgent))
  const members = (sessionId ? session.data?.members ?? [] : draftMembers).map((m) => agentBySlug.get(m) ?? { slug: m, name: m, color: '', avatar: '', role: '' } as Agent)
  const isGroup = members.length >= 2
  const setMembers = async (picked: string[]) => {
    setGrouping(false)
    if (!sessionId) { newChat(null, draftProject, picked); return }
    await api.patch(`/chat/sessions/${sessionId}`, { members: picked, agent: null })
    qc.invalidateQueries({ queryKey: ['session', sessionId] })
    qc.invalidateQueries({ queryKey: ['sessions'] })
  }
  const slashHints = text.startsWith('/') && !text.includes(' ') ? SLASH.filter(([c]) => c.startsWith(text)) : []
  const busy = !!runId || !!pending

  return (
    <Box sx={{ display: 'flex', gap: 2.5, height: 'calc(100vh - 98px)' }}>
      {dialog}
      <Paper sx={{ width: 300, flexShrink: 0, display: { xs: 'none', md: 'flex' }, flexDirection: 'column', border: 1, borderColor: 'divider', borderRadius: 3, overflow: 'hidden' }} elevation={0}>
        <Box sx={{ p: 2 }}>
          <Button fullWidth variant="contained" startIcon={<Add size={18} color="currentColor" />} onClick={() => newChat(filterAgent)}>
            {filterAgent ? t('Cuộc mới với {name}', { name: agentBySlug.get(filterAgent)?.name ?? filterAgent }) : t('Cuộc trò chuyện mới')}
          </Button>
          <TextField size="small" fullWidth placeholder={t('Tìm trong lịch sử…')} value={search} onChange={(e) => setSearch(e.target.value)} sx={{ mt: 1.5 }}
            slotProps={{ input: { startAdornment: <InputAdornment position="start"><SearchNormal1 size={16} color="currentColor" /></InputAdornment> } }} />
          {search.trim().length <= 1 && (
            <>
              <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 2, mb: 0.5, px: 1, fontWeight: 600 }}>{t('Lọc theo trợ lý')}</Typography>
              <Box role="tablist" aria-orientation="vertical" aria-label={t('Lọc theo trợ lý')} sx={{ display: 'flex', flexDirection: 'column', gap: 0.25, maxHeight: 222, overflowY: 'auto', mx: -0.5, px: 0.5 }}>
                {[
                  { key: 'all', label: t('Tất cả'), icon: <Category size={16} color="currentColor" /> as ReactNode, n: sessions.data?.length ?? 0 },
                  { key: DEFAULT_AGENT, label: 'AgentX', icon: <XMark size={18} />, n: counts.get(DEFAULT_AGENT) ?? 0 },
                  ...[...new Set([...(agents.data ?? []).map((a) => a.slug), ...[...counts.keys()].filter((k) => k !== DEFAULT_AGENT)])].map((slug) => {
                    const a = agentBySlug.get(slug)
                    return { key: slug, label: a?.name ?? slug, icon: <AgentAvatar agent={a ?? { name: slug, color: '', avatar: '' }} size={20} />, n: counts.get(slug) ?? 0 }
                  }),
                ].map((f) => {
                  const on = filter === f.key
                  return (
                      <ButtonBase key={f.key} role="tab" aria-selected={on} onClick={() => setAgentFilter(f.key)}
                        sx={(th) => ({
                          display: 'flex', alignItems: 'center', gap: 1, flexShrink: 0, height: 34, px: 1, borderRadius: 2,
                          bgcolor: on ? alpha(th.palette.primary.main, 0.1) : 'transparent',
                          color: on ? 'primary.main' : 'text.primary', transition: 'background-color .15s',
                          '&:hover': { bgcolor: on ? alpha(th.palette.primary.main, 0.14) : 'action.hover' },
                          '&.Mui-focusVisible': { outline: `2px solid ${th.palette.primary.main}`, outlineOffset: 1 },
                        })}>
                        <Box sx={{ display: 'flex', width: 20, justifyContent: 'center', flexShrink: 0, color: 'text.secondary' }}>{f.icon}</Box>
                        <Typography noWrap title={f.label} sx={{ flex: 1, minWidth: 0, textAlign: 'left', fontSize: 13.5, fontWeight: on ? 600 : 500 }}>{f.label}</Typography>
                        {f.n > 0 && (
                          <Box component="span" sx={{ flexShrink: 0, minWidth: 20, px: 0.6, py: 0.1, borderRadius: 5, fontSize: 11, fontWeight: 600, lineHeight: '16px', textAlign: 'center',
                            bgcolor: on ? 'primary.main' : 'action.selected', color: on ? 'primary.contrastText' : 'text.secondary' }}>{f.n}</Box>
                        )}
                      </ButtonBase>
                  )
                })}
              </Box>
            </>
          )}
        </Box>
        <Divider />
        <List sx={{ flex: 1, overflow: 'auto', p: 1 }}>
          {search.trim().length > 1
            ? (searchHits.data ?? []).map((h, i) => (
              <ListItemButton key={i} onClick={() => { navigate(`/chat/${h.session_id}`); setSearch('') }}>
                <ListItemText primary={h.title || t('Không tên')} secondary={<span dangerouslySetInnerHTML={{ __html: h.snippet.replace(/</g, '&lt;').replace(/&lt;(\/?)mark>/g, '<$1mark>') }} />} />
              </ListItemButton>
            ))
            : shownSessions.length === 0 && sessions.data
              ? <Typography variant="body2" color="text.secondary" sx={{ p: 2, textAlign: 'center' }}>{t('Chưa có cuộc trò chuyện nào')}</Typography>
            : shownSessions.map((s) => (
              <ListItemButton key={s.id} selected={s.id === sessionId} onClick={() => navigate(`/chat/${s.id}`)} sx={{ mb: 0.25, gap: 1.25, '&:hover .row-actions': { display: 'flex' }, '&.Mui-selected': { bgcolor: alpha('#4680FF', 0.1) } }}>
                <Tooltip title={s.members?.length ? s.members.map((m) => agentBySlug.get(m)?.name ?? m).join(', ') : s.agent ? agentBySlug.get(s.agent)?.name ?? s.agent : 'AgentX'} placement="left">
                  <Box sx={{ display: 'flex', width: 28, justifyContent: 'center', flexShrink: 0 }}>
                    {s.members?.length
                      ? <Profile2User size={22} color="currentColor" variant="Bulk" />
                      : s.agent
                      ? <AgentAvatar agent={agentBySlug.get(s.agent) ?? { name: s.agent, color: '', avatar: '' }} size={28} />
                      : <XMark size={24} />}
                  </Box>
                </Tooltip>
                <ListItemText sx={{ minWidth: 0 }} primary={<Stack direction="row" spacing={0.75} sx={{ alignItems: 'center' }}>
                  {s.pinned && <Star1 size={13} color="#E58A00" variant="Bold" />}
                  <Typography noWrap sx={{ fontWeight: 500 }}>{s.title || t('Cuộc trò chuyện mới')}</Typography>
                  {s.running && <CircularProgress size={10} />}
                </Stack>} secondary={timeAgo(s.updated_at)} />
                <Stack className="row-actions" direction="row" onClick={(e) => e.stopPropagation()} sx={{ display: 'none' }}>
                  <Tooltip title={s.pinned ? t('Bỏ ghim') : t('Ghim')}><IconButton size="small" aria-label={s.pinned ? t('Bỏ ghim') : t('Ghim')} onClick={() => togglePin(s)}><Star1 size={14} color="currentColor" /></IconButton></Tooltip>
                  <Tooltip title={t('Đổi tên')}><IconButton size="small" aria-label={t('Đổi tên')} onClick={() => rename(s)}><Edit2 size={14} color="currentColor" /></IconButton></Tooltip>
                  <Tooltip title={t('Xoá')}><IconButton size="small" aria-label={t('Xoá')} onClick={() => remove(s)}><Trash size={14} color="currentColor" /></IconButton></Tooltip>
                </Stack>
              </ListItemButton>
            ))}
        </List>
      </Paper>

      <Paper elevation={0} sx={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column', border: 1, borderColor: 'divider', borderRadius: 3, overflow: 'hidden' }}>
        <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center', px: 2.5, py: 1.5, borderBottom: 1, borderColor: 'divider' }}>
          <Typography variant="h5" noWrap sx={{ flex: 1 }}>{session.data?.title || t('Cuộc trò chuyện mới')}</Typography>
          {isGroup
            ? (
              <Button size="small" color="secondary" variant="outlined" onClick={() => setGrouping(true)} sx={{ borderColor: 'divider' }}
                startIcon={<AvatarGroup max={4} sx={{ '& .MuiAvatar-root': { width: 22, height: 22, fontSize: 11, border: 0 } }}>{members.map((a) => <AgentAvatar key={a.slug} agent={a} size={22} />)}</AvatarGroup>}>
                {t('Nhóm {n} trợ lý', { n: members.length })}
              </Button>
            )
            : (
              <Button size="small" color="secondary" variant="outlined" startIcon={currentAgent ? <AgentAvatar agent={currentAgent} size={22} status={currentAgent.status} /> : <Profile2User size={16} color="currentColor" />} onClick={(e) => setAgentMenu(e.currentTarget)} sx={{ borderColor: 'divider' }}>
                {currentAgent?.name ?? 'AgentX'}
              </Button>
            )}
          {grouping && <GroupDialog agents={agents.data ?? []} initial={members.map((a) => a.slug)} onClose={() => setGrouping(false)} onDone={setMembers} />}
          <Menu anchorEl={agentMenu} open={!!agentMenu} onClose={() => setAgentMenu(null)}>
            <MenuItem onClick={async () => { setAgentMenu(null); if (sessionId) { await api.patch(`/chat/sessions/${sessionId}`, { agent: null }); qc.invalidateQueries({ queryKey: ['session', sessionId] }) } else newChat(null, draftProject) }}>{t('AgentX (mặc định)')}</MenuItem>
            <MenuItem onClick={() => { setAgentMenu(null); setGrouping(true) }}>
              <Box sx={{ mr: 1.5, display: 'flex', width: 30, justifyContent: 'center' }}><Profile2User size={20} color="currentColor" /></Box>
              <ListItemText primary={t('Nhóm chat nhiều trợ lý…')} secondary={t('Các trợ lý trả lời lần lượt, gọi nhau bằng @tên')} />
            </MenuItem>
            {(agents.data ?? []).map((a) => (
              <MenuItem key={a.slug} onClick={async () => { setAgentMenu(null); if (sessionId) { await api.patch(`/chat/sessions/${sessionId}`, { agent: a.slug }); qc.invalidateQueries({ queryKey: ['session', sessionId] }) } else newChat(a.slug, draftProject) }}>
                <Box sx={{ mr: 1.5, display: 'flex' }}><AgentAvatar agent={a} size={30} status={a.status} /></Box>
                <ListItemText primary={a.name} secondary={a.status && a.status.state !== 'idle' ? `${a.role} · ${t(STATE[a.status.state].label)}` : a.role} />
              </MenuItem>
            ))}
          </Menu>
          <ProjectPicker sessionId={sessionId} projectId={sessionId ? session.data?.project_id : draftProject} onCreate={(pid) => newChat(draftAgent, pid)} />
          <Tooltip title={t('Gọi thoại: nói chuyện bằng giọng nói')}><span><IconButton onClick={startCall} disabled={call || !voiceOptions.data} color={call ? 'primary' : 'default'} aria-label={t('Gọi thoại')}><Call size={18} color="currentColor" /></IconButton></span></Tooltip>
          {sessionId && <Tooltip title={t('Chia sẻ link chỉ xem')}><IconButton onClick={() => setSharing(true)}><Share size={18} color="currentColor" /></IconButton></Tooltip>}
          {sessionId && <ShareDialog open={sharing} onClose={() => setSharing(false)} kind="chat" id={sessionId} />}
          {sessionId && <Tooltip title={t('Tải xuống (.md)')}><IconButton onClick={() => window.open(`/api/chat/sessions/${sessionId}/export`)}><DocumentDownload size={18} color="currentColor" /></IconButton></Tooltip>}
        </Stack>
        <PinBar messages={messages} />

        <Box sx={{ flex: 1, minHeight: 0, position: 'relative', display: 'flex' }}>
        <Box ref={scroller} sx={{ flex: 1, overflowY: 'auto', px: { xs: 2, md: 4 }, py: 3, bgcolor: 'background.default' }}>
          {!sessionId && !pending && (
            <Stack spacing={2} sx={{ alignItems: 'center', justifyContent: 'center', height: '100%', textAlign: 'center' }}>
              <XMark size={72} />
              <Typography variant="h3">{t('Hôm nay bạn cần gì?')}</Typography>
              <Typography color="text.secondary" sx={{ maxWidth: 520 }}>{t('AgentX đọc bộ não của bạn, gọi công cụ, giao việc chạy nền và tự lên lịch. Gõ {slash} để xem lệnh.').split('{slash}').map((part, i) => <span key={i}>{i > 0 && <b>/</b>}{part}</span>)}</Typography>
              <Stack direction="row" spacing={1} useFlexGap sx={{ flexWrap: 'wrap', justifyContent: 'center' }}>
                {['Tóm tắt những gì bạn biết về tôi', 'Mỗi sáng 8h nhắc tôi xem việc trong ngày', 'Tạo ghi chú wiki về dự án mới', 'Giao việc: nghiên cứu đối thủ và viết báo cáo'].map((v) => t(v)).map((s) => (
                  <Chip key={s} label={s} onClick={() => setText(s)} variant="outlined" sx={{ borderColor: 'divider', bgcolor: 'background.paper' }} />
                ))}
              </Stack>
            </Stack>
          )}
          {messages.map((m, i) => (
            <Box key={m.id}>
              {compacted > 0 && i === Math.min(compacted, messages.length - 1) && (
                <Divider sx={{ mb: 2.5 }}>
                  <Tooltip title={<Box sx={{ whiteSpace: 'pre-wrap', maxHeight: 320, overflow: 'auto' }}>{session.data?.compact_summary || ''}</Box>}>
                    <Chip size="small" variant="outlined" label={t('{n} tin nhắn phía trên đã được tóm tắt · model chỉ đọc bản tóm tắt', { n: compacted })} />
                  </Tooltip>
                </Divider>
              )}
              <Message id={m.id} role={m.role} content={m.content} tools={m.meta.tools} attachments={m.meta.attachments}
                error={m.meta.error} pinned={m.pinned} reaction={m.reaction} busy={busy}
                meta={m.role === 'assistant' ? [m.meta.agent_name, m.meta.model && (m.meta.routed ? t('{model} (tự chọn: {tier})', { model: m.meta.model, tier: t(ROUTED[m.meta.routed] ?? m.meta.routed) }) : m.meta.model), timeAgo(m.created_at)].filter(Boolean).join(' · ') : timeAgo(m.created_at)}
                onQuote={(q) => { setQuote(q); input.current?.focus() }}
                onPin={(v) => pin(m, v)} onReact={(r) => react(m, r)}
                onEdit={m.role === 'user' ? () => editMessage(m) : undefined}
                onRegenerate={m.id === lastAssistant?.id ? regenerate : undefined}
                onReply={m.id === lastAssistant?.id ? (reply) => send(reply) : undefined} spoken={!!m.meta.voice} />
              {m.meta.code && <CodeTurnCard turn={m.meta.code} />}
            </Box>
          ))}
          {pending && <Message role="user" content={pending.text} attachments={pending.attachments} />}
          {(live || pending) && <Message role="assistant" content={live?.text ?? ''} tools={live?.tools} streaming meta={[live?.name, live?.model].filter(Boolean).join(' · ')} />}
          {live?.error && <Alert severity="error" sx={{ mb: 2 }}>{live.error}</Alert>}
        </Box>
        <MarksRail messages={messages} />
        </Box>

        {call && (
          <Box sx={{ p: 2, borderTop: 1, borderColor: 'divider' }}>
            {voiceOptions.data?.settings.call_mode === 'realtime'
              ? <LiveCallPanel ensureSession={async () => sessionId ?? (await createSession()).id} mode={mode} onClose={() => setCall(false)}
                  onChanged={() => { qc.invalidateQueries({ queryKey: ['session'] }); qc.invalidateQueries({ queryKey: ['sessions'] }) }} />
              : <CallPanel onUtterance={sayInCall} liveText={live?.text ?? null} running={!!runId} error={live?.error} onClose={() => setCall(false)} />}
          </Box>
        )}
        <Box sx={{ p: 2, borderTop: 1, borderColor: 'divider', position: 'relative', display: call ? 'none' : undefined }}>
          {slashHints.length > 0 && (
            <Paper sx={{ position: 'absolute', bottom: '100%', left: 16, mb: 1, border: 1, borderColor: 'divider', minWidth: 320, zIndex: 2 }}>
              <MenuList dense>
                {slashHints.map(([c, d]) => (
                  <MenuItem key={c} onClick={() => { setText(c.split(' ')[0] + ' '); input.current?.focus() }}><Typography sx={{ fontFamily: 'monospace', mr: 2 }}>{c}</Typography><Typography variant="caption">{t(d)}</Typography></MenuItem>
                ))}
              </MenuList>
            </Paper>
          )}
          {quote && (
            <Stack direction="row" spacing={1} sx={{ alignItems: 'flex-start', mb: 1, px: 1.25, py: 0.75, borderLeft: 3, borderColor: 'primary.main', bgcolor: 'background.default', borderRadius: 1 }}>
              <Typography variant="caption" sx={{ flex: 1, whiteSpace: 'pre-wrap', maxHeight: 64, overflow: 'hidden' }}>{quote}</Typography>
              <IconButton size="small" aria-label={t('Bỏ trích dẫn')} onClick={() => setQuote('')}><CloseCircle size={14} color="currentColor" /></IconButton>
            </Stack>
          )}
          {attachments.length > 0 && (
            <Stack direction="row" spacing={1} useFlexGap sx={{ flexWrap: 'wrap', mb: 1, alignItems: 'center' }}>
              {attachments.map((a) => IMAGE.test(a)
                ? (
                  <Box key={a} sx={{ position: 'relative' }}>
                    <Box component="img" src={brainUrl(a)} alt={a} sx={{ height: 56, width: 56, objectFit: 'cover', borderRadius: 1.5, border: 1, borderColor: 'divider', display: 'block' }} />
                    <IconButton size="small" onClick={() => setAttachments(attachments.filter((x) => x !== a))} sx={{ position: 'absolute', top: -8, right: -8, bgcolor: 'background.paper', p: 0.25, '&:hover': { bgcolor: 'background.paper' } }}><CloseCircle size={14} color="currentColor" /></IconButton>
                  </Box>
                )
                : <Chip key={a} size="small" label={a.split('/').pop()} onDelete={() => setAttachments(attachments.filter((x) => x !== a))} />)}
            </Stack>
          )}
          <TextField fullWidth multiline maxRows={8} inputRef={input} value={text}
            placeholder={dictating && !text ? dictating : suggestion && !text ? `${suggestion}   ⇥ Tab` : isGroup ? t('Nhắn cho cả nhóm, gõ @tên để gọi riêng một trợ lý…') : t('Nhắn cho {name}…  (Enter gửi · Shift+Enter xuống dòng · Esc dừng)', { name: currentAgent?.name ?? 'AgentX' })}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Tab' && suggestion && !text) { e.preventDefault(); setText(suggestion); setSuggestion('') }
              else if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send() }
            }}
            onPaste={(e) => { if (e.clipboardData.files.length) { e.preventDefault(); upload(e.clipboardData.files) } }}
            onDrop={(e) => { e.preventDefault(); upload(e.dataTransfer.files) }}
            sx={suggestion && !text ? { '& textarea::placeholder': { color: 'primary.main', opacity: 0.75 } } : undefined}
          />
          <Stack direction="row" spacing={1} sx={{ alignItems: 'center', mt: 1.25 }}>
            <input ref={fileInput} type="file" multiple hidden onChange={(e) => { upload(e.target.files); e.target.value = '' }} />
            <Tooltip title={t('Đính kèm file hoặc ảnh (dán ảnh vào ô chat cũng được)')}><IconButton onClick={() => fileInput.current?.click()}><Paperclip2 size={18} color="currentColor" /></IconButton></Tooltip>
            <MicButton disabled={call} onLive={setDictating} onText={(spoken, now) => {
              if (now && !text.trim()) { send(spoken); return }
              setText((cur) => (cur.trim() ? `${cur.trimEnd()} ${spoken}` : spoken))
              input.current?.focus()
            }} />
            <ToggleButtonGroup size="small" exclusive value={mode} sx={{ flexShrink: 0 }} onChange={(_, v) => { if (v) { setMode(v); localStorage.setItem('agentx.mode.run', v) } }}>
              <Tooltip title={t('Chỉ được đọc, không thay đổi gì')}><ToggleButton value="suggest" sx={{ px: { xs: 1, sm: 1.5 }, whiteSpace: 'nowrap', textTransform: 'none' }}>{t('Chỉ đọc')}</ToggleButton></Tooltip>
              <Tooltip title={t('Đọc và ghi trong bộ não, giao việc, lên lịch')}><ToggleButton value="auto" sx={{ px: { xs: 1, sm: 1.5 }, whiteSpace: 'nowrap', textTransform: 'none' }}>{t('Tự động')}</ToggleButton></Tooltip>
              <Tooltip title={t('Thêm cả lệnh shell và tool nguy hiểm')}><ToggleButton value="full" sx={{ px: { xs: 1, sm: 1.5 }, whiteSpace: 'nowrap', textTransform: 'none', '&.Mui-selected': { color: 'error.main' } }}>{t('Toàn quyền')}</ToggleButton></Tooltip>
            </ToggleButtonGroup>
            <ModelEffort value={sessionId ? { model: session.data?.model ?? null, effort: session.data?.effort ?? '' } : draftPick} onChange={choosePick} inherited={currentAgent?.model} />
            <PlanChip />
            <Box sx={{ flex: 1 }} />
            {runId
              ? <Button color="error" variant="contained" startIcon={<Stop size={16} color="currentColor" />} onClick={stop}>{t('Dừng')}</Button>
              : <Button variant="contained" endIcon={<Send2 size={16} color="currentColor" />} onClick={() => send()} disabled={!text.trim() || !!pending}>{t('Gửi')}</Button>}
          </Stack>
        </Box>
      </Paper>
    </Box>
  )
}
