import { lazy, useEffect, useRef, useState } from 'react'
import {
  QueryClient,
  QueryClientProvider,
  useMutation,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query'
import { Navigate, useLocation, useNavigate } from 'react-router'
import { LogOut } from 'lucide-react'
import { HomeLogo, Tools } from '../components/shared/Tools'
import { Shell } from '../components/shared/Shell'
import { Loading, Failure, PageHeader } from '../components/shared/States'
import { useLocale } from '../i18n/locale'
import {
  session,
  logout,
  setLanguage,
  type Account,
  type Language,
} from '../services/api/session'
import { AuthScreen, type AuthIntent, type AuthMode } from './Auth'

const School = lazy(() => import('../features/classroom/School'))
const TeacherOverview = lazy(
  () => import('../features/classroom/TeacherOverview'),
)
const StudentOverview = lazy(() => import('../features/tutor/StudentOverview'))
const Tutor = lazy(() => import('../features/tutor/Tutor'))
const HistoryPage = lazy(() => import('../features/tutor/History'))
const client = new QueryClient({
  defaultOptions: {
    queries: { refetchOnWindowFocus: false, staleTime: 30000, retry: false },
    mutations: { retry: false },
  },
})

export default function Workspace() {
  return (
    <QueryClientProvider client={client}>
      <WorkspaceShell />
    </QueryClientProvider>
  )
}

function authRoute(pathname: string): { intent: AuthIntent; mode: AuthMode } {
  if (pathname === '/student/sign-up') {
    return { intent: 'student', mode: 'signup' }
  }
  if (pathname === '/teacher/sign-up') {
    return { intent: 'teacher', mode: 'signup' }
  }
  if (pathname === '/student/sign-in') {
    return { intent: 'student', mode: 'signin' }
  }
  if (pathname === '/teacher/sign-in') {
    return { intent: 'teacher', mode: 'signin' }
  }
  return { intent: 'general', mode: 'signin' }
}

const SESSION_SYNC_KEY = 'axiomarc.session_sync'

function notifySessionChanged() {
  try {
    if (typeof BroadcastChannel !== 'undefined') {
      const ch = new BroadcastChannel('axiomarc-auth')
      ch.postMessage({ type: 'session-changed', at: Date.now() })
      ch.close()
    }
  } catch {
    /* ignore BroadcastChannel errors */
  }
  try {
    localStorage.setItem(SESSION_SYNC_KEY, String(Date.now()))
  } catch {
    /* ignore storage errors */
  }
}

function WorkspaceShell() {
  const { t, choose } = useLocale()
  const cache = useQueryClient()
  const location = useLocation()
  const navigate = useNavigate()
  const [expired, setExpired] = useState(false)
  const lastIdentity = useRef<string | null>(null)
  const {
    data: user,
    isPending,
    error,
    refetch,
  } = useQuery({
    queryKey: ['session'],
    queryFn: ({ signal }) => session(signal),
    staleTime: 0,
    refetchOnWindowFocus: true,
  })
  useEffect(() => {
    const nextIdentity = user ? `${user.role}:${user.name}` : null
    if (
      lastIdentity.current !== null &&
      nextIdentity !== lastIdentity.current
    ) {
      cache.removeQueries({ predicate: (q) => q.queryKey[0] !== 'session' })
    }
    lastIdentity.current = nextIdentity
  }, [user, cache])
  useEffect(() => {
    function expire() {
      if (cache.getQueryData(['session'])) {
        cache.setQueryData(['session'], null)
        cache.removeQueries({ predicate: (q) => q.queryKey[0] !== 'session' })
        setExpired(true)
      }
    }
    function syncSession() {
      void cache.invalidateQueries({ queryKey: ['session'] })
    }
    function onStorage(e: StorageEvent) {
      if (e.key === SESSION_SYNC_KEY) syncSession()
    }
    function onVisibility() {
      if (document.visibilityState === 'visible') syncSession()
    }
    let ch: BroadcastChannel | null = null
    try {
      if (typeof BroadcastChannel !== 'undefined') {
        ch = new BroadcastChannel('axiomarc-auth')
        ch.onmessage = () => syncSession()
      }
    } catch {
      /* ignore BroadcastChannel errors */
    }
    window.addEventListener('session-expired', expire)
    window.addEventListener('session-role-changed', syncSession)
    window.addEventListener('storage', onStorage)
    document.addEventListener('visibilitychange', onVisibility)
    return () => {
      ch?.close()
      window.removeEventListener('session-expired', expire)
      window.removeEventListener('session-role-changed', syncSession)
      window.removeEventListener('storage', onStorage)
      document.removeEventListener('visibilitychange', onVisibility)
    }
  }, [cache])
  useEffect(() => {
    if (user?.language) choose(user.language)
  }, [user?.language, choose])
  const exit = useMutation({
    mutationFn: logout,
    onSuccess: () => {
      cache.setQueryData(['session'], null)
      cache.removeQueries({ predicate: (q) => q.queryKey[0] !== 'session' })
      notifySessionChanged()
      navigate('/', { replace: true })
    },
  })
  function accept(account: Account) {
    setExpired(false)
    cache.removeQueries({ predicate: (q) => q.queryKey[0] !== 'session' })
    cache.setQueryData(['session'], account)
    notifySessionChanged()
  }
  if (isPending) return <Loading />
  if (!user) {
    const { intent, mode } = authRoute(location.pathname)
    return (
      <AuthScreen
        intent={intent}
        mode={mode}
        expired={expired}
        sessionError={error}
        onRetrySession={() => {
          void refetch()
        }}
        accept={accept}
      />
    )
  }

  const student = user.role === 'student'
  if (!user.language) {
    return (
      <div className="auth-screen workspace">
        <header className="wrap row spread auth-head">
          <HomeLogo />
          <Tools />
        </header>
        <main className="workspace-main" id="main">
          <div className="panel lang-onboarding flow">
            <PageHeader
              eyebrow={student ? t('Student', 'छात्र') : t('Teacher', 'शिक्षक')}
              title={t('Choose your language', 'अपनी भाषा चुनें')}
              subtitle={t(
                'Pick the language for interface labels and guided hints. You can switch anytime without losing work.',
                'संकेत और इंटरफ़ेस के लिए भाषा चुनें। आप काम खोए बिना कभी भी भाषा बदल सकते हैं।',
              )}
            />
            <Preferences account={user} accept={accept} />
            <Failure error={exit.error} />
            <button
              type="button"
              className="btn secondary"
              disabled={exit.isPending}
              onClick={() => exit.mutate()}
            >
              <LogOut />
              {t('Sign out', 'साइन आउट')}
            </button>
          </div>
        </main>
      </div>
    )
  }

  const allowed = student
    ? ['/student', '/practice', '/tutor', '/classes', '/history', '/profile']
    : ['/teacher', '/classes', '/assignments', '/insights', '/profile']
  const home = student ? '/student' : '/teacher'
  const path = location.pathname
  if (!allowed.includes(path)) return <Navigate replace to={home} />
  const tutorRoute = path === '/practice' || path === '/tutor'

  const titles: Record<string, string> = {
    '/student': t('Overview', 'होम'),
    '/teacher': t('Overview', 'होम'),
    '/practice': t('Tutor workspace', 'अभ्यास कार्यक्षेत्र'),
    '/tutor': t('Tutor workspace', 'अभ्यास कार्यक्षेत्र'),
    '/classes': t('Classes', 'कक्षाएँ'),
    '/history': t('History', 'इतिहास'),
    '/assignments': t('Assignments', 'असाइनमेंट'),
    '/insights': t('Class insights', 'कक्षा विश्लेषण'),
    '/profile': t('Profile & settings', 'प्रोफ़ाइल और सेटिंग्स'),
  }

  return (
    <Shell
      account={user}
      title={titles[path] ?? 'AxiomArc'}
      signingOut={exit.isPending}
      onSignOut={() => exit.mutate()}
      onLanguageChange={(next) => {
        cache.setQueryData(['session'], (prev: Account | null | undefined) =>
          prev ? { ...prev, language: next } : prev,
        )
        void setLanguage(next)
          .then((updated) => cache.setQueryData(['session'], updated))
          .catch(() => {
            /* keep client choice if network fails */
          })
      }}
      layout={tutorRoute ? 'conversation' : 'default'}
    >
      {path === '/profile' ? (
        <div className="flow" style={{ maxWidth: '600px' }}>
          <PageHeader
            eyebrow={student ? t('Student', 'छात्र') : t('Teacher', 'शिक्षक')}
            title={user.name}
            subtitle={t(
              'Manage your preferred language and workspace settings.',
              'अपनी पसंदीदा भाषा और कार्यक्षेत्र सेटिंग्स प्रबंधित करें।',
            )}
          />
          <div className="panel flow">
            <Preferences account={user} accept={accept} />
            <Failure error={exit.error} />
          </div>
        </div>
      ) : path === '/student' ? (
        <StudentOverview account={user} />
      ) : path === '/teacher' ? (
        <TeacherOverview account={user} />
      ) : tutorRoute ? (
        <Tutor account={user} />
      ) : path === '/history' ? (
        <HistoryPage />
      ) : (
        <School account={user} />
      )}
    </Shell>
  )
}

function Preferences({
  account,
  accept,
}: {
  account: Account
  accept: (account: Account) => void
}) {
  const { t, lang, choose } = useLocale()
  const [draft, setDraft] = useState<{
    base: Language | null
    value: Language
  }>()
  const language: Language =
    draft && draft.base === account.language
      ? draft.value
      : (account.language ?? lang)
  const save = useMutation({
    mutationFn: setLanguage,
    onSuccess: (data) => {
      setDraft(undefined)
      choose(data.language ?? language)
      accept(data)
    },
  })
  return (
    <form
      className="flow"
      onSubmit={(e) => {
        e.preventDefault()
        if (!save.isPending) save.mutate(language)
      }}
    >
      <fieldset>
        <legend>{t('Preferred language', 'पसंदीदा भाषा')}</legend>
        <div className="row">
          {(['en', 'hi'] as const).map((l) => (
            <label className="row choice" key={l}>
              <input
                type="radio"
                name="lang"
                checked={language === l}
                onChange={() => {
                  save.reset()
                  setDraft({ base: account.language, value: l })
                }}
              />
              {l === 'en' ? 'English' : 'हिन्दी'}
            </label>
          ))}
        </div>
      </fieldset>
      <Failure error={save.error} />
      <button className="btn primary" disabled={save.isPending}>
        {save.isPending
          ? t('Saving…', 'सहेज रहे हैं…')
          : account.language
            ? t('Save preference', 'पसंद सहेजें')
            : t('Continue', 'जारी रखें')}
      </button>
      {account.language && save.isSuccess && (
        <p role="status">{t('Saved', 'सहेजा गया')}</p>
      )}
    </form>
  )
}
