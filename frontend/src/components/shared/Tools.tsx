import { Globe2, Moon, Sun, ChevronDown } from 'lucide-react'
import { Link } from 'react-router'
import { useLocale } from '../../i18n/locale'
import type { Language } from '../../services/api/session'
import { BrandLogo } from './BrandLogo'

export function HomeLogo() {
  const { dark } = useLocale()
  return (
    <Link to="/" className="brand">
      <BrandLogo appearance={dark ? 'dark' : 'light'} />
    </Link>
  )
}
export function Tools({
  onLanguageChange,
}: {
  onLanguageChange?: ((next: Language) => void) | undefined
} = {}) {
  const { t, lang, choose, dark, toggle } = useLocale()
  return (
    <div className="tools row">
      <label className="language row">
        <Globe2 />
        <span>{t('English', 'हिन्दी')}</span>
        <ChevronDown />
        <select
          aria-label={t('Language', 'भाषा')}
          value={lang}
          onChange={(e) => {
            const next: Language = e.target.value === 'hi' ? 'hi' : 'en'
            choose(next)
            onLanguageChange?.(next)
          }}
        >
          <option value="en">English</option>
          <option value="hi">हिन्दी</option>
        </select>
      </label>
      <button
        type="button"
        className="icon"
        onClick={toggle}
        aria-label={
          dark ? t('Light theme', 'हल्की थीम') : t('Dark theme', 'गहरी थीम')
        }
      >
        {dark ? <Sun /> : <Moon />}
      </button>
    </div>
  )
}
