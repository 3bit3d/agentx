// Shared pieces of the customer inbox: labels, the channel catalog, the channel badge and the customer panel.
import {
  Alert, Autocomplete, Avatar, Box, Button, Chip, Divider, Stack, TextField, Tooltip, Typography,
} from '@mui/material'
import { alpha } from '@mui/material/styles'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useSnackbar } from 'notistack'
import { Refresh2 } from 'iconsax-react'
import { useEffect, useState } from 'react'
import { api } from '../../api/client'
import type { BotConfig, ChannelDef, ConvMode, ConvStatus, Customer } from '../../api/types'
import { timeAgo } from '../ui'
import { t } from '../../i18n'

export const CONV_STATUS: Record<ConvStatus, [string, string]> = {
  pending: ['Cần bạn', '#E58A00'],
  open: ['Đang mở', '#4680FF'],
  resolved: ['Xong', '#2CA87F'],
}
export const CONV_MODE: Record<ConvMode, [string, string, string]> = {
  ai: ['Bot trả lời', '#7C3AED', 'Bot tự trả lời khách'],
  draft: ['Bot soạn nháp', '#3EC9D6', 'Bot viết sẵn, bạn duyệt rồi mới gửi'],
  human: ['Bạn giữ', '#4680FF', 'Bot đứng ngoài, bạn tự trả lời'],
}
export const STAGES: Record<string, string> = {
  new: 'Mới', interested: 'Quan tâm', ordering: 'Đang đặt hàng', customer: 'Đã mua', support: 'Cần hỗ trợ', lost: 'Không mua',
}

export interface Catalog { channels: ChannelDef[]; public_url: string; default_bot: BotConfig }

export function useCatalog() {
  return useQuery({ queryKey: ['channel-catalog'], queryFn: () => api.get<Catalog>('/inbox/channels'), staleTime: 60_000 })
}

export function channelDef(catalog: Catalog | undefined, id: string): ChannelDef | undefined {
  return catalog?.channels.find((c) => c.id === id)
}

/** A small coloured square with the channel's first letters: no brand logos, just a readable tag. */
export function ChannelBadge({ channel, catalog, size = 22 }: { channel: string; catalog?: Catalog; size?: number }) {
  const def = channelDef(catalog, channel)
  const color = def?.color ?? '#5B6B79'
  const label = ({ web: 'W', zalo_personal: 'Z', zalo_bot: 'ZB', zalo_oa: 'OA', messenger: 'M', instagram: 'IG', whatsapp: 'WA', telegram: 'T', discord: 'D', slack: 'S', lark: 'L', threads: '@', wechat: 'WC', api: '{}' } as Record<string, string>)[channel] ?? '?'
  return (
    <Tooltip title={def ? t(def.name) : channel}>
      <Avatar variant="rounded" sx={{ width: size, height: size, fontSize: size * (label.length > 1 ? 0.36 : 0.5), fontWeight: 700, borderRadius: 1, bgcolor: alpha(color, 0.14), color }}>
        {label}
      </Avatar>
    </Tooltip>
  )
}

export function initials(name: string): string {
  const parts = (name || '?').replace(/^@/, '').trim().split(/\s+/)
  return ((parts[0]?.[0] ?? '?') + (parts.length > 1 ? parts[parts.length - 1][0] : '')).toUpperCase()
}

export function CustomerAvatar({ name, channel, catalog, size = 40 }: { name: string; channel?: string; catalog?: Catalog; size?: number }) {
  const color = channelDef(catalog, channel ?? '')?.color ?? '#4680FF'
  return <Avatar sx={{ width: size, height: size, fontSize: size * 0.38, fontWeight: 600, bgcolor: alpha(color, 0.14), color }}>{initials(name)}</Avatar>
}

