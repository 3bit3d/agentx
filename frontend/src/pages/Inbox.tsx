// Customer inbox: conversations on the left, the thread in the middle, who the customer is on the right.
import {
  Alert, Badge, Box, Button, Card, Chip, CircularProgress, Drawer, IconButton, InputAdornment, ListItemText, Menu, MenuItem, Stack, Tab, Tabs,
  TextField, ToggleButton, ToggleButtonGroup, Tooltip, Typography, useMediaQuery,
} from '@mui/material'
import { alpha, useTheme } from '@mui/material/styles'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useSnackbar } from 'notistack'
import { ArrowLeft, Chart1, Edit2, InfoCircle, MagicStar, More, MessageQuestion, SearchNormal1, Send2, Setting2 } from 'iconsax-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link as RouterLink, useSearchParams } from 'react-router-dom'
import { api } from '../api/client'
import type { ConvMessage, ConvMode, ConvStatus, Conversation, ConversationDetail } from '../api/types'
import { CONV_MODE, CONV_STATUS, ChannelBadge, CustomerAvatar, CustomerPanel, useCatalog, type Catalog } from '../components/inbox/common'
import { InboxStats } from '../components/inbox/InboxStats'
import { EmptyState, PageHeader, SoftChip, timeAgo, useConfirm } from '../components/ui'
import { locale, t } from '../i18n'

type Filter = ConvStatus | 'all'
const FILTERS: [Filter, string][] = [['pending', 'Cần bạn'], ['open', 'Đang mở'], ['resolved', 'Xong'], ['all', 'Tất cả']]
const PANE_H = { xs: 'calc(100vh - 210px)', md: 'calc(100vh - 230px)' }

function Row({ c, catalog, selected, onClick }: { c: Conversation; catalog?: Catalog; selected: boolean; onClick: () => void }) {
  const [mode, color] = CONV_MODE[c.mode]
  return (
    <Box onClick={onClick} sx={{
      px: 2, py: 1.5, cursor: 'pointer', borderBottom: 1, borderColor: 'divider', display: 'flex', gap: 1.5,
      bgcolor: selected ? (th) => alpha(th.palette.primary.main, 0.08) : undefined, '&:hover': { bgcolor: selected ? undefined : 'action.hover' },
    }}>
      <Badge overlap="circular" anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }}
        badgeContent={<ChannelBadge channel={c.channel} catalog={catalog} size={18} />}>
        <CustomerAvatar name={c.customer_name} channel={c.channel} catalog={catalog} />
      </Badge>
      <Box sx={{ flex: 1, minWidth: 0 }}>
        <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
          <Typography variant="subtitle1" noWrap sx={{ flex: 1, fontWeight: c.unread ? 700 : 600 }}>{c.customer_name || t('Khách')}</Typography>
          <Typography variant="caption" sx={{ flexShrink: 0 }}>{timeAgo(c.last_at)}</Typography>
        </Stack>
        <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
          <Typography variant="body2" noWrap sx={{ flex: 1, color: c.unread ? 'text.primary' : 'text.secondary' }}>
            {c.typing ? <i>{t('Bot đang soạn…')}</i> : <>{c.last_sender === 'ai' ? t('Bot: ') : c.last_sender === 'human' ? t('Bạn: ') : ''}{c.last_text}</>}
          </Typography>
          {c.unread > 0 && <Chip size="small" color="primary" label={c.unread} sx={{ height: 18, fontSize: 11, '& .MuiChip-label': { px: 0.75 } }} />}
        </Stack>
        <Stack direction="row" spacing={0.5} sx={{ mt: 0.5 }}>
          <Chip size="small" label={t(mode)} sx={{ height: 18, fontSize: 11, bgcolor: alpha(color, 0.12), color }} />
          {c.draft && <Chip size="small" label={t('Có nháp')} sx={{ height: 18, fontSize: 11, bgcolor: alpha('#3EC9D6', 0.15), color: '#0E7C86' }} />}
          {!c.bot_id && <Chip size="small" variant="outlined" label={t('Chưa gắn bot')} sx={{ height: 18, fontSize: 11 }} />}
        </Stack>
      </Box>
    </Box>
  )
}

