import { lazy, useEffect, useState } from 'react'
import {
  QueryClient,
  QueryClientProvider,
  useMutation,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query'
import { Link, NavLink, Navigate, useLocation, useNavigate } from 'react-router'
import {
  AlertCircle,
  ArrowRight,
  BookOpen,
  ChartColumn,
  Eye,
  EyeOff,
  History,
  Info,
  LayoutGrid,
  LogOut,
  PenLine,
  UserRound,
  Users,
} from 'lucide-react'
import { HomeLogo, Tools } from '../components/shared/Tools'
import { Loading, Failure } from '../components/shared/States'
import { useLocale } from '../i18n/locale'
import {
  session,
  login,
  logout,
  setLanguage,
  type Account,
  type Language,
} from '../services/api/session'
import { fixtureMode } from '../services/api/http'

const School = lazy(() => import('../features/classroom/School'))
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
function WorkspaceShell() {
  const { t, choose } = useLocale()
  const cache = useQueryClient()
  const location = useLocation()
  const navigate = useNavigate()
  const [expired, setExpired] = useState(false)
  const {
    data: user,
    isPending,
    error,
    refetch,
  } = useQuery({
    queryKey: ['session'],
    queryFn: ({ signal }) => session(signal),
    staleTime: Infinity,
  })
  useEffect(() => {
    function expire() {
      if (cache.getQueryData(['session'])) {
        cache.setQueryData(['session'], null)
        cache.removeQueries({ predicate: (q) => q.queryKey[0] !== 'session' })
        setExpired(true)
      }
    }
    window.addEventListener('session-expired', expire)
    return () => window.removeEventListener('session-expired', expire)
  }, [cache])
  useEffect(() => {
    if (user?.language) choose(user.language)
  }, [user?.language, choose])
  const exit = useMutation({
    mutationFn: logout,
    onSuccess: () => {
      cache.setQueryData(['session'], null)
      cache.removeQueries({ predicate: (q) => q.queryKey[0] !== 'session' })
      navigate('/', { replace: true })
    },
  })
  function accept(account: Account) {
    setExpired(false)
    cache.setQueryData(['session'], account)
  }
  if (isPending) return <Loading />
  if (!user)
    return (
      <>
        <header className="wrap row spread auth-head">
          <HomeLogo />
          <Tools />
        </header>
        <main id="main" className="auth narrow panel">
          <SignIn accept={accept} expired={expired} />
          {error && <Failure error={error} retry={refetch} />}
        </main>
      </>
    )
  const student = user.role === 'student'
  const links = student
    ? [
        { to: '/student', icon: LayoutGrid, label: t('Overview', 'होम') },
        { to: '/practice', icon: PenLine, label: t('Practice', 'अभ्यास') },
        { to: '/classes', icon: Users, label: t('Classes', 'कक्षाएँ') },
        { to: '/history', icon: History, label: t('History', 'इतिहास') },
      ]
    : [
        { to: '/teacher', icon: LayoutGrid, label: t('Overview', 'होम') },
        { to: '/classes', icon: Users, label: t('Classes', 'कक्षाएँ') },
        {
          to: '/assignments',
          icon: BookOpen,
          label: t('Assignments', 'असाइनमेंट'),
        },
        { to: '/insights', icon: ChartColumn, label: t('Insights', 'विश्लेषण') },
      ]
  const home = student ? '/student' : '/teacher'
  const path = location.pathname
  const current = links.find((l) => l.to === path)
  const profile = path === '/profile'
  return (
    <div className="workspace">
      <header className="workspace-head">
        <div className="wrap row spread">
          <HomeLogo />
          <Tools />
          {user.language && (
            <NavLink
              className="avatar"
              to="/profile"
              aria-label={t('Profile', 'प्रोफ़ाइल')}
            >
              <UserRound />
            </NavLink>
          )}
        </div>
        {user.language && (
          <nav className="wrap row">
            {links.map(({ to, icon: Icon, label }) => (
              <NavLink key={to} to={to}>
                <Icon />
                {label}
              </NavLink>
            ))}
          </nav>
        )}
      </header>
      <main className="wrap workspace-main" id="main">
        {!user.language || profile ? (
          <div className="panel narrow flow">
            <h1>
              {user.language
                ? user.name
                : t('Choose your language', 'अपनी भाषा चुनें')}
            </h1>
            <p>{student ? t('Student', 'छात्र') : t('Teacher', 'शिक्षक')}</p>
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
        ) : !current ? (
          <Navigate replace to={home} />
        ) : path === '/practice' ? (
          <Tutor />
        ) : path === '/history' ? (
          <HistoryPage />
        ) : (
          <School account={user} />
        )}
      </main>
    </div>
  )
}

function SignIn({
  accept,
  expired,
}: {
  accept: (user: Account) => void
  expired: boolean
}) {
  const { t } = useLocale()
  const [visible, setVisible] = useState(false)
  const [validation, setValidation] = useState('')
  const auth = useMutation({
    mutationFn: (form: FormData) =>
      login(String(form.get('email')).trim(), String(form.get('password'))),
    onSuccess: accept,
    gcTime: 0,
  })
  return (
    <form
      className="flow"
      noValidate
      onSubmit={(e) => {
        e.preventDefault()
        if (auth.isPending) return
        const form = e.currentTarget
        const invalid = form.querySelector<HTMLInputElement>('input:invalid')
        auth.reset()
        if (invalid) {
          setValidation(
            invalid.name === 'email'
              ? t('Enter a valid email address.', 'सही ईमेल लिखें।')
              : t('Enter your password.', 'अपना पासवर्ड लिखें।'),
          )
          invalid.focus()
          return
        }
        setValidation('')
        auth.mutate(new FormData(form))
      }}
    >
      <div className="auth-intro">
        <h1>{t('Sign in', 'साइन इन')}</h1>
        <p>
          {t(
            'Continue to your AxiomArc learning workspace.',
            'अपने AxiomArc कार्यक्षेत्र में जाने के लिए साइन इन करें।',
          )}
        </p>
      </div>
      {expired && (
        <div className="notice error" role="alert">
          <AlertCircle />
          <span>
            {t(
              'Session expired. Sign in to continue.',
              'सत्र समाप्त। जारी रखने के लिए साइन इन करें।',
            )}
          </span>
        </div>
      )}
      {fixtureMode ? (
        <div className="notice demo-card">
          <Info />
          <div className="demo-accounts">
            <strong>{t('Demo accounts', 'डेमो खाते')}</strong>
            <span>
              {t('Student', 'छात्र')} · <code>student@example.test</code>
            </span>
            <span>
              {t('Teacher', 'शिक्षक')} · <code>teacher@example.test</code>
            </span>
            <span>
              {t('Password', 'पासवर्ड')} · <code>learn-demo</code>
            </span>
          </div>
        </div>
      ) : (
        <div className="notice">
          <Info />
          <span>
            {t(
              'School sign-in is not connected yet. Do not enter a real password.',
              'स्कूल की साइन इन सेवा जुड़ी नहीं है। असली पासवर्ड न डालें।',
            )}
          </span>
        </div>
      )}
      <label>
        {t('Email', 'ईमेल')}
        <input
          required
          name="email"
          type="email"
          autoComplete="username"
          placeholder="name@school.edu"
          disabled={!fixtureMode}
        />
      </label>
      <div>
        <label htmlFor="password">{t('Password', 'पासवर्ड')}</label>
        <div className="password">
          <input
            id="password"
            name="password"
            required
            type={visible ? 'text' : 'password'}
            autoComplete="current-password"
            disabled={!fixtureMode}
          />
          <button
            type="button"
            className="icon"
            disabled={!fixtureMode}
            aria-label={
              visible
                ? t('Hide password', 'पासवर्ड छिपाएँ')
                : t('Show password', 'पासवर्ड दिखाएँ')
            }
            onClick={() => setVisible(!visible)}
          >
            {visible ? <EyeOff /> : <Eye />}
          </button>
        </div>
      </div>
      {validation && (
        <p role="alert" className="error">
          {validation}
        </p>
      )}
      <Failure error={auth.error} />
      <button className="btn primary" disabled={auth.isPending || !fixtureMode}>
        {auth.isPending
          ? t('Signing in…', 'प्रतीक्षा करें…')
          : t('Sign in', 'साइन इन')}
        <ArrowRight />
      </button>
      <Link className="link" to="/">
        {t('Back to home', 'होम पर लौटें')}
      </Link>
    </form>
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
  const [language, select] = useState<Language>(account.language ?? lang)
  const save = useMutation({
    mutationFn: setLanguage,
    onSuccess: (data) => {
      choose(language)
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
                  select(l)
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
