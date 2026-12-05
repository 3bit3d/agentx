// One chat message: bubble, attachments, steps, interactive blocks, reactions and the hover actions.
import { ReadAloud } from '../voice/ReadAloud'
import { Avatar, Box, Button, Chip, IconButton, Paper, Popover, Stack, TextField, Tooltip, Typography } from '@mui/material'
import { Copy, Edit2, Microphone2, MessageText, Refresh, Paperclip2 } from 'iconsax-react'
import { useState } from 'react'
import { useSnackbar } from 'notistack'
import type { ChatMessage, Reaction, ReactionValue, ToolTrace } from '../../api/types'
import { XMark } from '../Logo'
import { Markdown, brainUrl } from '../ui'
import { Blocks, parseBlocks } from './blocks'
import { Steps } from './Steps'
import { t } from '../../i18n'

export const REACTIONS: [ReactionValue, string, string][] = [
  ['like', '👍', 'Thích'], ['love', '❤️', 'Yêu thích'], ['haha', '😂', 'Haha'], ['wow', '😮', 'Wow'], ['sad', '😢', 'Buồn'], ['angry', '😡', 'Phẫn nộ'],
]
const REASONS: [string, string][] = [
  ['on_point', 'Đúng ý'], ['wrong_facts', 'Sai dữ kiện'], ['missing', 'Thiếu ý'], ['too_long', 'Quá dài'], ['unclear', 'Khó hiểu'], ['off_topic', 'Lạc đề'],
]
const NEGATIVE = new Set<ReactionValue>(['sad', 'angry'])
const IMAGE = /\.(png|jpe?g|webp|gif)$/i

/** Split a user message into its "> quote" head and the rest. */
export function splitQuote(content: string): { quote: string; body: string } {
  const m = /^((?:> ?.*\n?)+)\n([\s\S]*)$/.exec(content)
  if (!m) return { quote: '', body: content }
  return { quote: m[1].split('\n').map((l) => l.replace(/^> ?/, '')).join('\n').trim(), body: m[2] }
}

function ReactionPicker({ reaction, onReact }: { reaction?: Reaction | null; onReact: (r: Reaction | null) => void }) {
  const [anchor, setAnchor] = useState<HTMLElement | null>(null)
  const [draft, setDraft] = useState<Reaction | null>(null)
  const current = REACTIONS.find((r) => r[0] === reaction?.value)
  const pick = (value: ReactionValue) => {
    if (reaction?.value === value) { onReact(null); setAnchor(null); return }
    if (NEGATIVE.has(value)) setDraft({ value, reasons: [], comment: '' })
    else { onReact({ value, reasons: [], comment: '' }); setAnchor(null) }
  }
  return (
    <>
      <Tooltip title={current ? t('{reaction} · bấm để đổi', { reaction: t(current[2]) }) : t('Thả cảm xúc (AgentX học từ đây)')}>
        <IconButton size="small" onClick={(e) => { setDraft(null); setAnchor(e.currentTarget) }} sx={{ fontSize: 14, width: 28, height: 28 }}>
          {current ? current[1] : <span style={{ filter: 'grayscale(1)', opacity: 0.6 }}>🙂</span>}
        </IconButton>
      </Tooltip>
      <Popover open={!!anchor} anchorEl={anchor} onClose={() => setAnchor(null)} anchorOrigin={{ vertical: 'top', horizontal: 'left' }} transformOrigin={{ vertical: 'bottom', horizontal: 'left' }}>
        <Box sx={{ p: 1, maxWidth: 320 }}>
          <Stack direction="row" spacing={0.25}>
            {REACTIONS.map(([v, e, l]) => (
              <Tooltip key={v} title={t(l)}>
                <IconButton onClick={() => pick(v)} sx={{ fontSize: 22, width: 42, height: 42, bgcolor: (draft?.value ?? reaction?.value) === v ? 'action.selected' : undefined, transition: '.12s', '&:hover': { transform: 'scale(1.2)' } }}>{e}</IconButton>
              </Tooltip>
            ))}
          </Stack>
          {draft && (
            <Box sx={{ mt: 1 }}>
              <Typography variant="caption">{t('Chưa ổn ở đâu? AgentX sẽ ghi nhớ để lần sau tốt hơn.')}</Typography>
              <Stack direction="row" spacing={0.5} useFlexGap sx={{ flexWrap: 'wrap', my: 1 }}>
                {REASONS.filter(([k]) => k !== 'on_point').map(([k, l]) => {
                  const on = draft.reasons.includes(k)
                  return <Chip key={k} size="small" label={t(l)} color={on ? 'primary' : 'default'} variant={on ? 'filled' : 'outlined'}
                    onClick={() => setDraft({ ...draft, reasons: on ? draft.reasons.filter((x) => x !== k) : [...draft.reasons, k] })} />
                })}
              </Stack>
              <TextField size="small" fullWidth placeholder={t('Góp ý thêm (không bắt buộc)')} value={draft.comment} onChange={(e) => setDraft({ ...draft, comment: e.target.value })} />
              <Stack direction="row" spacing={1} sx={{ justifyContent: 'flex-end', mt: 1 }}>
                <Button size="small" color="secondary" onClick={() => setDraft(null)}>{t('Huỷ')}</Button>
                <Button size="small" variant="contained" onClick={() => { onReact(draft); setAnchor(null) }}>{t('Gửi')}</Button>
              </Stack>
            </Box>
          )}
        </Box>
      </Popover>
    </>
  )
}

