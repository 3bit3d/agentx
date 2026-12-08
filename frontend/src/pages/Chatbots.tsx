// Chatbots and the channel accounts they answer on.
import {
  Alert, Box, Button, Card, CardContent, Chip, Grid, IconButton, InputAdornment, MenuItem, Stack, Switch, TextField, Tooltip, Typography,
} from '@mui/material'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useSnackbar } from 'notistack'
import { Add, Copy, Edit2, Export, MessageQuestion, Messages2, Refresh2, Trash } from 'iconsax-react'
import { useEffect, useState } from 'react'
import { api } from '../api/client'
import type { Agent, ChannelAccount, Chatbot } from '../api/types'
import { AgentAvatar } from '../components/agents/AgentAvatar'
import { BotEditor } from '../components/inbox/BotEditor'
import { ConnectDialog, TryBot } from '../components/inbox/ChannelDialogs'
import { ChannelBadge, channelDef, useCatalog } from '../components/inbox/common'
import { EmptyState, MainCard, PageHeader, SoftChip, useConfirm } from '../components/ui'
import { t } from '../i18n'

function CopyField({ label, value }: { label: string; value: string }) {
  const { enqueueSnackbar } = useSnackbar()
  return (
    <TextField size="small" fullWidth label={t(label)} value={value} slotProps={{
      input: {
        readOnly: true, sx: { fontFamily: 'ui-monospace, Consolas, monospace', fontSize: 12.5 },
        endAdornment: <InputAdornment position="end"><IconButton size="small" onClick={() => { navigator.clipboard.writeText(value); enqueueSnackbar(t('Đã chép'), { variant: 'success' }) }}><Copy size={16} color="currentColor" /></IconButton></InputAdornment>,
      },
    }} />
  )
}

function statusChip(status: string) {
  if (status === 'connected' || status === 'ready') return <SoftChip label={t('Đang chạy')} color="#2CA87F" />
  if (status === 'connecting') return <SoftChip label={t('Đang kết nối')} color="#4680FF" />
  if (status === 'off') return <SoftChip label={t('Tắt')} color="#5B6B79" />
  if (status === 'unverified') return <SoftChip label={t('Chưa kiểm tra')} color="#E58A00" />
  return <Tooltip title={status.replace(/^error: /, '')}><span><SoftChip label={t('Lỗi')} color="#DC2626" /></span></Tooltip>
}