function Bubble({ m }: { m: ConvMessage }) {
  const time = new Date(m.created_at * 1000).toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit' })
  if (m.sender === 'system') {
    return <Typography variant="caption" sx={{ alignSelf: 'center', textAlign: 'center', px: 2, py: 0.5, color: m.status === 'failed' ? 'error.main' : 'text.secondary' }}>{m.meta?.t ? t(m.meta.t, m.meta.v) : m.text} · {time}</Typography>
  }
  if (m.sender === 'note') {
    return (
      <Box sx={{ alignSelf: 'stretch', mx: { sm: 6 }, p: 1.25, borderRadius: 2, bgcolor: (th) => alpha('#E58A00', th.palette.mode === 'dark' ? 0.15 : 0.08), border: 1, borderColor: alpha('#E58A00', 0.3) }}>
        <Typography variant="caption" sx={{ color: '#B76E00', fontWeight: 600 }}>{t('Ghi chú nội bộ')} · {time}</Typography>
        <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }}>{m.text}</Typography>
      </Box>
    )
  }
  if (m.sender === 'draft') {
    return (
      <Tooltip title={m.status === 'replaced' ? t('Bản nháp cũ, đã thay bằng bản mới') : t('Bản nháp đã bỏ')}>
        <Typography variant="caption" sx={{ alignSelf: 'flex-end', maxWidth: '70%', textDecoration: 'line-through', opacity: 0.55 }} noWrap>{m.text}</Typography>
      </Tooltip>
    )
  }
  const mine = m.sender !== 'customer'
  const failed = m.status === 'failed'
  return (
    <Box sx={{ alignSelf: mine ? 'flex-end' : 'flex-start', maxWidth: { xs: '88%', md: '72%' } }}>
      <Box sx={{
        px: 1.5, py: 1, borderRadius: 2.5, whiteSpace: 'pre-wrap', wordBreak: 'break-word', fontSize: 14, lineHeight: 1.5,
        ...(mine ? { borderBottomRightRadius: 6 } : { borderBottomLeftRadius: 6 }),
        ...(m.sender === 'customer' && { bgcolor: 'background.paper', border: 1, borderColor: 'divider' }),
        ...(m.sender === 'ai' && { bgcolor: (th) => alpha('#7C3AED', th.palette.mode === 'dark' ? 0.25 : 0.1) }),
        ...(m.sender === 'human' && { bgcolor: 'primary.main', color: 'primary.contrastText' }),
        ...(failed && { outline: 2, outlineColor: 'error.main', opacity: 0.8 }),
      }}>{m.text}</Box>
      <Typography variant="caption" component="div" sx={{ textAlign: mine ? 'right' : 'left', mt: 0.25, px: 0.5 }}>
        {m.sender === 'ai' ? t('Bot') : m.sender === 'human' ? t('Bạn') : ''}{mine ? ' · ' : ''}{time}
        {failed && <Box component="span" sx={{ color: 'error.main' }}> · {t('Chưa gửi được: {err}', { err: m.error })}</Box>}
      </Typography>
    </Box>
  )
}

