import { lazy, Suspense, useEffect, useState } from 'react'
import { createBrowserRouter, RouterProvider, Outlet, Link } from 'react-router'
import { LocaleContext, useLocale } from '../i18n/locale'
import { fixtureMode } from '../services/api/http'
import type { Language, ThemePreference } from '../services/api/session'
import { Loading } from '../components/shared/States'
import { Landing } from '../features/public/Landing'

const Workspace = lazy(() => import('./Workspace'))
const GetStarted = lazy(() => import('../features/public/GetStarted'))

function Page() {
  const { t } = useLocale()
  return (
    <div className="app-root">
      {fixtureMode && (
        <div className="demo-bar">
          {t(
            'Development fixtures · Synthetic data only',
            'विकास डेमो · केवल काल्पनिक डेटा',
          )}
        </div>
      )}
      <a href="#main" className="skip">
        {t('Skip to content', 'सामग्री पर जाएँ')}
      </a>
      <Suspense fallback={<Loading />}>
        <Outlet />
      </Suspense>
    </div>
  )
}
function ErrorPage() {
  const { t } = useLocale()
  return (
    <main className="panel narrow">
      <h1>{t('Page unavailable', 'पेज उपलब्ध नहीं है')}</h1>
      <Link to="/">{t('Return home', 'होम पर जाएँ')}</Link>
    </main>
  )
}
const router = createBrowserRouter([
  {
    element: <Page />,
    errorElement: <ErrorPage />,
    children: [
      { path: '/', element: <Landing /> },
      { path: '/get-started', element: <GetStarted /> },
      { path: '*', element: <Workspace /> },
    ],
  },
])

function preference(name: string) {
  try {
    return localStorage.getItem(name)
  } catch {
    return null
  }
}
export function App() {
  const [lang, choose] = useState<Language>(() =>
    preference('language') === 'hi' ? 'hi' : 'en',
  )
  const [themeMode, setThemeMode] = useState<ThemePreference>(() => {
    const saved = preference('themeMode')
    if (saved === 'light' || saved === 'dark' || saved === 'system')
      return saved
    const legacy = preference('theme')
    if (legacy === 'light' || legacy === 'dark') return legacy
    return 'system'
  })
  const [systemDark, setSystemDark] = useState(
    () => matchMedia('(prefers-color-scheme: dark)').matches,
  )
  const [reducedMotion, setReducedMotion] = useState<boolean>(() => {
    const saved = preference('reducedMotion')
    if (saved === 'true') return true
    if (saved === 'false') return false
    return matchMedia('(prefers-reduced-motion: reduce)').matches
  })

  useEffect(() => {
    const mql = matchMedia('(prefers-color-scheme: dark)')
    const onChange = (e: MediaQueryListEvent) => setSystemDark(e.matches)
    mql.addEventListener('change', onChange)
    return () => mql.removeEventListener('change', onChange)
  }, [])

  const dark =
    themeMode === 'dark' ? true : themeMode === 'light' ? false : systemDark
  const theme = dark ? 'dark' : 'light'

  useEffect(() => {
    document.documentElement.lang = lang
    document.documentElement.dataset.theme = theme
    document.documentElement.dataset.motion = reducedMotion
      ? 'reduced'
      : 'normal'
    try {
      localStorage.setItem('theme', theme)
      localStorage.setItem('themeMode', themeMode)
      localStorage.setItem('language', lang)
      localStorage.setItem('reducedMotion', String(reducedMotion))
    } catch {
      /* Storage may be disabled. */
    }
  }, [lang, theme, themeMode, reducedMotion])

  return (
    <LocaleContext.Provider
      value={{
        lang,
        choose,
        dark,
        themeMode,
        setThemeMode,
        toggle: () => setThemeMode(dark ? 'light' : 'dark'),
        reducedMotion,
        setReducedMotion,
        t: (en, hi) => (lang === 'hi' ? hi : en),
      }}
    >
      <RouterProvider router={router} />
    </LocaleContext.Provider>
  )
}
