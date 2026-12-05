// UI language. Vietnamese is the source text in the code; English comes from the dictionaries in ./en/.
//   t('Trò chuyện')                    -> "Chat" in English, unchanged in Vietnamese
//   t('{n} tin nhắn', { n: 4 })        -> "4 messages"
// A missing English entry falls back to the Vietnamese text, so nothing ever shows blank.
// Switching language remounts the app (see LangProvider), so module-level calls to t() at render time
// always see the current language.
import { createContext, Fragment, useContext, useState, type ReactNode } from 'react'

export type Lang = 'vi' | 'en'
const KEY = 'agentx.lang'

const dicts = import.meta.glob<{ default: Record<string, string> }>('./en/*.ts', { eager: true })
const EN: Record<string, string> = Object.assign({}, ...Object.values(dicts).map((m) => m.default))

let current: Lang = (localStorage.getItem(KEY) as Lang) === 'en' ? 'en' : 'vi'

// A key may carry a context after '::' when one Vietnamese word needs two English ones:
//   t('Kết nối')          -> "Connections" (menu)     t('Kết nối::button') -> "Connect"
// Vietnamese shows the part before '::'.
export function t(vi: string, vars?: Record<string, string | number>): string {
  const plain = vi.split('::')[0]
  let s = current === 'en' ? EN[vi] ?? EN[plain] ?? plain : plain
  if (vars) {
    // plural: '{n} {n|note|notes}' picks the first word when n is 1
    s = s.replace(/\{(\w+)\|([^|}]*)\|([^}]*)\}/g, (_, k, one, many) => (Number(vars[k]) === 1 ? one : many))
    for (const [k, v] of Object.entries(vars)) s = s.split(`{${k}}`).join(String(v))
  }
  return s
}

export const lang = () => current
/** Locale for dates and numbers. */
export const locale = () => (current === 'en' ? 'en-US' : 'vi-VN')

const Ctx = createContext<{ lang: Lang; setLang: (l: Lang) => void }>({ lang: current, setLang: () => {} })

export function LangProvider({ children }: { children: ReactNode }) {
  const [value, setValue] = useState<Lang>(current)
  const setLang = (l: Lang) => {
    current = l
    localStorage.setItem(KEY, l)
    document.documentElement.lang = l
    setValue(l)
  }
  document.documentElement.lang = value
  return <Ctx.Provider value={{ lang: value, setLang }}><Fragment key={value}>{children}</Fragment></Ctx.Provider>
}

export const useLang = () => useContext(Ctx)