function DraftBox({ conv, onDone }: { conv: ConversationDetail; onDone: () => void }) {
  const { enqueueSnackbar } = useSnackbar()
  const [text, setText] = useState(conv.draft)
  const [busy, setBusy] = useState(false)
  useEffect(() => setText(conv.draft), [conv.draft])
  const run = async (fn: () => Promise<unknown>) => {
    setBusy(true)
    try { await fn(); onDone() } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) }
    setBusy(false)
  }
  return (
    <Box sx={{ p: 1.5, borderTop: 1, borderColor: 'divider', bgcolor: (th) => alpha('#3EC9D6', th.palette.mode === 'dark' ? 0.1 : 0.06) }}>
      <Typography variant="caption" sx={{ fontWeight: 600, color: '#0E7C86' }}>{t('Bản nháp của bot: sửa nếu cần rồi gửi')}</Typography>
      <TextField fullWidth multiline maxRows={8} size="small" value={text} onChange={(e) => setText(e.target.value)} sx={{ mt: 0.75, bgcolor: 'background.paper' }} />
      <Stack direction="row" spacing={1} sx={{ mt: 1, justifyContent: 'flex-end' }}>
        <Button size="small" color="secondary" disabled={busy} onClick={() => run(() => api.post(`/inbox/conversations/${conv.id}/draft/discard`))}>{t('Bỏ')}</Button>
        <Button size="small" variant="contained" disabled={busy || !text.trim()} startIcon={<Send2 size={16} color="currentColor" />}
          onClick={() => run(() => api.post(`/inbox/conversations/${conv.id}/draft/send`, { text }))}>{t('Gửi')}</Button>
      </Stack>
    </Box>
  )
}

function Composer({ conv, onSent }: { conv: ConversationDetail; onSent: () => void }) {
  const { enqueueSnackbar } = useSnackbar()
  const [tab, setTab] = useState<'reply' | 'note'>('reply')
  const [text, setText] = useState('')
  const [busy, setBusy] = useState<'' | 'send' | 'draft'>('')
  useEffect(() => setText(''), [conv.id])
  const send = async () => {
    if (!text.trim()) return
    setBusy('send')
    try {
      if (tab === 'note') await api.post(`/inbox/conversations/${conv.id}/notes`, { text })
      else {
        const r = await api.post<{ ok: boolean }>(`/inbox/conversations/${conv.id}/reply`, { text })
        if (!r.ok) enqueueSnackbar(t('Tin chưa gửi được, xem lý do dưới tin nhắn'), { variant: 'warning' })
      }
      setText('')
      onSent()
    } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) }
    setBusy('')
  }
  const draft = async () => {
    setBusy('draft')
    try {
      await api.post(`/inbox/conversations/${conv.id}/draft/write`, { instruction: text })
      setText('')
      onSent()
    } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) }
    setBusy('')
  }
  return (
    <Box sx={{ borderTop: 1, borderColor: 'divider', px: 1.5, pb: 1.5 }}>
      <Tabs value={tab} onChange={(_, v) => setTab(v)} sx={{ minHeight: 36, '& .MuiTab-root': { minHeight: 36, py: 0 } }}>
        <Tab value="reply" label={t('Trả lời khách')} />
        <Tab value="note" label={t('Ghi chú nội bộ')} />
      </Tabs>
      <TextField fullWidth multiline maxRows={6} size="small" value={text} onChange={(e) => setText(e.target.value)}
        placeholder={tab === 'note' ? t('Chỉ người trong đội thấy, không gửi cho khách') : t('Nhập câu trả lời… (Ctrl + Enter để gửi)')}
        onKeyDown={(e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); send() } }}
        sx={{ mt: 1, ...(tab === 'note' && { '& .MuiOutlinedInput-root': { bgcolor: alpha('#E58A00', 0.06) } }) }} />
      <Stack direction="row" spacing={1} sx={{ mt: 1, alignItems: 'center' }}>
        {tab === 'reply' && conv.bot_id && (
          <Tooltip title={t('Bot viết một bản nháp; chữ bạn gõ (nếu có) là chỉ dẫn cho bot, ví dụ: xin lỗi và tặng mã giảm 10%')}>
            <span><Button size="small" disabled={!!busy} onClick={draft} startIcon={busy === 'draft' ? <CircularProgress size={14} /> : <MagicStar size={16} color="currentColor" />}>
              {t('Nhờ bot viết nháp')}
            </Button></span>
          </Tooltip>
        )}
        <Box sx={{ flex: 1 }} />
        {tab === 'reply' && conv.mode !== 'human' && <Typography variant="caption" sx={{ display: { xs: 'none', sm: 'block' } }}>{t('Bạn trả lời thì bot tạm nghỉ ở cuộc này')}</Typography>}
        <Button variant="contained" size="small" disabled={!!busy || !text.trim()} onClick={send} endIcon={<Send2 size={16} color="currentColor" />}>
          {tab === 'note' ? t('Lưu ghi chú') : t('Gửi')}
        </Button>
      </Stack>
    </Box>
  )
}

