// One SSE connection for the whole app: server events refresh the right queries and
// background results pop up as a toast with a link.
import { useQueryClient } from '@tanstack/react-query'
import { useSnackbar } from 'notistack'
import { useEffect } from 'react'

const TOPIC_QUERIES: Record<string, string[][]> = {
  'tasks.changed': [['tasks'], ['overview'], ['agents']],
  'agents.changed': [['agents'], ['agent-runs'], ['agent-lessons']],
  'schedules.changed': [['schedules']],
  'teams.changed': [['teams'], ['team-runs'], ['team-run']],
  'customers.changed': [['conversations'], ['conversation'], ['customers'], ['customer'], ['chatbots'], ['channel-accounts']],
  'customers.channels': [['channel-accounts']],
  'voice.changed': [['voice-options']],
  'code.changed': [['code-projects']],
  'code.checkpoint': [['code-tree'], ['code-git'], ['code-checkpoints'], ['code-cp-changes'], ['code-stamp']],
  'brain.changed': [['files'], ['graph'], ['memory']],
  'watches.changed': [['watches']],
  'plan.changed': [['plan']],
  'backup.changed': [['backup']],
  'improve.changed': [['improve-exps'], ['improve-exp'], ['improve-targets']],
  'approvals.changed': [['approvals']],
  inbox: [['inbox'], ['overview']],
}

export function useLiveEvents(enabled: boolean) {
  const qc = useQueryClient()
  const { enqueueSnackbar } = useSnackbar()
  useEffect(() => {
    if (!enabled) return
    let es: EventSource | null = null
    let retry: ReturnType<typeof setTimeout>
    const open = () => {
      es = new EventSource('/api/events', { withCredentials: true })
      es.onmessage = (m) => {
        const ev = JSON.parse(m.data) as { topic: string; data: { title?: string } }
        for (const key of TOPIC_QUERIES[ev.topic] ?? []) qc.invalidateQueries({ queryKey: key })
        if (ev.topic === 'inbox' && ev.data.title) enqueueSnackbar(ev.data.title, { variant: 'info' })
      }
      es.onerror = () => {
        es?.close()
        retry = setTimeout(open, 5000)
      }
    }
    open()
    return () => {
      clearTimeout(retry)
      es?.close()
    }
  }, [enabled, qc, enqueueSnackbar])
}
