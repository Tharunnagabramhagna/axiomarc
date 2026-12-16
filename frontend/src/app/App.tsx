import { lazy, Suspense, useEffect, useState } from 'react'
import { createBrowserRouter, RouterProvider, Outlet, Link } from 'react-router'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { LocaleContext, useLocale } from '../i18n/locale'
import { fixtureMode } from '../services/api/http'
import type { Language } from '../services/api/session'
import { Loading } from '../components/shared/States'
import { Landing } from '../features/public/Landing'

const Workspace = lazy(() => import('./Workspace'))
const client = new QueryClient({
  defaultOptions: {
    queries: { refetchOnWindowFocus: false, staleTime: 30000, retry: false },
    mutations: { retry: false },
  },
})

function Page() {
  const { t } = useLocale()
  return (
    <>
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
    </>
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
  const [dark, setDark] = useState(() =>
    preference('theme')
      ? preference('theme') === 'dark'
      : matchMedia('(prefers-color-scheme: dark)').matches,
  )
  const theme = dark ? 'dark' : 'light'
  useEffect(() => {
    document.documentElement.lang = lang
    document.documentElement.dataset.theme = theme
    try {
      localStorage.setItem('theme', theme)
      localStorage.setItem('language', lang)
    } catch {
      /* Storage may be disabled. */
    }
  }, [lang, theme])
  return (
    <LocaleContext.Provider
      value={{
        lang,
        choose,
        dark,
        toggle: () => setDark(!dark),
        t: (en, hi) => (lang === 'hi' ? hi : en),
      }}
    >
      <QueryClientProvider client={client}>
        <RouterProvider router={router} />
      </QueryClientProvider>
    </LocaleContext.Provider>
  )
}
