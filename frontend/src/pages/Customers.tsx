// Everyone who has written to the business, across channels, with the profile the bot keeps on them.
import {
  Autocomplete, Box, Button, Card, Chip, Drawer, IconButton, InputAdornment, Stack, Table, TableBody, TableCell, TableHead,
  TableRow, TextField, Typography,
} from '@mui/material'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useSnackbar } from 'notistack'
import { CloseCircle, People, SearchNormal1 } from 'iconsax-react'
import { useState } from 'react'
import { Link as RouterLink, useSearchParams } from 'react-router-dom'
import { api } from '../api/client'
import type { Conversation, Customer } from '../api/types'
import { CONV_STATUS, ChannelBadge, CustomerAvatar, CustomerPanel, STAGES, useCatalog } from '../components/inbox/common'
import { EmptyState, PageHeader, SoftChip, timeAgo, useConfirm } from '../components/ui'
import { t } from '../i18n'

function Detail({ id, onClose }: { id: number; onClose: () => void }) {
  const qc = useQueryClient()
  const { enqueueSnackbar } = useSnackbar()
  const { confirm, dialog } = useConfirm()
  const catalog = useCatalog()
  const q = useQuery({ queryKey: ['customer', id], queryFn: () => api.get<Customer & { conversations: Conversation[] }>(`/inbox/customers/${id}`) })
  const others = useQuery({ queryKey: ['customers', ''], queryFn: () => api.get<Customer[]>('/inbox/customers') })
  const [mergeWith, setMergeWith] = useState<Customer | null>(null)
  const c = q.data
  const merge = async () => {
    if (!mergeWith || !c) return
    if (!(await confirm(t('Gộp {other} vào {name}?', { other: mergeWith.name || t('khách'), name: c.name || t('khách') }),
      t('Các cuộc trò chuyện và kênh liên hệ chuyển sang hồ sơ này; ô nào đang trống thì lấy từ hồ sơ kia.')))) return
    await api.post(`/inbox/customers/${c.id}/merge`, { other: mergeWith.id })
    setMergeWith(null)
    enqueueSnackbar(t('Đã gộp hai hồ sơ'), { variant: 'success' })
    qc.invalidateQueries({ queryKey: ['customers'] })
    qc.invalidateQueries({ queryKey: ['customer'] })
  }
  return (
    <Drawer anchor="right" open onClose={onClose} slotProps={{ paper: { sx: { width: { xs: '100%', sm: 480 } } } }}>
      <Stack direction="row" spacing={1.5} sx={{ p: 2, alignItems: 'center', borderBottom: 1, borderColor: 'divider' }}>
        {c && <CustomerAvatar name={c.name} channel={c.identities?.[0]?.channel} catalog={catalog.data} />}
        <Box sx={{ flex: 1, minWidth: 0 }}>
          <Typography variant="h5" noWrap>{c?.name || t('Khách')}</Typography>
          {c && <Typography variant="caption">{t('Lần đầu nhắn {ago}', { ago: timeAgo(c.created_at) })}</Typography>}
        </Box>
        <IconButton onClick={onClose}><CloseCircle size={20} color="currentColor" /></IconButton>
      </Stack>
      {c && (
        <Box sx={{ p: 2, overflowY: 'auto' }}>
          <CustomerPanel customer={c} />
          <Typography variant="subtitle2" sx={{ mt: 3, mb: 1 }}>{t('Cuộc trò chuyện')}</Typography>
          <Stack spacing={1}>
            {c.conversations.map((v) => (
              <Card key={v.id} variant="outlined" component={RouterLink} to={`/inbox?c=${v.id}`} sx={{ p: 1.5, textDecoration: 'none', color: 'inherit', '&:hover': { borderColor: 'primary.main' } }}>
                <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
                  <ChannelBadge channel={v.channel} catalog={catalog.data} />
                  <Typography variant="subtitle2" noWrap sx={{ flex: 1 }}>{v.account_name}</Typography>
                  <SoftChip label={t(CONV_STATUS[v.status][0])} color={CONV_STATUS[v.status][1]} />
                </Stack>
                <Typography variant="caption" noWrap component="div" sx={{ mt: 0.5 }}>{timeAgo(v.last_at)} · {v.last_text}</Typography>
              </Card>
            ))}
          </Stack>
          <Typography variant="subtitle2" sx={{ mt: 3, mb: 1 }}>{t('Gộp với khách khác')}</Typography>
          <Stack direction="row" spacing={1}>
            <Autocomplete size="small" sx={{ flex: 1 }} value={mergeWith} onChange={(_, val) => setMergeWith(val)}
              options={(others.data ?? []).filter((o) => o.id !== c.id)} getOptionLabel={(o) => `${o.name || t('Khách')}${o.phone ? ' · ' + o.phone : ''}`}
              renderInput={(p) => <TextField {...p} placeholder={t('Cùng một người nhắn ở kênh khác')} />} />
            <Button variant="outlined" disabled={!mergeWith} onClick={merge}>{t('Gộp')}</Button>
          </Stack>
          <Button color="error" sx={{ mt: 3 }} onClick={async () => {
            if (await confirm(t('Xoá khách này và mọi tin nhắn?'), t('Dùng khi khách yêu cầu xoá dữ liệu. Không khôi phục được.'))) {
              await api.del(`/inbox/customers/${c.id}`)
              qc.invalidateQueries({ queryKey: ['customers'] })
              qc.invalidateQueries({ queryKey: ['conversations'] })
              onClose()
            }
          }}>{t('Xoá khách và dữ liệu')}</Button>
        </Box>
      )}
      {dialog}
    </Drawer>
  )
}