function Thread({ id, catalog, onBack, showInfo, setShowInfo }: {
  id: number; catalog?: Catalog; onBack: () => void; showInfo: boolean; setShowInfo: (v: boolean) => void
}) {
  const qc = useQueryClient()
  const { enqueueSnackbar } = useSnackbar()
  const { confirm, dialog } = useConfirm()
  const [menu, setMenu] = useState<HTMLElement | null>(null)
  const bottom = useRef<HTMLDivElement>(null)
  const q = useQuery({ queryKey: ['conversation', id], queryFn: () => api.get<ConversationDetail>(`/inbox/conversations/${id}`), refetchInterval: 15_000 })
  const conv = q.data
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ['conversation', id] })
    qc.invalidateQueries({ queryKey: ['conversations'] })
  }
  useEffect(() => {
    if (conv?.unread) api.post(`/inbox/conversations/${id}/read`).then(() => qc.invalidateQueries({ queryKey: ['conversations'] }))
  }, [conv?.unread, id, qc])
  useEffect(() => { bottom.current?.scrollIntoView({ block: 'end' }) }, [conv?.messages.length, conv?.typing, id])
  if (!conv) return <Box sx={{ display: 'grid', placeItems: 'center', height: '100%' }}><CircularProgress size={24} /></Box>

  const act = async (fn: () => Promise<unknown>) => {
    try { await fn(); refresh() } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) }
  }
  const paused = conv.mode !== 'human' && conv.human_until > Date.now() / 1000
  const windowClosed = conv.window_closes_at != null && conv.window_closes_at < Date.now() / 1000
  const until = new Date(conv.human_until * 1000).toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit' })

  return (
    <Stack sx={{ height: '100%', minHeight: 0 }}>
      <Stack direction="row" spacing={1.25} sx={{ px: 1.5, py: 1.25, borderBottom: 1, borderColor: 'divider', alignItems: 'center' }}>
        <IconButton size="small" onClick={onBack} sx={{ display: { md: 'none' } }}><ArrowLeft size={18} color="currentColor" /></IconButton>
        <CustomerAvatar name={conv.customer_name} channel={conv.channel} catalog={catalog} size={36} />
        <Box sx={{ flex: 1, minWidth: 0 }}>
          <Typography variant="subtitle1" noWrap>{conv.customer_name || t('Khách')}</Typography>
          <Typography variant="caption" noWrap component="div">{conv.account_name}{conv.title && conv.title !== conv.account_name ? ` · ${conv.title}` : ''}{conv.bot_name ? ` · ${t('bot {name}', { name: conv.bot_name })}` : ''}</Typography>
        </Box>
        <ToggleButtonGroup size="small" exclusive value={conv.mode} sx={{ display: { xs: 'none', sm: 'flex' } }}
          onChange={(_, m: ConvMode | null) => m && act(() => api.post(`/inbox/conversations/${id}/mode`, { mode: m }))}>
          {(Object.keys(CONV_MODE) as ConvMode[]).map((m) => (
            <Tooltip key={m} title={t(CONV_MODE[m][2])}><ToggleButton value={m} sx={{ px: 1.25, py: 0.4, fontSize: 12, whiteSpace: 'nowrap' }}>{t(CONV_MODE[m][0])}</ToggleButton></Tooltip>
          ))}
        </ToggleButtonGroup>
        {conv.status !== 'resolved'
          ? <Button size="small" variant="outlined" color="success" sx={{ whiteSpace: 'nowrap' }} onClick={() => act(() => api.post(`/inbox/conversations/${id}/status`, { status: 'resolved' }))}>{t('Xong')}</Button>
          : <Button size="small" variant="outlined" sx={{ whiteSpace: 'nowrap' }} onClick={() => act(() => api.post(`/inbox/conversations/${id}/status`, { status: 'open' }))}>{t('Mở lại')}</Button>}
        <Tooltip title={t('Thông tin khách')}><IconButton size="small" color={showInfo ? 'primary' : 'default'} onClick={() => setShowInfo(!showInfo)}><InfoCircle size={18} color="currentColor" /></IconButton></Tooltip>
        <IconButton size="small" onClick={(e) => setMenu(e.currentTarget)}><More size={18} color="currentColor" /></IconButton>
        <Menu anchorEl={menu} open={!!menu} onClose={() => setMenu(null)}>
          {(Object.keys(CONV_MODE) as ConvMode[]).map((m) => (
            <MenuItem key={m} selected={conv.mode === m} sx={{ display: { sm: 'none' } }} onClick={() => { setMenu(null); act(() => api.post(`/inbox/conversations/${id}/mode`, { mode: m })) }}>{t(CONV_MODE[m][0])}</MenuItem>
          ))}
          {conv.status !== 'pending' && <MenuItem onClick={() => { setMenu(null); act(() => api.post(`/inbox/conversations/${id}/status`, { status: 'pending' })) }}>{t('Đánh dấu cần bạn')}</MenuItem>}
          {conv.is_owner
            ? <MenuItem onClick={() => { setMenu(null); act(() => api.del(`/owner/contacts/${encodeURIComponent(`${conv.account_id}:${conv.external_chat_id}`)}`)) }}>{t('Bỏ đánh dấu là tôi')}</MenuItem>
            : !conv.external_chat_id.includes(':') && !conv.meta.group && (
              <MenuItem onClick={() => { setMenu(null); act(() => api.post('/owner/contacts', { conversation_id: conv.id })) }}>
                <ListItemText primary={t('Đây là tôi')} secondary={t('Nhắn từ chat này là ra lệnh cho AgentX')} />
              </MenuItem>
            )}
          <MenuItem sx={{ color: 'error.main' }} onClick={async () => {
            setMenu(null)
            if (await confirm(t('Xoá cuộc trò chuyện này?'), t('Tin nhắn chỉ bị xoá trong AgentX, khách vẫn còn bản của họ.'))) {
              await api.del(`/inbox/conversations/${id}`)
              qc.invalidateQueries({ queryKey: ['conversations'] })
              onBack()
            }
          }}>{t('Xoá cuộc trò chuyện')}</MenuItem>
        </Menu>
      </Stack>
      {conv.is_owner && (
        <Alert severity="success" icon={false} sx={{ borderRadius: 0 }}>
          {t('Đây là chat của bạn: tin nhắn ở đây đi thẳng tới AgentX như trợ lý riêng, chatbot không trả lời. Thông báo cũng gửi về đây.')}
        </Alert>
      )}
      {paused && (
        <Alert severity="info" sx={{ borderRadius: 0 }} action={<Button size="small" onClick={() => act(() => api.post(`/inbox/conversations/${id}/mode`, { mode: conv.mode }))}>{t('Cho bot trả lời lại')}</Button>}>
          {t('Bot nghỉ ở cuộc này đến {time} vì bạn vừa trả lời.', { time: until })}
        </Alert>
      )}
      {!conv.bot_id && <Alert severity="warning" sx={{ borderRadius: 0 }}>{t('Kênh {name} chưa gắn chatbot nên không ai tự trả lời.', { name: conv.account_name })} <RouterLink to="/chatbots">{t('Gắn bot')}</RouterLink></Alert>}
      {conv.bot_id && !conv.bot_enabled && <Alert severity="warning" sx={{ borderRadius: 0 }}>{t('Bot {name} đang tắt.', { name: conv.bot_name ?? '' })} <RouterLink to="/chatbots">{t('Bật bot')}</RouterLink></Alert>}
      {windowClosed && <Alert severity="warning" sx={{ borderRadius: 0 }}>{t('Đã quá 24 giờ từ tin cuối của khách: kênh này không cho gửi thêm cho đến khi khách nhắn lại.')}</Alert>}
      <Stack spacing={1} sx={{ flex: 1, minHeight: 0, overflowY: 'auto', p: 2, bgcolor: 'background.default' }}>
        {conv.messages.map((m) => <Bubble key={m.id} m={m} />)}
        {conv.typing && <Typography variant="caption" sx={{ alignSelf: 'flex-end', fontStyle: 'italic' }}>{t('Bot đang soạn…')}</Typography>}
        <div ref={bottom} />
      </Stack>
      {conv.draft && <DraftBox conv={conv} onDone={refresh} />}
      <Composer conv={conv} onSent={refresh} />
      {dialog}
    </Stack>
  )
}

