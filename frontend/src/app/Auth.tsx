import { useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { Link, useNavigate } from 'react-router'
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Eye,
  EyeOff,
  GraduationCap,
  Info,
  ShieldCheck,
  Users,
} from 'lucide-react'
import steps from '../assets/steps.svg'
import { useLocale } from '../i18n/locale'
import { Failure } from '../components/shared/States'
import { HomeLogo, Tools } from '../components/shared/Tools'
import { login, register, type Account } from '../services/api/session'
import { fixtureMode } from '../services/api/http'
import './auth.css'

export type AuthIntent = 'general' | 'student' | 'teacher'
export type AuthMode = 'signin' | 'signup'

export function AuthScreen({
  intent,
  mode,
  expired,
  sessionError,
  onRetrySession,
  accept,
}: {
  intent: AuthIntent
  mode: AuthMode
  expired: boolean
  sessionError: unknown
  onRetrySession: () => void
  accept: (user: Account) => void
}) {
  const { t } = useLocale()
  const navigate = useNavigate()
  const teacher = intent === 'teacher'

  function switchMode(next: AuthMode) {
    if (intent === 'student') {
      navigate(next === 'signup' ? '/student/sign-up' : '/student/sign-in')
    } else if (intent === 'teacher') {
      navigate(next === 'signup' ? '/teacher/sign-up' : '/teacher/sign-in')
    } else {
      navigate(next === 'signup' ? '/student/sign-up' : '/sign-in')
    }
  }

  return (
    <div className="auth-screen">
      <header className="wrap row spread auth-head">
        <HomeLogo />
        <Tools />
      </header>
      <main id="main" className="auth-split">
        <section
          className={'auth-showcase' + (teacher ? ' teacher' : '')}
          aria-label={t('Role overview', 'भूमिका जानकारी')}
        >
          <div className="row spread">
            <span className="badge">
              {teacher ? <Users /> : <GraduationCap />}
              {intent === 'teacher'
                ? t('Teacher studio', 'शिक्षक स्टूडियो')
                : intent === 'student'
                  ? t('Student tutor', 'छात्र अभ्यास')
                  : t('AxiomArc workspace', 'AxiomArc कार्यक्षेत्र')}
            </span>
            <Link className="link text-sm" to="/get-started">
              {t('Switch role', 'भूमिका बदलें')}
            </Link>
          </div>
          <h2>
            {teacher
              ? t(
                  'Guide every learner without seeing private work',
                  'निजी अभ्यास देखे बिना हर छात्र का मार्गदर्शन करें',
                )
              : t(
                  'Understand where a step went wrong before seeing the answer',
                  'अंतिम उत्तर देखने से पहले समझें कि गलती किस चरण में हुई',
                )}
          </h2>
          <img
            src={steps}
            alt=""
            width="520"
            height="290"
            className="auth-showcase-art"
          />
          <ul className="auth-highlights">
            {teacher ? (
              <>
                <li>
                  <CheckCircle2 />
                  {t(
                    'Create classes with shareable join codes',
                    'साझा करने योग्य कोड के साथ कक्षाएँ बनाएँ',
                  )}
                </li>
                <li>
                  <CheckCircle2 />
                  {t(
                    'Preview drafts before publishing to students',
                    'प्रकाशित करने से पहले असाइनमेंट की जाँच करें',
                  )}
                </li>
                <li>
                  <CheckCircle2 />
                  {t(
                    'Aggregate misconception counts with privacy suppression',
                    'गोपनीयता सुरक्षा के साथ आम गलतियाँ देखें',
                  )}
                </li>
              </>
            ) : (
              <>
                <li>
                  <CheckCircle2 />
                  {t(
                    'Editable numbered steps and photo confirmation',
                    'संपादन योग्य चरण और फ़ोटो पाठ पुष्टि',
                  )}
                </li>
                <li>
                  <CheckCircle2 />
                  {t(
                    'Bilingual Socratic hints in English and हिन्दी',
                    'अंग्रेज़ी और हिन्दी में चरणबद्ध संकेत',
                  )}
                </li>
                <li>
                  <CheckCircle2 />
                  {t(
                    'Private practice separated from classroom submissions',
                    'निजी अभ्यास और कक्षा के काम अलग रहते हैं',
                  )}
                </li>
              </>
            )}
          </ul>
          <p className="role-note">
            <ShieldCheck
              style={{
                display: 'inline',
                width: '15px',
                height: '15px',
                marginRight: '6px',
                verticalAlign: 'text-bottom',
              }}
            />
            {t(
              'Your actual account role and permissions are verified by the server session.',
              'आपकी वास्तविक भूमिका और अनुमतियाँ हमेशा सर्वर सत्र द्वारा तय होती हैं।',
            )}
          </p>
        </section>

        <section className="auth-card flow">
          <div
            className="segments auth-tabs"
            role="tablist"
            aria-label={t('Authentication mode', 'प्रमाणीकरण विकल्प')}
          >
            <button
              type="button"
              id="tab-signin"
              role="tab"
              aria-selected={mode === 'signin'}
              aria-controls="auth-panel"
              onClick={() => switchMode('signin')}
            >
              {t('Sign in', 'साइन इन')}
            </button>
            <button
              type="button"
              id="tab-signup"
              role="tab"
              aria-selected={mode === 'signup'}
              aria-controls="auth-panel"
              onClick={() => switchMode('signup')}
            >
              {t('Create account', 'खाता बनाएँ')}
            </button>
          </div>

          <div
            id="auth-panel"
            role="tabpanel"
            aria-labelledby={mode === 'signin' ? 'tab-signin' : 'tab-signup'}
          >
            {mode === 'signin' ? (
              <SignInForm intent={intent} expired={expired} accept={accept} />
            ) : (
              <SignUpForm intent={intent} accept={accept} />
            )}
          </div>

          {sessionError ? (
            <Failure error={sessionError} retry={onRetrySession} />
          ) : null}

          <div className="auth-footer-links">
            <Link className="link" to="/get-started">
              <ArrowLeft
                style={{
                  display: 'inline',
                  width: '15px',
                  height: '15px',
                  marginRight: '4px',
                  verticalAlign: 'text-bottom',
                }}
              />
              {t('Role selection', 'भूमिका चुनें')}
            </Link>
            <Link className="link" to="/">
              {t('Back to home', 'होम पर लौटें')}
            </Link>
          </div>
        </section>
      </main>
    </div>
  )
}