export default function Chatbots() {
  const qc = useQueryClient()
  const { enqueueSnackbar } = useSnackbar()
  const { confirm, dialog } = useConfirm()
  const catalog = useCatalog()
  const bots = useQuery({ queryKey: ['chatbots'], queryFn: () => api.get<Chatbot[]>('/inbox/bots') })
  const accounts = useQuery({ queryKey: ['channel-accounts'], queryFn: () => api.get<ChannelAccount[]>('/inbox/accounts'), refetchInterval: 10_000 })
  const agents = useQuery({ queryKey: ['agents'], queryFn: () => api.get<Agent[]>('/agents') })
  const [editBot, setEditBot] = useState<Partial<Chatbot> | null>(null)
  const [tryBot, setTryBot] = useState<Chatbot | null>(null)
  const [connect, setConnect] = useState<ChannelAccount | 'new' | null>(null)
  const [publicUrl, setPublicUrl] = useState('')
  useEffect(() => setPublicUrl(catalog.data?.public_url ?? ''), [catalog.data?.public_url])

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ['chatbots'] })
    qc.invalidateQueries({ queryKey: ['channel-accounts'] })
    qc.invalidateQueries({ queryKey: ['channel-catalog'] })
  }
  const act = async (fn: () => Promise<unknown>, ok?: string) => {
    try { await fn(); if (ok) enqueueSnackbar(t(ok), { variant: 'success' }); refresh() } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) }
  }
  const saveBot = async (b: Partial<Chatbot>) => {
    const body = { name: b.name, agent: b.agent ?? '', enabled: !!b.enabled, config: b.config }
    if (b.id) await api.put(`/inbox/bots/${b.id}`, body)
    else await api.post('/inbox/bots', body)
    setEditBot(null)
    refresh()
  }
  const agentMap = new Map((agents.data ?? []).map((a) => [a.slug, a]))
  const botList = bots.data ?? []
  const accList = accounts.data ?? []
  const origin = window.location.origin

  return (
    <>
      <PageHeader title={t('Chatbot & Kênh')} crumbs={[t('Khách hàng')]}
        subtitle={t('Chatbot trả lời khách bằng tài liệu của bạn. Mỗi kênh (website, Messenger, Telegram…) gắn với một chatbot.')}
        actions={<>
          <Button variant="outlined" startIcon={<Add size={18} color="currentColor" />} onClick={() => setConnect('new')} disabled={!catalog.data}>{t('Kết nối kênh')}</Button>
          <Button variant="contained" startIcon={<Add size={18} color="currentColor" />} onClick={() => setEditBot({})} disabled={!catalog.data}>{t('Tạo chatbot')}</Button>
        </>} />

      <Typography variant="h5" sx={{ mb: 1.5 }}>{t('Chatbot')}</Typography>
      {!botList.length ? (
        <Card sx={{ mb: 3 }}><EmptyState icon={<MessageQuestion size={28} color="currentColor" variant="Bulk" />} title={t('Chưa có chatbot nào')}
          text={t('Chatbot lấy giọng văn từ một trợ lý của bạn và chỉ đọc những thư mục tài liệu bạn cho phép, như bảng giá, chính sách đổi trả.')}
          action={<Button variant="contained" onClick={() => setEditBot({})} disabled={!catalog.data}>{t('Tạo chatbot đầu tiên')}</Button>} /></Card>
      ) : (
        <Grid container spacing={2} sx={{ mb: 3 }}>
          {botList.map((b) => {
            const agent = agentMap.get(b.agent)
            const linked = accList.filter((a) => a.bot_id === b.id)
            return (
              <Grid key={b.id} size={{ xs: 12, md: 6, xl: 4 }}>
                <Card sx={{ height: '100%' }}>
                  <CardContent>
                    <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center' }}>
                      {agent ? <AgentAvatar agent={agent} size={40} /> : <Box sx={{ width: 40, height: 40, borderRadius: '50%', bgcolor: 'action.hover', display: 'grid', placeItems: 'center' }}><Messages2 size={20} color="currentColor" /></Box>}
                      <Box sx={{ flex: 1, minWidth: 0 }}>
                        <Typography variant="h5" noWrap>{b.name}</Typography>
                        <Typography variant="caption" noWrap component="div">{agent ? t('Giọng văn của {name}', { name: agent.name }) : t('Không dùng trợ lý')}</Typography>
                      </Box>
                      <Tooltip title={b.enabled ? t('Đang bật: bot trả lời khách') : t('Đang tắt: tin nhắn vẫn được lưu')}>
                        <Switch checked={b.enabled} onChange={(e) => act(() => api.post(`/inbox/bots/${b.id}/enabled`, { enabled: e.target.checked }))} />
                      </Tooltip>
                    </Stack>
                    <Stack direction="row" spacing={0.5} useFlexGap sx={{ flexWrap: 'wrap', mt: 1.5 }}>
                      <Chip size="small" label={b.config.mode === 'draft' ? t('Soạn nháp, bạn duyệt') : t('Tự trả lời')} />
                      {b.config.hours.enabled && <Chip size="small" label={`${b.config.hours.from}–${b.config.hours.to}`} />}
                      <Chip size="small" label={t('Đọc: {list}', { list: b.config.knowledge.join(', ') || t('không') })} />
                      {!!b.config.banned_topics.length && <Chip size="small" label={t('{n} chủ đề cấm', { n: b.config.banned_topics.length })} />}
                    </Stack>
                    <Stack direction="row" spacing={0.75} sx={{ mt: 1.5, alignItems: 'center', minHeight: 24 }}>
                      {linked.length ? linked.map((a) => <ChannelBadge key={a.id} channel={a.channel} catalog={catalog.data} />)
                        : <Typography variant="caption">{t('Chưa gắn kênh nào')}</Typography>}
                      <Box sx={{ flex: 1 }} />
                      <Button size="small" variant="outlined" onClick={() => setTryBot(b)}>{t('Thử')}</Button>
                      <Tooltip title={t('Sửa')}><IconButton size="small" onClick={() => setEditBot(b)}><Edit2 size={16} color="currentColor" /></IconButton></Tooltip>
                      <Tooltip title={t('Xoá')}><IconButton size="small" onClick={async () => {
                        if (await confirm(t('Xoá chatbot {name}?', { name: b.name }), t('Các kênh đang gắn vẫn giữ nguyên và tiếp tục lưu tin nhắn, chỉ không còn bot trả lời.'))) act(() => api.del(`/inbox/bots/${b.id}`))
                      }}><Trash size={16} color="currentColor" /></IconButton></Tooltip>
                    </Stack>
                  </CardContent>
                </Card>
              </Grid>
            )
          })}
        </Grid>
      )}

      <Typography variant="h5" sx={{ mb: 1.5 }}>{t('Kênh')}</Typography>
      <Stack spacing={2}>
        {accList.map((a) => {
          const def = channelDef(catalog.data, a.channel)
          const embed = `<script src="${origin}/api/public/widget.js" data-key="${a.chat_url?.split('/').pop()}" data-color="${a.config.color || '#4680FF'}" async></script>`
          return (
            <Card key={a.id}>
              <CardContent>
                <Stack direction={{ xs: 'column', md: 'row' }} spacing={2} sx={{ alignItems: { md: 'center' } }}>
                  <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center', flex: 1, minWidth: 0 }}>
                    <ChannelBadge channel={a.channel} catalog={catalog.data} size={40} />
                    <Box sx={{ minWidth: 0 }}>
                      <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
                        <Typography variant="h5" noWrap>{a.name}</Typography>
                        {statusChip(a.status)}
                      </Stack>
                      <Typography variant="caption" noWrap component="div">{def ? t(def.name) : a.channel}{a.config.display && a.config.display !== a.name ? ` · ${a.config.display}` : ''}</Typography>
                    </Box>
                  </Stack>
                  <TextField select size="small" label={t('Chatbot')} value={a.bot_id ?? ''} sx={{ minWidth: 200 }}
                    onChange={(e) => act(() => api.put(`/inbox/accounts/${a.id}`, { name: a.name, bot_id: e.target.value === '' ? null : Number(e.target.value), enabled: a.enabled }))}>
                    <MenuItem value="">{t('Không gắn bot')}</MenuItem>
                    {botList.map((b) => <MenuItem key={b.id} value={b.id}>{b.name}</MenuItem>)}
                  </TextField>
                  <Stack direction="row" spacing={0.5} sx={{ alignItems: 'center' }}>
                    <Tooltip title={a.enabled ? t('Tắt kênh') : t('Bật kênh')}>
                      <Switch checked={a.enabled} onChange={(e) => act(() => api.put(`/inbox/accounts/${a.id}`, { name: a.name, bot_id: a.bot_id, enabled: e.target.checked }))} />
                    </Tooltip>
                    {def?.kind !== 'web' && <Tooltip title={t('Kiểm tra lại kết nối')}><IconButton size="small" onClick={async () => {
                      const r = await api.post<{ ok: boolean; error?: string }>(`/inbox/accounts/${a.id}/verify`)
                      enqueueSnackbar(r.ok ? t('Kết nối ổn') : r.error, { variant: r.ok ? 'success' : 'error' })
                      refresh()
                    }}><Refresh2 size={16} color="currentColor" /></IconButton></Tooltip>}
                    <Button size="small" variant="outlined" startIcon={<Edit2 size={14} color="currentColor" />} onClick={() => setConnect(a)} sx={{ whiteSpace: 'nowrap' }}>{t('Cài đặt kết nối')}</Button>
                    <Tooltip title={t('Xoá')}><IconButton size="small" onClick={async () => {
                      if (await confirm(t('Xoá kênh {name}?', { name: a.name }), t('Các cuộc trò chuyện của kênh này cũng bị xoá khỏi hộp thư.'))) act(() => api.del(`/inbox/accounts/${a.id}`))
                    }}><Trash size={16} color="currentColor" /></IconButton></Tooltip>
                  </Stack>
                </Stack>
                {def?.kind === 'webhook' && (
                  <Grid container spacing={1.5} sx={{ mt: 1 }}>
                    {a.webhook_url ? <Grid size={{ xs: 12, md: 8 }}><CopyField label="Callback URL" value={a.webhook_url} /></Grid>
                      : <Grid size={{ xs: 12, md: 8 }}><Alert severity="warning">{t('Điền địa chỉ công khai ở cuối trang để có Callback URL.')}</Alert></Grid>}
                    {typeof a.config.verify_token === 'string' && <Grid size={{ xs: 12, md: 4 }}><CopyField label="Verify token" value={a.config.verify_token} /></Grid>}
                  </Grid>
                )}
                {def?.kind === 'web' && a.chat_url && (
                  <Grid container spacing={1.5} sx={{ mt: 1, alignItems: 'center' }}>
                    <Grid size={{ xs: 12, md: 9 }}><CopyField label="Mã nhúng vào website" value={embed} /></Grid>
                    <Grid size={{ xs: 12, md: 3 }}>
                      <Button fullWidth variant="outlined" href={a.chat_url} target="_blank" rel="noreferrer" endIcon={<Export size={16} color="currentColor" />}>{t('Mở trang chat')}</Button>
                    </Grid>
                  </Grid>
                )}
                {a.status.startsWith('error') && <Alert severity="error" sx={{ mt: 1.5 }}>{a.status.replace(/^error: /, '')}</Alert>}
              </CardContent>
            </Card>
          )
        })}
        {!accList.length && (
          <Card><EmptyState title={t('Chưa kết nối kênh nào')} text={t('Bắt đầu với khung chat website: không cần tài khoản nền tảng nào, thử được ngay.')}
            action={<Button variant="contained" onClick={() => setConnect('new')} disabled={!catalog.data}>{t('Kết nối kênh')}</Button>} /></Card>
        )}
      </Stack>

      <MainCard title={t('Địa chỉ công khai')} sx={{ mt: 3 }}>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
          {t('Messenger, Instagram, Threads, Lark và khung chat website cần gọi được vào AgentX từ Internet. Khi chạy ở nhà, mở một đường hầm (ví dụ: cloudflared tunnel --url http://localhost:8787) rồi dán địa chỉ HTTPS nó cấp vào đây. Telegram, Discord và Slack không cần.')}
        </Typography>
        <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1.5}>
          <TextField size="small" fullWidth placeholder="https://ten-cua-ban.trycloudflare.com" value={publicUrl} onChange={(e) => setPublicUrl(e.target.value)} />
          <Button variant="contained" onClick={() => act(() => api.put('/inbox/settings', { public_url: publicUrl }), 'Đã lưu')}>{t('Lưu')}</Button>
        </Stack>
      </MainCard>

      {editBot && catalog.data && <BotEditor bot={editBot} agents={agents.data ?? []} defaults={catalog.data.default_bot} onClose={() => setEditBot(null)} onSave={saveBot} />}
      {tryBot && <TryBot bot={tryBot} onClose={() => setTryBot(null)} />}
      {connect && catalog.data && <ConnectDialog catalog={catalog.data} bots={botList} account={connect === 'new' ? undefined : connect}
        onClose={() => setConnect(null)} onSaved={() => { setConnect(null); refresh(); enqueueSnackbar(t('Đã kết nối'), { variant: 'success' }) }} />}
      {dialog}
    </>
  )
}
