// Pick the agents of a group chat: each answers in turn and they can call each other with @id.
import { Box, Button, Checkbox, Dialog, DialogActions, DialogContent, DialogTitle, List, ListItemButton, ListItemText, Typography } from '@mui/material'
import { useState } from 'react'
import type { Agent } from '../../api/types'
import { t } from '../../i18n'
import { AgentAvatar } from '../agents/AgentAvatar'

export function GroupDialog({ agents, initial, onClose, onDone }: { agents: Agent[]; initial: string[]; onClose: () => void; onDone: (members: string[]) => void }) {
  const [picked, setPicked] = useState<string[]>(initial)
  const toggle = (slug: string) => setPicked((p) => (p.includes(slug) ? p.filter((x) => x !== slug) : p.length >= 8 ? p : [...p, slug]))
  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="xs">
      <DialogTitle>{t('Nhóm chat nhiều trợ lý')}</DialogTitle>
      <DialogContent>
        <Typography color="text.secondary" sx={{ mb: 1.5 }}>
          {t('Chọn từ 2 đến 8 trợ lý. Mỗi tin bạn gửi, các trợ lý trả lời lần lượt và thấy câu trả lời của nhau. Gõ @tên để chỉ gọi một trợ lý.')}
        </Typography>
        {agents.length < 2
          ? <Typography color="error">{t('Cần ít nhất hai trợ lý. Tạo thêm trợ lý ở trang Trợ lý.')}</Typography>
          : (
            <List dense disablePadding>
              {agents.map((a) => (
                <ListItemButton key={a.slug} onClick={() => toggle(a.slug)} sx={{ borderRadius: 2 }}>
                  <Checkbox edge="start" checked={picked.includes(a.slug)} tabIndex={-1} disableRipple />
                  <Box sx={{ mr: 1.5, display: 'flex' }}><AgentAvatar agent={a} size={28} /></Box>
                  <ListItemText primary={a.name} secondary={`@${a.slug}${a.role ? ' · ' + a.role : ''}`} />
                  {picked.includes(a.slug) && <Typography variant="caption" color="text.secondary">{picked.indexOf(a.slug) + 1}</Typography>}
                </ListItemButton>
              ))}
            </List>
          )}
      </DialogContent>
      <DialogActions sx={{ px: 3, pb: 2 }}>
        <Button onClick={onClose}>{t('Huỷ')}</Button>
        <Button variant="contained" disabled={picked.length < 2} onClick={() => onDone(picked)}>{t('Bắt đầu nhóm chat')}</Button>
      </DialogActions>
    </Dialog>
  )
}