function Info({ id }: { id: number }) {
  const q = useQuery({ queryKey: ['conversation', id], queryFn: () => api.get<ConversationDetail>(`/inbox/conversations/${id}`) })
  const [note, setNote] = useState('')
  useEffect(() => setNote(q.data?.note ?? ''), [q.data?.note, id])
  if (!q.data) return null
  const conv = q.data
  return (
    <Box sx={{ p: 2, overflowY: 'auto', height: '100%' }}>
      <CustomerPanel customer={conv.customer} mergeHint={conv.meta.merge_hint} compact />
      <TextField size="small" multiline minRows={2} fullWidth sx={{ mt: 2 }} label={t('Ghi chú cho cuộc này')} value={note}
        helperText={t('Ví dụ: đơn #123 đã giao, chờ khách xác nhận. Bot đọc được.')}
        onChange={(e) => setNote(e.target.value)} onBlur={() => note !== conv.note && api.put(`/inbox/conversations/${id}/note`, { note })} />
      <Button component={RouterLink} to={`/customers?c=${conv.customer_id}`} size="small" sx={{ mt: 1 }}>{t('Mở hồ sơ khách')}</Button>
    </Box>
  )
}

export default function Inbox() {
  const theme = useTheme()
  const wide = useMediaQuery(theme.breakpoints.up('lg'))
  const [params, setParams] = useSearchParams()
  const selected = Number(params.get('c')) || null
  const [filter, setFilter] = useState<Filter>('all')
  const [q, setQ] = useState('')
  const [showInfo, setShowInfo] = useState(true)
  const [stats, setStats] = useState(false)
  const [infoDrawer, setInfoDrawer] = useState(false)  // below lg the customer panel slides in instead of a third column
  const catalog = useCatalog()
  const list = useQuery({
    queryKey: ['conversations', filter, q],
    queryFn: () => api.get<{ items: Conversation[]; counts: Record<string, number> }>('/inbox/conversations', { status: filter === 'all' ? '' : filter, q }),
    refetchInterval: 20_000,
  })
  const accounts = useQuery({ queryKey: ['channel-accounts'], queryFn: () => api.get<unknown[]>('/inbox/accounts') })
  const counts = list.data?.counts ?? {}
  const items = useMemo(() => list.data?.items ?? [], [list.data])
  const select = (id: number | null) => setParams(id ? { c: String(id) } : {}, { replace: true })

  if (accounts.data && accounts.data.length === 0 && !items.length && !q) {
    return (
      <>
        <PageHeader title={t('Hộp thư khách')} crumbs={[t('Khách hàng')]} />
        <Card><EmptyState icon={<MessageQuestion size={28} color="currentColor" variant="Bulk" />} title={t('Chưa kết nối kênh nào')}
          text={t('Tạo một chatbot rồi nối nó với website, Messenger, Telegram, Discord, Slack, Lark hoặc Threads. Mọi tin khách nhắn sẽ về đây.')}
          action={<Button variant="contained" component={RouterLink} to="/chatbots">{t('Thiết lập chatbot')}</Button>} /></Card>
      </>
    )
  }

  return (
    <>
      <PageHeader title={t('Hộp thư khách')} crumbs={[t('Khách hàng')]}
        subtitle={t('Tin nhắn của khách từ mọi kênh. Bot trả lời trước, việc cần bạn nằm ở mục "Cần bạn".')}
        actions={<Stack direction="row" spacing={1}>
          <Button variant="outlined" color="secondary" onClick={() => setStats(true)} startIcon={<Chart1 size={18} color="currentColor" />}>{t('Thống kê')}</Button>
          <Button variant="outlined" component={RouterLink} to="/chatbots" startIcon={<Setting2 size={18} color="currentColor" />}>{t('Chatbot & Kênh')}</Button>
        </Stack>} />
      <InboxStats open={stats} onClose={() => setStats(false)} />
      <Card sx={{ display: 'flex', height: PANE_H, minHeight: 460, overflow: 'hidden' }}>
        <Stack sx={{ width: { xs: '100%', md: 340 }, flexShrink: 0, borderRight: { md: 1 }, borderColor: 'divider', display: { xs: selected ? 'none' : 'flex', md: 'flex' } }}>
          <Box sx={{ p: 1.5, pb: 0 }}>
            <TextField size="small" fullWidth placeholder={t('Tìm tên, số điện thoại, nội dung…')} value={q} onChange={(e) => setQ(e.target.value)}
              slotProps={{ input: { startAdornment: <InputAdornment position="start"><SearchNormal1 size={16} color="currentColor" /></InputAdornment> } }} />
          </Box>
          <Tabs value={filter} onChange={(_, v) => setFilter(v)} variant="scrollable" sx={{ px: 1, minHeight: 40, '& .MuiTab-root': { minHeight: 40, minWidth: 0, px: 1.25 } }}>
            {FILTERS.map(([k, l]) => (
              <Tab key={k} value={k} label={<Stack direction="row" spacing={0.5} sx={{ alignItems: 'center' }}><span>{t(l)}</span>
                {k !== 'all' && !!counts[k] && <SoftChip label={counts[k]} color={CONV_STATUS[k as ConvStatus][1]} />}</Stack>} />
            ))}
          </Tabs>
          <Box sx={{ flex: 1, overflowY: 'auto', borderTop: 1, borderColor: 'divider' }}>
            {items.map((c) => <Row key={c.id} c={c} catalog={catalog.data} selected={c.id === selected} onClick={() => select(c.id)} />)}
            {!items.length && <Typography variant="body2" color="text.secondary" sx={{ p: 3, textAlign: 'center' }}>
              {q ? t('Không tìm thấy cuộc trò chuyện nào') : filter === 'pending' ? t('Không có việc nào chờ bạn') : t('Chưa có cuộc trò chuyện nào')}
            </Typography>}
          </Box>
        </Stack>
        <Box sx={{ flex: 1, minWidth: 0, display: { xs: selected ? 'block' : 'none', md: 'block' } }}>
          {selected ? <Thread id={selected} catalog={catalog.data} onBack={() => select(null)} showInfo={wide ? showInfo : infoDrawer} setShowInfo={wide ? setShowInfo : setInfoDrawer} />
            : <Box sx={{ display: 'grid', placeItems: 'center', height: '100%' }}><EmptyState icon={<Edit2 size={26} color="currentColor" />} title={t('Chọn một cuộc trò chuyện')} text={t('Tin mới của khách hiện ở cột bên trái.')} /></Box>}
        </Box>
        {selected && showInfo && wide && (
          <Box sx={{ width: 320, flexShrink: 0, borderLeft: 1, borderColor: 'divider' }}><Info id={selected} /></Box>
        )}
        {selected && !wide && (
          <Drawer anchor="right" open={infoDrawer} onClose={() => setInfoDrawer(false)} slotProps={{ paper: { sx: { width: { xs: '100%', sm: 360 } } } }}>
            <Stack direction="row" sx={{ p: 1, justifyContent: 'flex-end' }}><Button size="small" onClick={() => setInfoDrawer(false)}>{t('Đóng')}</Button></Stack>
            <Info id={selected} />
          </Drawer>
        )}
      </Card>
    </>
  )
}