function Attachments({ paths, mine }: { paths: string[]; mine: boolean }) {
  if (!paths.length) return null
  return (
    <Stack direction="row" spacing={1} useFlexGap sx={{ flexWrap: 'wrap', mb: 0.75, justifyContent: mine ? 'flex-end' : 'flex-start' }}>
      {paths.map((p) => IMAGE.test(p)
        ? <a key={p} href={brainUrl(p)} target="_blank" rel="noreferrer"><Box component="img" src={brainUrl(p)} alt={p} sx={{ height: 96, maxWidth: 180, objectFit: 'cover', borderRadius: 2, border: 1, borderColor: 'divider', display: 'block' }} /></a>
        : <Chip key={p} size="small" icon={<Paperclip2 size={13} color="currentColor" />} label={p.split('/').pop()} component="a" href={brainUrl(p)} target="_blank" clickable />)}
    </Stack>
  )
}

export interface MessageProps {
  id?: number
  role: 'user' | 'assistant'
  content: string
  tools?: ToolTrace[]
  attachments?: string[]
  meta?: string
  error?: boolean
  pinned?: boolean
  reaction?: Reaction | null
  streaming?: boolean
  busy?: boolean
  onQuote?: (text: string) => void
  onPin?: (pinned: boolean) => void
  onReact?: (r: Reaction | null) => void
  onEdit?: () => void
  onRegenerate?: () => void
  onReply?: (text: string) => void
  /** Said out loud in a voice call. */
  spoken?: boolean
}

