import { Avatar, Box, CircularProgress, Container, Paper, Stack, Typography } from '@mui/material'
import { useQuery } from '@tanstack/react-query'
import { useParams } from 'react-router-dom'
import { locale, t } from '../i18n'
import { Markdown } from '../components/ui'

interface Shared {
  kind: 'chat' | 'note'; title: string; created_at: number; expires_at: number | null
  messages?: { role: 'user' | 'assistant'; text: string; at: number }[]; assistant?: string; text?: string
}

/** What someone opening a share link sees. Needs no login. */
export default function SharePage() {
  const { token = '' } = useParams()
  const q = useQuery({
    queryKey: ['public-share', token], retry: false,
    queryFn: async () => {
      const r = await fetch(`/api/public/share/${encodeURIComponent(token)}`)
      if (!r.ok) throw new Error(String(r.status))
      return (await r.json()) as Shared
    },
  })
  if (q.isLoading) return <Box sx={{ display: 'grid', placeItems: 'center', height: '60vh' }}><CircularProgress size={28} /></Box>
  if (q.isError || !q.data) {
    return (
      <Container maxWidth="sm" sx={{ py: 10, textAlign: 'center' }}>
        <Typography variant="h3" sx={{ mb: 1 }}>{t('Link không tồn tại hoặc đã hết hạn')}</Typography>
        <Typography color="text.secondary">{t('Người chia sẻ có thể đã thu hồi link này.')}</Typography>
      </Container>
    )
  }
  const d = q.data
  document.title = d.title
  return (
    <Box sx={{ minHeight: '100vh', bgcolor: 'background.default', py: { xs: 3, md: 6 } }}>
      <Container maxWidth="md">
        <Typography variant="h2" sx={{ mb: 0.5 }}>{d.title}</Typography>
        <Typography variant="caption" sx={{ display: 'block', mb: 3 }}>
          {t('Bản chụp lúc {x}', { x: new Date(d.created_at * 1000).toLocaleString(locale()) })}
          {d.expires_at ? ` · ${t('Hết hạn {x}', { x: new Date(d.expires_at * 1000).toLocaleDateString(locale()) })}` : ''}
        </Typography>
        {d.kind === 'note' ? (
          <Paper variant="outlined" sx={{ p: { xs: 2, md: 4 } }}><Markdown>{d.text ?? ''}</Markdown></Paper>
        ) : (
          <Stack spacing={2}>
            {(d.messages ?? []).map((m, i) => (
              <Stack key={i} direction="row" spacing={1.5} sx={{ justifyContent: m.role === 'user' ? 'flex-end' : 'flex-start' }}>
                {m.role === 'assistant' && <Avatar sx={{ width: 32, height: 32, bgcolor: 'primary.main', fontSize: 14 }}>{(d.assistant ?? 'A')[0]}</Avatar>}
                <Paper variant="outlined" sx={{ px: 2, py: 1.5, maxWidth: '85%', minWidth: 0, bgcolor: m.role === 'user' ? 'primary.lighter' : 'background.paper', overflowWrap: 'anywhere' }}>
                  {m.role === 'user' ? <Typography sx={{ whiteSpace: 'pre-wrap' }}>{m.text}</Typography> : <Markdown>{m.text}</Markdown>}
                </Paper>
              </Stack>
            ))}
          </Stack>
        )}
        <Typography variant="caption" sx={{ display: 'block', textAlign: 'center', mt: 4 }}>{t('Chia sẻ từ AgentX · chỉ xem')}</Typography>
      </Container>
    </Box>
  )
}
