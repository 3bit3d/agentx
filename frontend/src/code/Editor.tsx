// CodeMirror 6: the code editor and the side-by-side diff. Languages load only when a file needs them.
import { useTheme } from '@mui/material'
import { Box } from '@mui/material'
import { indentWithTab } from '@codemirror/commands'
import { MergeView } from '@codemirror/merge'
import { Compartment, EditorState, type Extension } from '@codemirror/state'
import { oneDark } from '@codemirror/theme-one-dark'
import { EditorView, keymap } from '@codemirror/view'
import { basicSetup } from 'codemirror'
import { useEffect, useRef } from 'react'

async function language(name: string, path: string): Promise<Extension> {
  const ext = path.split('.').pop()?.toLowerCase() ?? ''
  switch (name) {
    case 'python': return (await import('@codemirror/lang-python')).python()
    case 'javascript': return (await import('@codemirror/lang-javascript')).javascript({ jsx: ext === 'jsx' })
    case 'typescript': return (await import('@codemirror/lang-javascript')).javascript({ typescript: true, jsx: ext === 'tsx' })
    case 'html': return (await import('@codemirror/lang-html')).html()
    case 'css': return (await import('@codemirror/lang-css')).css()
    case 'json': return (await import('@codemirror/lang-json')).json()
    case 'markdown': return (await import('@codemirror/lang-markdown')).markdown()
    default: return []
  }
}

const base = EditorView.theme({
  '&': { height: '100%', fontSize: '13px' },
  '.cm-scroller': { fontFamily: 'ui-monospace, "Cascadia Code", Consolas, monospace', lineHeight: 1.55 },
  '&.cm-focused': { outline: 'none' },
})

/** Language-aware for paths with no language from the server too (diffs). */
export function guessLanguage(path: string): string {
  const ext = path.split('.').pop()?.toLowerCase() ?? ''
  return ({ py: 'python', js: 'javascript', jsx: 'javascript', mjs: 'javascript', ts: 'typescript', tsx: 'typescript', html: 'html', vue: 'html', css: 'css', scss: 'css', json: 'json', md: 'markdown' } as Record<string, string>)[ext] ?? ''
}

export function CodeEditor({ doc, path, lang, onChange, onSave, readOnly = false, jumpTo }: {
  doc: string; path: string; lang: string; onChange: (text: string) => void; onSave: () => void; readOnly?: boolean; jumpTo?: { line: number; n: number }
}) {
  const host = useRef<HTMLDivElement>(null)
  const view = useRef<EditorView | null>(null)
  const langSlot = useRef(new Compartment())
  const themeSlot = useRef(new Compartment())
  const handlers = useRef({ onChange, onSave })
  handlers.current = { onChange, onSave }
  const dark = useTheme().palette.mode === 'dark'

  // one view per open file: switching tabs remounts (key={path}), so undo history stays with its file
  useEffect(() => {
    const v = new EditorView({
      parent: host.current!,
      state: EditorState.create({
        doc,
        extensions: [
          basicSetup, base, keymap.of([indentWithTab, { key: 'Mod-s', preventDefault: true, run: () => { handlers.current.onSave(); return true } }]),
          langSlot.current.of([]), themeSlot.current.of(dark ? oneDark : []),
          EditorState.readOnly.of(readOnly),
          EditorView.updateListener.of((u) => { if (u.docChanged) handlers.current.onChange(u.state.doc.toString()) }),
        ],
      }),
    })
    view.current = v
    let alive = true
    language(lang || guessLanguage(path), path).then((l) => { if (alive) v.dispatch({ effects: langSlot.current.reconfigure(l) }) })
    return () => { alive = false; v.destroy(); view.current = null }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path])

  useEffect(() => { view.current?.dispatch({ effects: themeSlot.current.reconfigure(dark ? oneDark : []) }) }, [dark])

  // the file was reloaded from disk (conflict resolved, AI changed it): replace the text, keep the cursor near
  useEffect(() => {
    const v = view.current
    if (!v || v.state.doc.toString() === doc) return
    const head = Math.min(v.state.selection.main.head, doc.length)
    v.dispatch({ changes: { from: 0, to: v.state.doc.length, insert: doc }, selection: { anchor: head } })
  }, [doc])

  useEffect(() => {
    const v = view.current
    if (!v || !jumpTo) return
    const line = v.state.doc.line(Math.min(Math.max(1, jumpTo.line), v.state.doc.lines))
    v.dispatch({ selection: { anchor: line.from, head: line.to }, effects: EditorView.scrollIntoView(line.from, { y: 'center' }) })
    v.focus()
  }, [jumpTo])

  return <Box ref={host} sx={{ height: '100%', overflow: 'hidden', '& .cm-editor': { height: '100%' } }} />
}

export function DiffView({ before, after, path, height = '100%', wrap = false }: { before: string; after: string; path: string; height?: string | number; wrap?: boolean }) {
  const host = useRef<HTMLDivElement>(null)
  const dark = useTheme().palette.mode === 'dark'
  useEffect(() => {
    let mv: MergeView | null = null
    let alive = true
    language(guessLanguage(path), path).then((l) => {
      if (!alive) return
      const ext = [basicSetup, base, l, EditorState.readOnly.of(true), EditorView.editable.of(false), ...(wrap ? [EditorView.lineWrapping] : []), ...(dark ? [oneDark] : [])]
      mv = new MergeView({ a: { doc: before, extensions: ext }, b: { doc: after, extensions: ext }, parent: host.current!, collapseUnchanged: { margin: 3, minSize: 6 }, gutter: true })
    })
    return () => { alive = false; mv?.destroy() }
  }, [before, after, path, dark, wrap])
  return <Box ref={host} sx={{ height, overflow: 'auto', border: 1, borderColor: 'divider', borderRadius: 2, '& .cm-mergeView': { height: '100%' }, '& .cm-editor': { fontSize: 12.5 } }} />
}