export function Message(p: MessageProps) {
  const { enqueueSnackbar } = useSnackbar()
  const mine = p.role === 'user'
  const { text, blocks } = mine ? { text: p.content, blocks: [] } : parseBlocks(p.content)
  const { quote, body } = mine ? splitQuote(text) : { quote: '', body: text }
  const copy = () => { navigator.clipboard.writeText(text); enqueueSnackbar(t('Đã chép'), { variant: 'success' }) }
  const quoteSel = () => {
    const sel = window.getSelection()?.toString().trim()
    p.onQuote?.((sel || text).slice(0, 600))
  }
  return (
    <Stack id={p.id ? `msg-${p.id}` : undefined} direction="row" spacing={1.5} sx={{ justifyContent: mine ? 'flex-end' : 'flex-start', mb: 2.5, scrollMarginTop: 16, '&:hover .msg-actions': { opacity: 1 } }}>
      {!mine && <Avatar sx={{ width: 34, height: 34, bgcolor: 'background.paper', border: 1, borderColor: 'divider' }}><XMark size={20} /></Avatar>}
      <Box sx={{ maxWidth: mine ? '78%' : 'calc(100% - 50px)', minWidth: 0, flex: mine ? undefined : 1 }}>
        <Attachments paths={p.attachments ?? []} mine={mine} />
        {!mine && <Steps tools={p.tools ?? []} running={p.streaming} />}
        {(body || quote || (p.streaming && !(p.tools ?? []).length)) && (
          <Paper elevation={0} sx={{
            px: 2, py: 1.5, borderRadius: 3, border: mine ? 'none' : 1, borderColor: p.pinned ? 'warning.main' : p.error ? 'error.light' : 'divider',
            bgcolor: mine ? 'primary.main' : 'background.paper', color: mine ? '#fff' : 'text.primary', display: mine ? 'inline-block' : 'block', float: mine ? 'right' : undefined,
            borderTopRightRadius: mine ? 4 : 12, borderTopLeftRadius: mine ? 12 : 4,
          }}>
            {quote && <Box sx={{ borderLeft: 3, borderColor: 'rgba(255,255,255,.6)', pl: 1, mb: 0.75, opacity: 0.85, fontSize: 13, whiteSpace: 'pre-wrap' }}>{quote.length > 240 ? quote.slice(0, 240) + '…' : quote}</Box>}
            {mine ? <Typography sx={{ whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>{body}</Typography> : <Markdown>{body || '…'}</Markdown>}
          </Paper>
        )}
        <Box sx={{ clear: 'both' }} />
        {!mine && !p.streaming && <Blocks blocks={blocks} onReply={(reply) => p.onReply?.(reply)} disabled={p.busy || !p.onReply} />}
        {!p.streaming && p.id && (
          <Stack direction="row" spacing={0.25} sx={{ alignItems: 'center', mt: 0.5, justifyContent: mine ? 'flex-end' : 'flex-start' }}>
            {!mine && p.onReact && <ReactionPicker reaction={p.reaction} onReact={p.onReact} />}
            {!mine && body && <ReadAloud id={`msg-${p.id}`} text={body} />}
            <Stack direction="row" spacing={0.25} className="msg-actions" sx={{ alignItems: 'center', opacity: 0, transition: '.15s' }}>
              {p.meta && <Typography variant="caption" sx={{ mx: 0.5 }}>{p.meta}</Typography>}
              <Tooltip title={t('Chép')}><IconButton size="small" onClick={copy}><Copy size={14} color="currentColor" /></IconButton></Tooltip>
              {p.onQuote && <Tooltip title={t('Trích dẫn (bôi đen để trích một đoạn)')}><IconButton size="small" onMouseDown={(e) => e.preventDefault()} onClick={quoteSel}><MessageText size={14} color="currentColor" /></IconButton></Tooltip>}
              {!mine && p.onPin && <Tooltip title={p.pinned ? t('Bỏ ghim') : t('Ghim câu trả lời')}><IconButton size="small" onClick={() => p.onPin?.(!p.pinned)} sx={{ fontSize: 13, color: p.pinned ? 'warning.main' : undefined }}>📌</IconButton></Tooltip>}
              {mine && p.onEdit && <Tooltip title={t('Sửa và gửi lại')}><span><IconButton size="small" disabled={p.busy} onClick={p.onEdit}><Edit2 size={14} color="currentColor" /></IconButton></span></Tooltip>}
              {!mine && p.onRegenerate && <Tooltip title={t('Trả lời lại')}><span><IconButton size="small" disabled={p.busy} onClick={p.onRegenerate}><Refresh size={14} color="currentColor" /></IconButton></span></Tooltip>}
            </Stack>
            {mine && p.spoken && <Tooltip title={t('Nói trong cuộc gọi')}><Box component="span" sx={{ display: 'flex', color: 'text.secondary', mx: 0.5 }}><Microphone2 size={13} color="currentColor" /></Box></Tooltip>}
          </Stack>
        )}
      </Box>
    </Stack>
  )
}

/** A short single-line preview of a message for rails and pin bars. */
export function preview(m: ChatMessage, max = 80): string {
  const s = splitQuote(parseBlocks(m.content).text).body.replace(/[#*_`>[\]]/g, '').replace(/\s+/g, ' ').trim()
  return s.length > max ? s.slice(0, max - 1) + '…' : s || t('(trống)')
}
