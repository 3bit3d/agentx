// An agent's face: emoji, uploaded image or coloured initial, with a dot for its live status.
import { Avatar, Badge, Box, Chip, Tooltip } from '@mui/material'
import { alpha, keyframes } from '@mui/material/styles'
import type { Agent, AgentState, AgentStatus } from '../../api/types'
import { brainUrl } from '../ui'
import { t } from '../../i18n'

export const STATE: Record<AgentState, { label: string; color: string }> = {
  working: { label: 'Đang làm', color: '#4680FF' },
  over_budget: { label: 'Hết ngân sách', color: '#DC2626' },
  needs_you: { label: 'Cần bạn duyệt', color: '#E58A00' },
  waiting: { label: 'Đang chờ', color: '#3EC9D6' },
  error: { label: 'Lỗi', color: '#DC2626' },
  idle: { label: 'Rảnh', color: '#2CA87F' },
}

const pulse = keyframes`
  0% { box-shadow: 0 0 0 0 rgba(70,128,255,.55) }
  70% { box-shadow: 0 0 0 7px rgba(70,128,255,0) }
  100% { box-shadow: 0 0 0 0 rgba(70,128,255,0) }
`

const isImage = (v: string) => /\.(png|jpe?g|webp|gif|svg)$/i.test(v)

export function AgentAvatar({ agent, size = 44, status }: { agent: Pick<Agent, 'name' | 'color' | 'avatar'>; size?: number; status?: AgentStatus }) {
  const v = agent.avatar || ''
  const face = (
    <Avatar
      src={isImage(v) ? brainUrl(v) : undefined}
      sx={{
        width: size, height: size, fontWeight: 600, fontSize: v && !isImage(v) ? size * 0.55 : size * 0.42,
        bgcolor: v && !isImage(v) ? alpha(agent.color || '#4680FF', 0.14) : agent.color || '#4680FF',
      }}
    >
      {v && !isImage(v) ? v : agent.name.slice(0, 1).toUpperCase()}
    </Avatar>
  )
  if (!status) return face
  const s = STATE[status.state]
  return (
    <Tooltip title={`${t(s.label)}${status.detail ? ' · ' + status.detail : ''}`}>
      <Badge overlap="circular" anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }}
        badgeContent={<Box sx={{
          width: Math.max(10, size * 0.26), height: Math.max(10, size * 0.26), borderRadius: '50%', bgcolor: s.color,
          border: 2, borderColor: 'background.paper', animation: status.state === 'working' ? `${pulse} 1.6s infinite` : 'none',
        }} />}>
        {face}
      </Badge>
    </Tooltip>
  )
}

export function StatusChip({ status }: { status?: AgentStatus }) {
  if (!status) return null
  const s = STATE[status.state]
  return <Chip size="small" label={t(s.label)} sx={{ bgcolor: alpha(s.color, 0.12), color: s.color, fontWeight: 600 }} />
}
