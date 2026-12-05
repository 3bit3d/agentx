// "Read aloud" on an answer. One reading at a time across the page: starting another stops this one.
import { CircularProgress, IconButton, Tooltip } from '@mui/material'
import { useSnackbar } from 'notistack'
import { StopCircle, VolumeHigh } from 'iconsax-react'
import { useEffect, useSyncExternalStore } from 'react'
import { t } from '../../i18n'
import { useVoiceOptions } from '../../voice/options'
import { sharedSpeaker } from '../../voice/speaker'

let reading: { key: string; state: string } | null = null
const listeners = new Set<() => void>()
const emit = () => listeners.forEach((l) => l())
const subscribe = (l: () => void) => { listeners.add(l); return () => listeners.delete(l) }

export function stopReading() { sharedSpeaker().stop() }

export function ReadAloud({ id, text }: { id: string; text: string }) {
  const { enqueueSnackbar } = useSnackbar()
  const options = useVoiceOptions()
  const now = useSyncExternalStore(subscribe, () => reading)
  const mine = now?.key === id

  useEffect(() => {
    const sp = sharedSpeaker()
    sp.onState = (s) => {
      if (reading) reading = s === 'idle' ? null : { ...reading, state: s }
      emit()
    }
  }, [])

  const toggle = () => {
    const sp = sharedSpeaker()
    sp.stop()
    if (mine) return
    sp.engine = options.data?.settings.tts === 'browser' ? 'browser' : 'server'
    sp.rate = options.data?.settings.rate ?? 1.1
    sp.onError = (m) => enqueueSnackbar(t('Giọng máy chủ lỗi, dùng giọng của trình duyệt: {error}', { error: m }), { variant: 'warning', preventDuplicate: true })
    reading = { key: id, state: 'loading' }
    emit()
    sp.say(text)
    if (!sp.busy) { reading = null; emit(); enqueueSnackbar(t('Không có gì để đọc'), { variant: 'info' }) }
  }

  return (
    <Tooltip title={mine ? t('Dừng đọc') : t('Đọc to')}>
      <IconButton size="small" onClick={toggle} aria-label={mine ? t('Dừng đọc') : t('Đọc to')} sx={{ color: mine ? 'primary.main' : undefined }}>
        {mine && now?.state === 'loading' ? <CircularProgress size={14} /> : mine ? <StopCircle size={14} color="currentColor" /> : <VolumeHigh size={14} color="currentColor" />}
      </IconButton>
    </Tooltip>
  )
}