export default function Customers() {
  const [params, setParams] = useSearchParams()
  const open = Number(params.get('c')) || null
  const [q, setQ] = useState('')
  const catalog = useCatalog()
  const list = useQuery({ queryKey: ['customers', q], queryFn: () => api.get<Customer[]>('/inbox/customers', { q }) })
  const rows = list.data ?? []
  return (
    <>
      <PageHeader title={t('Khách hàng')} crumbs={[t('Khách hàng')]}
        subtitle={t('Mọi người đã nhắn cho bạn. Cùng một người ở nhiều kênh có thể gộp thành một hồ sơ.')} />
      <Card>
        <Box sx={{ p: 2 }}>
          <TextField size="small" placeholder={t('Tìm tên, số điện thoại, email, ghi chú…')} value={q} onChange={(e) => setQ(e.target.value)} sx={{ width: { xs: '100%', sm: 360 } }}
            slotProps={{ input: { startAdornment: <InputAdornment position="start"><SearchNormal1 size={16} color="currentColor" /></InputAdornment> } }} />
        </Box>
        {!rows.length ? <EmptyState icon={<People size={28} color="currentColor" variant="Bulk" />} title={q ? t('Không tìm thấy khách nào') : t('Chưa có khách nào')}
          text={q ? undefined : t('Khách xuất hiện ở đây sau khi nhắn qua một kênh đã kết nối.')} /> : (
          <Box sx={{ overflowX: 'auto' }}>
            <Table size="small">
              <TableHead><TableRow>
                <TableCell>{t('Khách')}</TableCell><TableCell>{t('Kênh')}</TableCell><TableCell>{t('Liên hệ')}</TableCell>
                <TableCell>{t('Giai đoạn')}</TableCell><TableCell>{t('Nhãn')}</TableCell><TableCell align="right">{t('Lần cuối')}</TableCell>
              </TableRow></TableHead>
              <TableBody>
                {rows.map((c) => (
                  <TableRow key={c.id} hover sx={{ cursor: 'pointer' }} onClick={() => setParams({ c: String(c.id) })}>
                    <TableCell>
                      <Stack direction="row" spacing={1.25} sx={{ alignItems: 'center' }}>
                        <CustomerAvatar name={c.name} channel={c.channels?.[0]} catalog={catalog.data} size={32} />
                        <Box sx={{ minWidth: 0 }}>
                          <Typography variant="subtitle2" noWrap>{c.name || t('Khách')}</Typography>
                          <Typography variant="caption" noWrap component="div" sx={{ maxWidth: 280 }}>{c.profile.summary || t('{n} cuộc trò chuyện', { n: c.conversations ?? 0 })}</Typography>
                        </Box>
                      </Stack>
                    </TableCell>
                    <TableCell><Stack direction="row" spacing={0.5}>{(c.channels ?? []).map((ch) => <ChannelBadge key={ch} channel={ch} catalog={catalog.data} />)}</Stack></TableCell>
                    <TableCell><Typography variant="body2" noWrap>{c.phone || '—'}</Typography><Typography variant="caption" noWrap>{c.email}</Typography></TableCell>
                    <TableCell>{c.profile.stage ? <Chip size="small" variant="outlined" label={t(STAGES[c.profile.stage] ?? c.profile.stage)} /> : '—'}</TableCell>
                    <TableCell><Stack direction="row" spacing={0.5}>{c.tags.slice(0, 3).map((tag) => <Chip key={tag} size="small" label={tag} />)}</Stack></TableCell>
                    <TableCell align="right"><Typography variant="caption" noWrap>{timeAgo(c.last_seen_at)}</Typography></TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </Box>
        )}
      </Card>
      {open && <Detail id={open} onClose={() => setParams({})} />}
    </>
  )
}