/** Who the customer is: contact details, tags, the bot-written profile and your own note (kept apart). */
export function CustomerPanel({ customer, mergeHint, compact = false }: { customer: Customer; mergeHint?: number; compact?: boolean }) {
  const qc = useQueryClient()
  const { enqueueSnackbar } = useSnackbar()
  const [v, setV] = useState(customer)
  const [busy, setBusy] = useState(false)
  useEffect(() => setV(customer), [customer])
  const twin = useQuery({
    queryKey: ['customer', mergeHint], enabled: !!mergeHint,
    queryFn: () => api.get<Customer>(`/inbox/customers/${mergeHint}`),
  })
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ['customer'] })
    qc.invalidateQueries({ queryKey: ['customers'] })
    qc.invalidateQueries({ queryKey: ['conversation'] })
    qc.invalidateQueries({ queryKey: ['conversations'] })
  }
  const save = async (patch: Partial<Customer>) => {
    try {
      await api.patch(`/inbox/customers/${customer.id}`, patch)
      refresh()
    } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) }
  }
  const field = (key: 'name' | 'phone' | 'email', label: string) => (
    <TextField size="small" label={t(label)} value={v[key]} onChange={(e) => setV({ ...v, [key]: e.target.value })}
      onBlur={() => v[key] !== customer[key] && save({ [key]: v[key] })} fullWidth />
  )
  const reprofile = async () => {
    setBusy(true)
    try { await api.post(`/inbox/customers/${customer.id}/profile`); refresh() } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) }
    setBusy(false)
  }
  const merge = async () => {
    await api.post(`/inbox/customers/${customer.id}/merge`, { other: mergeHint })
    enqueueSnackbar(t('Đã gộp hai hồ sơ'), { variant: 'success' })
    refresh()
  }
  const p = customer.profile ?? {}
  return (
    <Stack spacing={2}>
      {mergeHint && twin.data && (
        <Alert severity="info" action={<Button size="small" onClick={merge}>{t('Gộp')}</Button>}>
          {t('Có thể là cùng một người với {name} ({channels}).', { name: twin.data.name || t('khách khác'), channels: (twin.data.identities ?? []).map((i) => i.account_name).join(', ') })}
        </Alert>
      )}
      {field('name', 'Tên')}
      <Stack direction={compact ? 'column' : 'row'} spacing={compact ? 2 : 1.5}>{field('phone', 'Số điện thoại')}{field('email', 'Email')}</Stack>
      <Autocomplete multiple freeSolo size="small" options={[] as string[]} value={v.tags}
        onChange={(_, tags) => { setV({ ...v, tags: tags as string[] }); save({ tags: tags as string[] }) }}
        renderInput={(params) => <TextField {...params} label={t('Nhãn')} placeholder={t('Gõ rồi Enter, ví dụ: vip, sỉ')} />} />
      <Box sx={{ p: 1.5, borderRadius: 2, bgcolor: (th) => alpha(th.palette.primary.main, 0.05), border: 1, borderColor: 'divider' }}>
        <Stack direction="row" sx={{ alignItems: 'center', mb: 1 }}>
          <Typography variant="subtitle2" sx={{ flex: 1 }}>{t('Hồ sơ do bot ghi')}</Typography>
          <Tooltip title={t('Đọc lại các cuộc trò chuyện và cập nhật hồ sơ')}>
            <span><Button size="small" disabled={busy} startIcon={<Refresh2 size={14} color="currentColor" />} onClick={reprofile}>{busy ? t('Đang đọc…') : t('Cập nhật')}</Button></span>
          </Tooltip>
        </Stack>
        {p.summary ? (
          <Stack spacing={1}>
            <Typography variant="body2">{p.summary}</Typography>
            <Stack direction="row" spacing={0.5} useFlexGap sx={{ flexWrap: 'wrap' }}>
              {p.stage && <Chip size="small" color="primary" variant="outlined" label={t(STAGES[p.stage] ?? p.stage)} />}
              {(p.needs ?? []).map((n) => <Chip key={n} size="small" label={n} />)}
            </Stack>
            {p.next_step && <Typography variant="caption"><b>{t('Nên làm tiếp:')}</b> {p.next_step}</Typography>}
            <Typography variant="caption" color="text.secondary">{t('Cập nhật {ago}', { ago: timeAgo(customer.profile_at) })}</Typography>
          </Stack>
        ) : <Typography variant="caption">{t('Bot tự viết hồ sơ khi khách ngừng nhắn khoảng 10 phút.')}</Typography>}
      </Box>
      <TextField size="small" multiline minRows={3} label={t('Ghi chú của bạn')} value={v.note}
        helperText={t('Bot đọc ghi chú này khi trả lời nhưng không bao giờ nhắc lại cho khách')}
        onChange={(e) => setV({ ...v, note: e.target.value })} onBlur={() => v.note !== customer.note && save({ note: v.note })} />
      {!!customer.identities?.length && (
        <>
          <Divider />
          <Box>
            <Typography variant="subtitle2" sx={{ mb: 0.75 }}>{t('Liên hệ qua')}</Typography>
            {customer.identities.map((i) => (
              <Typography key={`${i.account_id}-${i.external_user_id}`} variant="caption" component="div" noWrap>
                {i.account_name} · {i.display_name || i.external_user_id}
              </Typography>
            ))}
          </Box>
        </>
      )}
    </Stack>
  )
}
