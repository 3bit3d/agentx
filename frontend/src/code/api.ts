// Coding workspace: types and small helpers shared by the /code page and the chat.
import { api } from '../api/client'
import { t } from '../i18n'

export interface Project { id: string; name: string; path: string; origin: string; created_at: number; opened_at: number; exists?: boolean; home?: string; parent?: string }
export interface TreeEntry { name: string; path: string; dir: boolean; size: number; heavy: boolean }
export interface OpenFile {
  path: string; size: number; version: string; language: string; content: string
  eol?: 'lf' | 'crlf'; binary?: boolean; too_big?: boolean; encoding?: string
}
export interface Checkpoint { id: string; at: number; label: string; files: number; added: number; removed: number }
export interface FileChange { path: string; status: 'added' | 'modified' | 'deleted'; added: number; removed: number; binary: boolean }
export interface GitFile { path: string; old: string; kind: string; staged: boolean }
export interface GitStatus { repo: boolean; branch?: string; upstream?: string; ahead?: number; behind?: number; files?: GitFile[]; remote?: string }
export interface Diff { path: string; before: string | null; after: string | null }
export interface TermInfo { id: string; project_id: string; title: string; cwd: string; created_at: number; alive: boolean }
export interface CodeTurn { project: string; checkpoint: string; files: FileChange[]; count: number }

export const P = (pid: string) => `/code/projects/${pid}`

export const codeApi = {
  restore: (pid: string, sha: string, paths?: string[]) =>
    api.post<{ ok: boolean; undo: string | null }>(`${P(pid)}/checkpoints/${sha}/restore`, { paths: paths ?? null }),
  checkpointDiff: (pid: string, sha: string, path: string) => api.get<Diff>(`${P(pid)}/checkpoints/${sha}/diff`, { path }),
  gitDiff: (pid: string, path: string) => api.get<Diff>(`${P(pid)}/git/diff`, { path }),
}

export const KIND_COLOR: Record<string, string> = {
  added: '#2CA87F', untracked: '#2CA87F', modified: '#E58A00', deleted: '#DC2626', renamed: '#4680FF', copied: '#4680FF', conflict: '#DC2626',
}
export const KIND_LETTER: Record<string, string> = {
  added: 'A', untracked: 'U', modified: 'M', deleted: 'D', renamed: 'R', copied: 'C', conflict: '!',
}
export const KIND_LABEL: Record<string, string> = {
  added: 'Thêm mới', untracked: 'Chưa theo dõi', modified: 'Đã sửa', deleted: 'Đã xoá', renamed: 'Đổi tên', copied: 'Đã sao chép', conflict: 'Xung đột',
}

// Checkpoint labels are written by the server in Vietnamese; show them in the UI language.
const LABELS: [RegExp, string][] = [
  [/^Trước lượt AI: (.*)$/s, 'Trước lượt AI: {x}'], [/^Trước lượt AI$/, 'Trước lượt AI'],
  [/^Trước khi xoá (.*)$/, 'Trước khi xoá {x}'], [/^Trước khi đổi tên (.*)$/, 'Trước khi đổi tên {x}'],
  [/^Trước khi khôi phục mốc (.*)$/, 'Trước khi khôi phục mốc {x}'], [/^Trước khi pull$/, 'Trước khi pull'],
  [/^Trước khi gộp (.*)$/, 'Trước khi gộp {x}'],
  [/^Trước khi bỏ thay đổi chưa commit$/, 'Trước khi bỏ thay đổi chưa commit'], [/^Lưu thủ công$/, 'Lưu thủ công'],
]
export function checkpointLabel(label: string): string {
  for (const [re, key] of LABELS) {
    const m = re.exec(label)
    if (m) return t(key, { x: m[1] ?? '' })
  }
  return label
}
