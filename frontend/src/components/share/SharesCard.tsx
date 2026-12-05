import { IconButton, List, ListItem, ListItemText, Tooltip, Typography } from '@mui/material'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Copy, Trash } from 'iconsax-react'
import { api } from '../../api/client'
import type { ShareLink } from '../../api/types'
import { t } from '../../i18n'
import { MainCard, SoftChip, timeAgo } from '../ui'
import { copyText, expiryText, shareUrl } from './ShareDialog'

/** Settings card: every share link, to see views and revoke. */
export function SharesCard() {
  const qc = useQueryClient()
  const links = useQuery({ queryKey: ['shares'], queryFn: () => api.get<ShareLink[]>('/shares') })
  const revoke = async (l: ShareLink) => { await api.del(`/shares/${l.token}`); qc.invalidateQueries({ queryKey: ['shares'] }) }
  return (
    <MainCard title={t('Link chia sẻ')}>
      {(links.data ?? []).length === 0 ? <Typography color="text.secondary">{t('Chưa chia sẻ gì. Bấm nút chia sẻ ở một cuộc trò chuyện hoặc một ghi chú để tạo link chỉ xem.')}</Typography> : (
        <List dense disablePadding>
          {(links.data ?? []).map((l) => (
            <ListItem key={l.token} divider secondaryAction={<>
              {!l.expired && <Tooltip title={t('Chép')}><IconButton onClick={() => copyText(shareUrl(l.token))}><Copy size={16} color="currentColor" /></IconButton></Tooltip>}
              <Tooltip title={t('Thu hồi')}><IconButton onClick={() => revoke(l)}><Trash size={16} color="currentColor" /></IconButton></Tooltip>
            </>}>
              <ListItemText primary={<>{l.title} <SoftChip label={l.kind === 'chat' ? t('Trò chuyện') : t('Ghi chú')} color={l.kind === 'chat' ? '#4680FF' : '#2CA87F'} /></>}
                secondary={`${t('Tạo {x}', { x: timeAgo(l.created_at) })} · ${expiryText(l)} · ${t('{n} lượt xem', { n: l.views })}`} />
            </ListItem>
          ))}
        </List>
      )}
    </MainCard>
  )
}
