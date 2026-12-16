import { createContext, useContext } from 'react'
import type { Language } from '../services/api/session'

type Locale = {
  lang: Language
  choose: (next: Language) => void
  dark: boolean
  toggle: () => void
  t: (en: string, hi: string) => string
}
export const LocaleContext = createContext<Locale | null>(null)
export function useLocale() {
  const settings = useContext(LocaleContext)
  if (!settings) throw new Error('Missing language provider')
  return settings
}
