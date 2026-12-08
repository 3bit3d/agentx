import { Alert, Box, Chip, Stack, Switch, Table, TableBody, TableCell, TableHead, TableRow, Tab, Tabs, Typography } from '@mui/material'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '../api/client'
import type { Tool } from '../api/types'
import { PluginsCard } from '../components/PluginsCard'
import { LevelChip, MainCard, PageHeader, SoftChip, timeAgo } from '../components/ui'
import { lang, t } from '../i18n'

interface AuditRow { id: number; actor: string; tool: string; args: string; ok: number; created_at: number }


const GROUP_VI: Record<string, string> = {
  core: 'Cơ bản', brain: 'Bộ não', memory: 'Trí nhớ', work: 'Công việc', web: 'Web', media: 'Hình ảnh', system: 'Hệ thống', connections: 'Kết nối',
}
export default function Tools() {
  const qc = useQueryClient()
  const [tab, setTab] = useState(0)
  const tools = useQuery({ queryKey: ['tools'], queryFn: () => api.get<Tool[]>('/tools') })
  const audit = useQuery({ queryKey: ['audit'], queryFn: () => api.get<AuditRow[]>('/audit'), enabled: tab === 1 })
  const toggle = async (tool: Tool, enabled: boolean) => {
    await api.put(`/tools/${encodeURIComponent(tool.name)}/enabled`, { enabled })
    qc.invalidateQueries({ queryKey: ['tools'] })
  }
  const approvals = useQuery({ queryKey: ['approvals'], queryFn: () => api.get<{ always: string[]; auto: boolean }>('/chat/approvals') })
  const always = approvals.data?.always ?? []
  const auto = !!approvals.data?.auto
  const setAuto = async (enabled: boolean) => {
    await api.put('/chat/approvals/auto', { enabled })
    qc.invalidateQueries({ queryKey: ['approvals'] })
  }
  const forget = async (key: string) => {
    await api.del(`/chat/approvals/always/${encodeURIComponent(key)}`)
    qc.invalidateQueries({ queryKey: ['approvals'] })
  }
  const groups = [...new Set((tools.data ?? []).map((tool) => tool.group))]
  const en = lang() === 'en'

  return (
    <>
      <PageHeader title={t('Công cụ')} crumbs={[t('Năng lực')]} subtitle={t('Mọi model dùng chung bộ công cụ này. Quyền được kiểm trong code, prompt không mở rộng được.')} />
      <Alert severity="info" sx={{ mb: 3 }}>
        <b>{t('Chỉ đọc')}</b> {t('chỉ dùng tool Đọc')} · <b>{t('Tự động')}</b> {t('thêm công cụ Ghi (trong bộ não, giao việc, lên lịch)')} · <b>{t('Toàn quyền')}</b> {t('thêm tool Nguy hiểm (shell). Chọn chế độ ngay dưới ô chat.')}
      </Alert>
      <Tabs value={tab} onChange={(_, v) => setTab(v)} sx={{ mb: 2, borderBottom: 1, borderColor: 'divider' }}>
        <Tab label={t('Công cụ ({n})', { n: tools.data?.length ?? 0 })} />
        <Tab label={t('Nhật ký gọi tool')} />
      </Tabs>
      {tab === 0 ? (
        <Stack spacing={3}>
          <MainCard title={t('Việc đã cho phép luôn')}>
            <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center', mb: 1.5 }}>
              <Switch checked={auto} onChange={(e) => setAuto(e.target.checked)} />
              <Box>
                <Typography sx={{ fontWeight: 600 }}>{t('Tự duyệt mọi yêu cầu')}</Typography>
                <Typography variant="body2" color="text.secondary">{t('Bật thì ở chế độ Tự động, trợ lý chạy lệnh và mở web luôn, không hỏi. Hợp cho lịch chạy lúc bạn vắng mặt. Chế độ Chỉ đọc vẫn bị chặn.')}</Typography>
              </Box>
            </Stack>
            {auto && <Alert severity="warning" sx={{ mb: 1.5 }}>{t('Trợ lý có thể chạy bất kỳ lệnh nào trên máy này mà không hỏi, kể cả xoá tệp. Chỉ bật khi bạn tin các agent và lịch đang chạy.')}</Alert>}
            <Typography variant="body2" color="text.secondary" sx={{ mb: always.length ? 1.5 : 0 }}>
              {t('Ở chế độ Tự động, trợ lý Claude Code hỏi bạn trước khi chạy lệnh hay mở web. Những việc bạn chọn “Luôn cho phép” nằm ở đây; bấm x để hỏi lại lần sau.')}
            </Typography>
            <Stack direction="row" useFlexGap sx={{ flexWrap: 'wrap', gap: 1 }}>
              {always.map((k) => (
                <Chip key={k} label={k.includes(':') ? t('Lệnh {what}', { what: k.split(':')[1] }) : k} onDelete={() => forget(k)} sx={{ fontFamily: 'monospace' }} />
              ))}
            </Stack>
          </MainCard>
          <PluginsCard />
          {groups.map((g) => (
            <MainCard key={g} title={g.startsWith('mcp:') ? t('Kết nối: {name}', { name: g.slice(4) }) : g.startsWith('plugin:') ? t('Plugin: {name}', { name: g.slice(7) }) : GROUP_VI[g] ? t(GROUP_VI[g]) : g} content={false}>
              <Table>
                <TableBody>
                  {(tools.data ?? []).filter((tool) => tool.group === g).map((tool) => (
                    <TableRow key={tool.name} hover>
                      <TableCell sx={{ width: 260 }}><Typography sx={{ fontFamily: 'monospace', fontWeight: 600, fontSize: 13 }}>{tool.name}</Typography></TableCell>
                      <TableCell><Typography color="text.secondary">{en ? tool.description : tool.summary || tool.description}</Typography></TableCell>
                      <TableCell sx={{ width: 110 }}><LevelChip level={tool.level} /></TableCell>
                      <TableCell sx={{ width: 80 }} align="right"><Switch checked={tool.enabled} onChange={(e) => toggle(tool, e.target.checked)} /></TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </MainCard>
          ))}
        </Stack>
      ) : (
        <MainCard content={false}>
          <Box sx={{ overflow: 'auto' }}>
            <Table size="small">
              <TableHead><TableRow><TableCell>{t('Lúc')}</TableCell><TableCell>{t('Ai gọi')}</TableCell><TableCell>{t('Tool')}</TableCell><TableCell>{t('Tham số')}</TableCell><TableCell>{t('Kết quả')}</TableCell></TableRow></TableHead>
              <TableBody>
                {(audit.data ?? []).map((r) => (
                  <TableRow key={r.id} hover>
                    <TableCell sx={{ whiteSpace: 'nowrap' }}>{timeAgo(r.created_at)}</TableCell>
                    <TableCell>{r.actor}</TableCell>
                    <TableCell sx={{ fontFamily: 'monospace' }}>{r.tool}</TableCell>
                    <TableCell sx={{ maxWidth: 420, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', fontFamily: 'monospace', fontSize: 12 }}>{r.args}</TableCell>
                    <TableCell><SoftChip label={r.ok ? 'OK' : t('Lỗi')} color={r.ok ? '#2CA87F' : '#DC2626'} /></TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </Box>
        </MainCard>
      )}
    </>
  )
}
