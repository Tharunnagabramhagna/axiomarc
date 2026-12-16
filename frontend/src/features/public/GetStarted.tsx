import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import {
  ArrowLeft,
  ArrowRight,
  BookOpenCheck,
  CheckCircle2,
  GraduationCap,
  Lightbulb,
  RotateCcw,
  ShieldCheck,
  Users,
} from 'lucide-react'
import { useLocale } from '../../i18n/locale'
import { BrandLogo } from '../../components/shared/BrandLogo'
import { HomeLogo, Tools } from '../../components/shared/Tools'
import './onboarding.css'

const INTRO_KEY = 'axiomarc.introSeen'

function shouldSkipIntro() {
  try {
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      return true
    }
    return sessionStorage.getItem(INTRO_KEY) === '1'
  } catch {
    return false
  }
}

function markIntroSeen() {
  try {
    sessionStorage.setItem(INTRO_KEY, '1')
  } catch {
    /* Storage may be disabled. */
  }
}

export default function GetStarted() {
  const { t } = useLocale()
  const [stage, setStage] = useState<'intro' | 'choose'>(() =>
    shouldSkipIntro() ? 'choose' : 'intro',
  )

  useEffect(() => {
    if (stage !== 'intro') return
    const timer = window.setTimeout(() => {
      markIntroSeen()
      setStage('choose')
    }, 2600)
    return () => window.clearTimeout(timer)
  }, [stage])

  function skip() {
    markIntroSeen()
    setStage('choose')
  }

  function replay() {
    setStage('intro')
  }

  return (
    <div className="onboarding-shell">
      <header className="onboarding-head">
        <HomeLogo />
        <Tools />
      </header>

      <main className="onboarding-main" id="main">
        {stage === 'intro' ? (
          <section
            className="intro-stage"
            aria-label={t('AxiomArc introduction', 'AxiomArc परिचय')}
          >
            <div className="intro-top">
              <div className="intro-mark">
                <BrandLogo variant="mark" alt="" />
                <span>AxiomArc</span>
              </div>
              <button type="button" className="btn secondary" onClick={skip}>
                {t('Skip intro', 'परिचय छोड़ें')}
              </button>
            </div>

            <div className="intro-visual">
              <div className="intro-scene">
                <svg
                  viewBox="0 0 180 140"
                  className="intro-svg"
                  aria-hidden="true"
                >
                  <defs>
                    <linearGradient
                      id="introArcGrad"
                      x1="0%"
                      y1="100%"
                      x2="100%"
                      y2="0%"
                    >
                      <stop offset="0%" stopColor="var(--brand)" />
                      <stop offset="100%" stopColor="var(--accent)" />
                    </linearGradient>
                  </defs>
                  <rect
                    x="18"
                    y="96"
                    width="38"
                    height="26"
                    rx="7"
                    fill="var(--accent-soft)"
                    stroke="var(--accent)"
                    strokeWidth="1.5"
                    className="intro-step intro-step-1"
                  />
                  <rect
                    x="68"
                    y="70"
                    width="38"
                    height="52"
                    rx="7"
                    fill="var(--accent-soft)"
                    stroke="var(--accent)"
                    strokeWidth="1.5"
                    className="intro-step intro-step-2"
                  />
                  <rect
                    x="118"
                    y="44"
                    width="38"
                    height="78"
                    rx="7"
                    fill="var(--brand)"
                    fillOpacity="0.22"
                    stroke="var(--accent)"
                    strokeWidth="1.5"
                    className="intro-step intro-step-3"
                  />
                  <path
                    d="M16 100 Q 74 28 158 26"
                    fill="none"
                    stroke="url(#introArcGrad)"
                    strokeWidth="3.2"
                    strokeLinecap="round"
                    className="intro-arc"
                  />
                  <circle
                    cx="158"
                    cy="26"
                    r="5"
                    fill="var(--accent)"
                    className="intro-dot"
                  />
                </svg>
                <div className="intro-problem-pill">
                  <span className="math">x² − 5x + 6 = 0</span>
                </div>
              </div>

              <div className="intro-lines">
                <div className="intro-line intro-line-1">
                  <span className="intro-line-num">1</span>
                  <span className="math">x² − 5x + 6 = 0</span>
                </div>
                <div className="intro-line intro-line-2">
                  <span className="intro-line-num">2</span>
                  <span className="math">x² − 2x − 3x + 6 = 0</span>
                </div>
                <div className="intro-line intro-line-3">
                  <span className="intro-line-num">3</span>
                  <span className="math">x(x − 2) − 3(x + 2) = 0</span>
                </div>
              </div>
            </div>

            <div className="intro-hint-pill">
              <Lightbulb />
              <span>
                {t(
                  'Line 3 · What happens when you distribute −3?',
                  'पंक्ति 3 · −3 से गुणा करने पर क्या मिलेगा?',
                )}
              </span>
            </div>
          </section>
        ) : (
          <section className="role-wrap">
            <div className="role-head">
              <div className="role-head-copy">
                <span className="page-header-eyebrow">
                  {t('Get started', 'शुरू करें')}
                </span>
                <h1>
                  {t(
                    'How will you use AxiomArc?',
                    'आप AxiomArc का उपयोग कैसे करेंगे?',
                  )}
                </h1>
                <p>
                  {t(
                    'Choose a pathway to sign in or explore account setup.',
                    'साइन इन या खाते के विकल्प देखने के लिए अपना मार्ग चुनें।',
                  )}
                </p>
              </div>
              <div className="row wrap-actions">
                <button type="button" className="btn ghost" onClick={replay}>
                  <RotateCcw />
                  {t('Replay intro', 'परिचय फिर देखें')}
                </button>
                <Link className="btn secondary" to="/">
                  <ArrowLeft />
                  {t('Back to home', 'होम पर लौटें')}
                </Link>
              </div>
            </div>

            <div className="role-grid">
              <article className="role-card role-card-student">
                <div className="flow">
                  <div className="row spread">
                    <span className="role-icon" aria-hidden="true">
                      <GraduationCap />
                    </span>
                    <span className="badge">
                      {t('Student pathway', 'छात्र मार्ग')}
                    </span>
                  </div>
                  <div className="flow" style={{ gap: '8px' }}>
                    <h2>{t('Continue as Student', 'छात्र के रूप में जारी रखें')}</h2>
                    <p>
                      {t(
                        'Work through problems line by line with guided Socratic hints instead of copied answers.',
                        'नकल किए गए उत्तरों के बजाय चरणबद्ध संकेतों के साथ समस्याएँ हल करें।',
                      )}
                    </p>
                  </div>
                  <ul className="role-list">
                    <li>
                      <CheckCircle2 />
                      {t(
                        'Learn step by step in English or हिन्दी',
                        'अंग्रेज़ी या हिन्दी में चरणबद्ध सीखें',
                      )}
                    </li>
                    <li>
                      <CheckCircle2 />
                      {t(
                        'Upload or photograph mathematical problems',
                        'फ़ोटो लें या समस्या लिखें',
                      )}
                    </li>
                    <li>
                      <CheckCircle2 />
                      {t(
                        'Join classes and resume saved working',
                        'कक्षाओं से जुड़ें और काम जारी रखें',
                      )}
                    </li>
                  </ul>
                </div>
                <div className="row wrap-actions">
                  <Link className="btn primary" to="/student/sign-in">
                    {t('Continue as Student', 'छात्र के रूप में साइन इन')}
                    <ArrowRight />
                  </Link>
                  <Link className="btn secondary" to="/student/sign-up">
                    {t('Create account', 'खाता बनाएँ')}
                  </Link>
                </div>
              </article>

              <article className="role-card role-card-teacher">
                <div className="flow">
                  <div className="row spread">
                    <span className="role-icon" aria-hidden="true">
                      <Users />
                    </span>
                    <span className="badge">
                      {t('Teacher pathway', 'शिक्षक मार्ग')}
                    </span>
                  </div>
                  <div className="flow" style={{ gap: '8px' }}>
                    <h2>{t('Continue as Teacher', 'शिक्षक के रूप में जारी रखें')}</h2>
                    <p>
                      {t(
                        'Create classrooms, publish assignments, and spot class-wide misconceptions without exposing private practice.',
                        'कक्षाएँ बनाएँ, असाइनमेंट प्रकाशित करें, और निजी अभ्यास देखे बिना आम गलतियाँ समझें।',
                      )}
                    </p>
                  </div>
                  <ul className="role-list">
                    <li>
                      <BookOpenCheck />
                      {t(
                        'Create classes and share join codes',
                        'कक्षाएँ बनाएँ और कोड साझा करें',
                      )}
                    </li>
                    <li>
                      <BookOpenCheck />
                      {t(
                        'Draft, preview, and publish assignments',
                        'असाइनमेंट का मसौदा, पूर्वावलोकन और प्रकाशन',
                      )}
                    </li>
                    <li>
                      <BookOpenCheck />
                      {t(
                        'Monitor aggregate misconception counts',
                        'कक्षा की आम गलतियों का विश्लेषण देखें',
                      )}
                    </li>
                  </ul>
                </div>
                <div className="row wrap-actions">
                  <Link className="btn primary" to="/teacher/sign-in">
                    {t('Continue as Teacher', 'शिक्षक के रूप में साइन इन')}
                    <ArrowRight />
                  </Link>
                  <Link className="btn secondary" to="/teacher/sign-up">
                    {t('Teacher account', 'शिक्षक खाता')}
                  </Link>
                </div>
              </article>
            </div>

            <div className="notice">
              <ShieldCheck />
              <span className="role-note">
                {t(
                  'Role selection sets navigation intent only. Your actual student or teacher permissions are always verified by the server session.',
                  'यहाँ भूमिका चुनना केवल मार्ग तय करता है। आपके वास्तविक अधिकार हमेशा सर्वर सत्र द्वारा तय होते हैं।',
                )}
              </span>
            </div>
          </section>
        )}
      </main>
    </div>
  )
}
