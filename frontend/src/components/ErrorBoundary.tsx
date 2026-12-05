// Keeps one broken page from blanking the whole app: the menu stays usable and the error is shown.
import { Alert, Button, Stack } from '@mui/material'
import { Component, type ReactNode } from 'react'
import { t } from '../i18n'

// A page's code could not be loaded: AgentX was restarting or rebuilt while the tab stayed open. The browser
// remembers a failed import for the life of the page, so only a full reload can fetch it again.
const CHUNK_ERROR = /dynamically imported module|Importing a module script failed|Loading chunk|ChunkLoadError/i
const KEY = 'agentx.chunkReloadAt'

export function isChunkError(error: Error | null): boolean {
  return !!error && CHUNK_ERROR.test(error.message)
}

export class ErrorBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null }

  static getDerivedStateFromError(error: Error) {
    return { error }
  }

  componentDidCatch(error: Error) {
    console.error(error)
    if (isChunkError(error) && Date.now() - Number(sessionStorage.getItem(KEY) ?? 0) > 15_000) {
      sessionStorage.setItem(KEY, String(Date.now()))  // once: if the server is really down, stay on the message
      location.reload()
    }
  }

  render() {
    const { error } = this.state
    if (!error) return this.props.children
    const chunk = isChunkError(error)
    return (
      <Stack spacing={2} sx={{ maxWidth: 640, mx: 'auto', mt: 6 }}>
        <Alert severity={chunk ? 'warning' : 'error'}>
          {chunk ? t('Không tải được trang này: AgentX vừa khởi động lại hoặc vừa cập nhật. Bấm Tải lại trang để tiếp tục.')
            : t('Trang này gặp lỗi: {message}', { message: error.message })}
        </Alert>
        <Button variant="contained" onClick={() => (chunk ? location.reload() : this.setState({ error: null }))}>
          {chunk ? t('Tải lại trang') : t('Thử lại')}
        </Button>
      </Stack>
    )
  }
}