function SignInForm({
  intent,
  expired,
  accept,
}: {
  intent: AuthIntent
  expired: boolean
  accept: (user: Account) => void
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
  const heading =
    intent === 'teacher'
      ? t('Teacher sign in', 'शिक्षक साइन इन')
      : intent === 'student'
        ? t('Student sign in', 'छात्र साइन इन')
        : t('Sign in', 'साइन इन')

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
        <h1>{heading}</h1>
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
            {(intent === 'general' || intent === 'student') && (
              <span>
                {t('Student', 'छात्र')} · <code>student@example.test</code>
              </span>
            )}
            {(intent === 'general' || intent === 'teacher') && (
              <span>
                {t('Teacher', 'शिक्षक')} · <code>teacher@example.test</code>
              </span>
            )}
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
              'Sign in with your AxiomArc account, or switch to Create account to register.',
              'अपने AxiomArc खाते से साइन इन करें, या नया खाता बनाएँ।',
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
          />
          <button
            type="button"
            className="icon"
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
      <button className="btn primary" disabled={auth.isPending}>
        {auth.isPending
          ? t('Signing in…', 'प्रतीक्षा करें…')
          : t('Sign in', 'साइन इन')}
        <ArrowRight />
      </button>
    </form>
  )
}

function SignUpForm({
  intent,
  accept,
}: {
  intent: AuthIntent
  accept: (user: Account) => void
}) {
  const { t } = useLocale()
  const [visible, setVisible] = useState(false)
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [validation, setValidation] = useState('')
  const teacher = intent === 'teacher'
  const signup = useMutation({
    mutationFn: () =>
      register(
        name.trim(),
        email.trim(),
        password,
        teacher ? 'teacher' : 'student',
      ),
    onSuccess: accept,
    gcTime: 0,
  })

  return (
    <form
      className="flow"
      noValidate
      onSubmit={(e) => {
        e.preventDefault()
        if (signup.isPending) return
        signup.reset()
        if (!name.trim()) {
          setValidation(t('Enter your full name.', 'अपना पूरा नाम लिखें।'))
          return
        }
        if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) {
          setValidation(t('Enter a valid email address.', 'सही ईमेल लिखें।'))
          return
        }
        if (password.length < 8) {
          setValidation(
            t(
              'Password must be at least 8 characters.',
              'पासवर्ड कम से कम 8 अक्षरों का होना चाहिए।',
            ),
          )
          return
        }
        if (password !== confirm) {
          setValidation(t('Passwords do not match.', 'दोनों पासवर्ड मेल नहीं खाते।'))
          return
        }
        if (fixtureMode) {
          setValidation(
            t(
              'Account creation is not connected yet.',
              'खाता बनाने की सेवा अभी जुड़ी नहीं है।',
            ),
          )
          return
        }
        setValidation('')
        signup.mutate()
      }}
    >
      <div className="auth-intro">
        <h1>
          {teacher
            ? t('Teacher account', 'शिक्षक खाता')
            : t('Create student account', 'छात्र खाता बनाएँ')}
        </h1>
        <p>
          {teacher
            ? t(
                'Create a teacher account to manage classes, assignments, and aggregate insights.',
                'कक्षाएँ, असाइनमेंट और विश्लेषण प्रबंधित करने के लिए शिक्षक खाता बनाएँ।',
              )
            : t(
                'Create a student account to save private practice and join classrooms.',
                'निजी अभ्यास सहेजने और कक्षाओं से जुड़ने के लिए छात्र खाता बनाएँ।',
              )}
        </p>
      </div>

      {fixtureMode && (
        <div className="notice warning" role="status">
          <Info />
          <span>
            {t(
              'Account creation is not connected yet. Use Sign in with an existing account when available.',
              'खाता बनाने की सेवा अभी उपलब्ध नहीं है। उपलब्ध होने पर मौजूदा खाते से साइन इन करें।',
            )}
          </span>
        </div>
      )}

      <label>
        {t('Full name', 'पूरा नाम')}
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder={t('Aarav Shah', 'आरव शाह')}
          autoComplete="name"
        />
      </label>
      <label>
        {t('Email', 'ईमेल')}
        <input
          type="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          placeholder="name@school.edu"
          autoComplete="email"
        />
      </label>
      <div>
        <label htmlFor="signup-password">{t('Password', 'पासवर्ड')}</label>
        <div className="password">
          <input
            id="signup-password"
            type={visible ? 'text' : 'password'}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete="new-password"
          />
          <button
            type="button"
            className="icon"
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
      <label>
        {t('Confirm password', 'पासवर्ड की पुष्टि करें')}
        <input
          type={visible ? 'text' : 'password'}
          value={confirm}
          onChange={(e) => setConfirm(e.target.value)}
          autoComplete="new-password"
        />
      </label>
      {validation && (
        <p role="alert" className="error">
          {validation}
        </p>
      )}
      <Failure error={signup.error} />
      {fixtureMode ? (
        <button type="submit" className="btn secondary" disabled>
          {t('Registration unavailable', 'पंजीकरण उपलब्ध नहीं है')}
        </button>
      ) : (
        <button
          type="submit"
          className="btn primary"
          disabled={signup.isPending}
        >
          {signup.isPending
            ? t('Creating account…', 'खाता बन रहा है…')
            : t('Create account', 'खाता बनाएँ')}
          <ArrowRight />
        </button>
      )}
    </form>
  )
}
