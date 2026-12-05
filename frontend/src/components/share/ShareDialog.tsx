import { Alert, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle, IconButton, InputAdornment, List, ListItem, ListItemText, Stack, TextField, Tooltip, Typography } from '@mui/material'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useSnackbar } from 'notistack'
import { Copy, Trash } from 'iconsax-react'
import { useState } from 'react'
import { api } from '../../api/client'
import type { ShareLink } from '../../api/types'
import { locale, t } from '../../i18n'
import { timeAgo } from '../ui'

export const EXPIRY = [[1, '1 ngày'], [7, '7 ngày'], [30, '30 ngày'], [0, 'Không hết hạn']] as const

export const shareUrl = (token: string) => `${window.location.origin}/s/${token}`

export function expiryText(l: ShareLink): string {
  if (l.expired) return t('Đã hết hạn')
  return l.expires_at ? t('Hết hạn {x}', { x: new Date(l.expires_at * 1000).toLocaleDateString(locale()) }) : t('Không hết hạn')
}

export async function copyText(text: string) {
  try { await navigator.clipboard.writeText(text) } catch { /* the field stays selectable */ }
}

/** Make a read-only link to a chat or a note: a snapshot of it as it is now. */
export function ShareDialog({ open, onClose, kind, id, brain }: { open: boolean; onClose: () => void; kind: 'chat' | 'note'; id: string; brain?: string }) {
  const qc = useQueryClient()
  const { enqueueSnackbar } = useSnackbar()
  const [days, setDays] = useState<number>(7)
  const [made, setMade] = useState<ShareLink | null>(null)
  const links = useQuery({ queryKey: ['shares'], queryFn: () => api.get<ShareLink[]>('/shares'), enabled: open })
  const mine = (links.data ?? []).filter((l) => l.kind === kind && (kind === 'chat' ? l.source_id === id : l.source_id === `${brain}:${id}` || (!brain && l.source_id.endsWith(`:${id}`))))

  const create = async () => {
    try {
      const l = await api.post<ShareLink>('/shares', { kind, id, brain, days })
      setMade(l)
      await copyText(shareUrl(l.token))
      enqueueSnackbar(t('Đã tạo link và chép vào bộ nhớ tạm'), { variant: 'success' })
      qc.invalidateQueries({ queryKey: ['shares'] })
    } catch (e) { enqueueSnackbar((e as Error).message, { variant: 'error' }) }
  }
  const revoke = async (l: ShareLink) => {
    await api.del(`/shares/${l.token}`)
    if (made?.token === l.token) setMade(null)
    qc.invalidateQueries({ queryKey: ['shares'] })
  }
  const close = () => { setMade(null); onClose() }

  return (
    <Dialog open={open} onClose={close} fullWidth maxWidth="sm">
      <DialogTitle>{kind === 'chat' ? t('Chia sẻ cuộc trò chuyện') : t('Chia sẻ ghi chú')}</DialogTitle>
      <DialogContent>
        <Stack spacing={2} sx={{ mt: 0.5 }}>
          <Alert severity="info">{kind === 'chat'
            ? t('Ai có link đều xem được bản chụp cuộc trò chuyện lúc này (chỉ lời hỏi và trả lời, không có file đính kèm hay chi tiết công cụ). Tin nhắn sau này không được thêm vào.')
            : t('Ai có link đều xem được bản chụp ghi chú lúc này. Sửa ghi chú sau đó không làm đổi trang đã chia sẻ.')}</Alert>
          <Stack direction="row" spacing={1} useFlexGap sx={{ flexWrap: 'wrap', alignItems: 'center' }}>
            <Typography variant="body2" sx={{ mr: 1 }}>{t('Thời hạn')}</Typography>
            {EXPIRY.map(([v, l]) => <Chip key={v} label={t(l)} color={days === v ? 'primary' : 'default'} onClick={() => setDays(v)} />)}
          </Stack>
          {made && (
            <TextField value={shareUrl(made.token)} slotProps={{ input: { readOnly: true, endAdornment: <InputAdornment position="end"><Tooltip title={t('Chép')}><IconButton onClick={() => copyText(shareUrl(made.token))}><Copy size={16} color="currentColor" /></IconButton></Tooltip></InputAdornment> } }} onFocus={(e) => e.target.select()} />
          )}
          {mine.length > 0 && (
            <>
              <Typography variant="subtitle2">{t('Link đang có')}</Typography>
              <List dense disablePadding>
                {mine.map((l) => (
                  <ListItem key={l.token} divider secondaryAction={<>
                    <Tooltip title={t('Chép')}><IconButton onClick={() => copyText(shareUrl(l.token))}><Copy size={16} color="currentColor" /></IconButton></Tooltip>
                    <Tooltip title={t('Thu hồi')}><IconButton onClick={() => revoke(l)}><Trash size={16} color="currentColor" /></IconButton></Tooltip>
                  </>}>
                    <ListItemText primary={t('Tạo {x}', { x: timeAgo(l.created_at) })} secondary={`${expiryText(l)} · ${t('{n} lượt xem', { n: l.views })}`} />
                  </ListItem>
                ))}
              </List>
            </>
          )}
        </Stack>
      </DialogContent>
      <DialogActions sx={{ px: 3, pb: 2 }}>
        <Button color="secondary" onClick={close}>{t('Đóng')}</Button>
        <Button variant="contained" onClick={create}>{made ? t('Tạo link khác') : t('Tạo link')}</Button>
      </DialogActions>
    </Dialog>
  )
}
