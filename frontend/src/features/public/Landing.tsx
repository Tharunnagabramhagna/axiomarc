import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import {
  ArrowRight,
  ArrowUpRight,
  Atom,
  BookOpenCheck,
  ChartNoAxesCombined,
  CheckCircle2,
  ChevronDown,
  CircleAlert,
  Lightbulb,
  ListChecks,
  Menu,
  ScanLine,
  ShieldCheck,
  Sparkles,
  Users,
  X,
} from 'lucide-react'
import steps from '../../assets/steps.svg'
import { useLocale } from '../../i18n/locale'
import { HomeLogo, Tools } from '../../components/shared/Tools'
import './landing.css'

export function Landing() {
  const { t, lang } = useLocale()
  const [teachers, setTeachers] = useState(false)
  const [menu, setMenu] = useState(false)
  const [demoCase, setDemoCase] = useState<'quadratic' | 'linear'>('quadratic')
  const [demoHintStep, setDemoHintStep] = useState<1 | 2>(1)

  const audience = [
    t('For students', 'छात्रों के लिए'),
    t('For teachers', 'शिक्षकों के लिए'),
  ]
  const content = teachers
    ? [
        {
          icon: Users,
          title: t('Bring your class together', 'अपनी कक्षा जोड़ें'),
          body: t(
            'Share a class code so students can join your classroom.',
            'छात्रों को कक्षा में जोड़ने के लिए कोड साझा करें।',
          ),
        },
        {
          icon: BookOpenCheck,
          title: t('Set an assignment', 'असाइनमेंट बनाएँ'),
          body: t(
            'Write questions, review your draft and publish when it’s ready.',
            'प्रश्न लिखें, जाँचें और तैयार होने पर प्रकाशित करें।',
          ),
        },
        {
          icon: ChartNoAxesCombined,
          title: t('Plan your next lesson', 'अगले पाठ की योजना बनाएँ'),
          body: t(
            'See common misconceptions across the class while private practice stays private.',
            'कक्षा की आम गलतियाँ समझें। निजी अभ्यास निजी ही रहता है।',
          ),
        },
      ]
    : [
        {
          icon: ScanLine,
          title: t('Share a problem', 'प्रश्न दें'),
          body: t(
            'Type a question or upload a photo. Review the text before you begin.',
            'प्रश्न लिखें या फ़ोटो अपलोड करें। शुरू करने से पहले पाठ जाँचें।',
          ),
        },
        {
          icon: ListChecks,
          title: t('Show your steps', 'अपने चरण लिखें'),
          body: t(
            'Work through it line by line. Check where your reasoning first went off track.',
            'एक-एक पंक्ति लिखें और देखें कि पहली गलती कहाँ हुई।',
          ),
        },
        {
          icon: Lightbulb,
          title: t('Learn from a hint', 'संकेत से सीखें'),
          body: t(
            'Use a guiding question to rethink the step, then try your correction.',
            'संकेत की मदद से चरण पर दोबारा सोचें और उसे सुधारें।',
          ),
        },
      ]

  const preview =
    demoCase === 'quadratic'
      ? {
          title: t('Class 10 Quadratic', 'कक्षा 10 द्विघात'),
          problem: 'x² − 5x + 6 = 0',
          lines: [
            'x² − 5x + 6 = 0',
            'x² − 2x − 3x + 6 = 0',
            'x(x − 2) − 3(x + 2) = 0',
          ],
          wrongLine: 3,
          reason: t(
            'The second bracket changes the sign of the constant term.',
            'दूसरे कोष्ठक से स्थिर पद का चिह्न बदल गया।',
          ),
          hints: [
            t(
              'What happens when you distribute −3?',
              '−3 से गुणा करने पर क्या मिलेगा?',
            ),
            t(
              'Which sign inside the bracket gives a constant of +6?',
              'किस चिह्न से स्थिर पद +6 होगा?',
            ),
          ],
        }
      : {
          title: t('Linear Equation', 'रैखिक समीकरण'),
          problem: '2x + 3 = 11',
          lines: ['2x + 3 = 11', '2x = 14'],
          wrongLine: 2,
          reason: t(
            'Adding 3 does not cancel the +3 on the left.',
            '3 जोड़ने से बाईं ओर का +3 नहीं हटता।',
          ),
          hints: [
            t(
              'What should you subtract from both sides?',
              'दोनों तरफ़ से क्या घटाएँगे?',
            ),
            t(
              'Rewrite the right side as 11 minus 3.',
              '11 में से 3 घटाकर दाईं ओर फिर लिखें।',
            ),
          ],
        }

  const intro = t('How it works', 'यह कैसे काम करता है')
  function select(value: boolean) {
    setTeachers(value)
    setMenu(false)
  }
  useEffect(() => {
    if (!menu) return
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === 'Escape') setMenu(false)
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [menu])

  const nav = (
    <>
      {audience.map((name, index) => (
        <a href="#how" key={index} onClick={() => select(index === 1)}>
          {name}
        </a>
      ))}
      <a href="#preview" onClick={() => setMenu(false)}>
        {t('Product preview', 'उत्पाद पूर्वावलोकन')}
      </a>
    </>
  )
  return (
    <div className="public">
      <header className="wrap row spread">
        <HomeLogo />
        <nav className="public-nav row" aria-label={t('Main', 'मुख्य')}>
          {nav}
        </nav>
        <div className="row header-actions">
          <Tools />
          <Link className="btn secondary nav-signin" to="/sign-in">
            {t('Sign in', 'साइन इन')}
          </Link>
          <Link className="btn primary" to="/get-started">
            {t('Get started', 'शुरू करें')}
            <ArrowUpRight />
          </Link>
          <button
            type="button"
            className="icon hamburger"
            aria-label={t('Menu', 'मेन्यू')}
            aria-expanded={menu}
            onClick={() => setMenu(!menu)}
          >
            {menu ? <X /> : <Menu />}
          </button>
        </div>
        {menu && (
          <nav
            className="drop-nav panel"
            aria-label={t('Mobile menu', 'मोबाइल मेन्यू')}
          >
            {nav}
            <Link to="/sign-in" onClick={() => setMenu(false)}>
              {t('Sign in', 'साइन इन')}
            </Link>
          </nav>
        )}
      </header>

      <main id="main">
        <section className="hero wrap">
          <div className="pitch">
            <div className="subject row">
              <Atom />
              <span>
                {t(
                  'Maths & Physics · English & हिन्दी',
                  'गणित और भौतिकी · अंग्रेज़ी और हिन्दी',
                )}
              </span>
            </div>
            <h1>
              {t('Understand', 'समझें')}
              <br />
              <em>{t('every step.', 'हर कदम।')}</em>
            </h1>
            <p>
              {t(
                'Find the first mistake in your working and learn how to fix it with guided Socratic hints — without handing out the final answer.',
                'अपने हल में पहली गलती पहचानें और बिना अंतिम उत्तर पाए हिन्दी या अंग्रेज़ी में संकेतों की मदद से उसे सुधारना सीखें।',
              )}
            </p>
            <div className="row actions">
              <Link className="btn primary" to="/get-started">
                {t('Get started', 'शुरू करें')}
                <ArrowRight />
              </Link>
              <a
                className="btn secondary"
                href="#how"
                onClick={() => select(false)}
              >
                {intro}
                <ChevronDown />
              </a>
            </div>
            <div className="hero-pillars row wrap-actions">
              <span>
                <CheckCircle2 />
                {t('First-wrong-step check', 'पहली गलती की पहचान')}
              </span>
              <span>
                <Lightbulb />
                {t('Socratic hint ladder', 'चरणबद्ध संकेत')}
              </span>
              <span>
                <ShieldCheck />
                {t('Private practice stays private', 'निजी अभ्यास निजी रहता है')}
              </span>
            </div>
          </div>
          <div className="hero-art" aria-hidden="true">
            <img src={steps} width="520" height="290" alt="" />
            <i>y = x² + 3x</i>
            <i>F = ma</i>
          </div>
        </section>

        <section className="preview-band" id="preview">
          <div className="wrap preview-grid">
            <article className="panel preview-card flow">
              <div className="row spread wrap-actions">
                <div className="row" style={{ gap: '8px' }}>
                  <span className="badge">
                    <Sparkles />
                    {t('Illustrative example', 'उदाहरण पूर्वावलोकन')}
                  </span>
                </div>
                <div className="segments preview-switch">
                  <button
                    type="button"
                    aria-pressed={demoCase === 'quadratic'}
                    onClick={() => {
                      setDemoCase('quadratic')
                      setDemoHintStep(1)
                    }}
                  >
                    {t('Quadratic', 'द्विघात')}
                  </button>
                  <button
                    type="button"
                    aria-pressed={demoCase === 'linear'}
                    onClick={() => {
                      setDemoCase('linear')
                      setDemoHintStep(1)
                    }}
                  >
                    {t('Linear', 'रैखिक')}
                  </button>
                </div>
              </div>
              <div className="preview-problem">
                <span className="preview-caption">{preview.title}</span>
                <strong className="math">{preview.problem}</strong>
              </div>
              <ol className="preview-lines">
                {preview.lines.map((line, idx) => {
                  const isWrong = idx + 1 === preview.wrongLine
                  return (
                    <li key={idx} className={isWrong ? 'is-wrong' : ''}>
                      <div className="row">
                        <span className="preview-num">{idx + 1}</span>
                        <span className="math">{line}</span>
                      </div>
                      {isWrong && (
                        <div className="preview-hint">
                          <div className="preview-hint-title row">
                            <CircleAlert />
                            <span>
                              {t('Revisit line ', 'पंक्ति जाँचें ')}
                              {preview.wrongLine} ·{' '}
                              {t('Sign error', 'चिह्न की गलती')}
                            </span>
                          </div>
                          <p>{preview.reason}</p>
                          <div className="preview-socratic row">
                            <Lightbulb />
                            <span>{preview.hints[demoHintStep - 1]}</span>
                          </div>
                        </div>
                      )}
                    </li>
                  )
                })}
              </ol>
              <div className="row spread wrap-actions">
                <button
                  type="button"
                  className="btn secondary"
                  onClick={() => setDemoHintStep(demoHintStep === 1 ? 2 : 1)}
                >
                  <Lightbulb />
                  {demoHintStep === 1
                    ? t('Preview next hint', 'अगला संकेत देखें')
                    : t('Show first hint', 'पहला संकेत देखें')}
                </button>
                <span className="preview-lock">
                  {t(
                    'Answer locked until verified attempts or hint ladder',
                    'सफल प्रयास या संकेत श्रृंखला तक उत्तर बंद',
                  )}
                </span>
              </div>
            </article>

            <div className="preview-side flow">
              <article className="panel flow">
                <span className="badge">
                  <ChartNoAxesCombined />
                  {t('Teacher insights preview', 'शिक्षक विश्लेषण पूर्वावलोकन')}
                </span>
                <h2>
                  {t(
                    'See where the class gets stuck',
                    'जानें कि कक्षा कहाँ अटकती है',
                  )}
                </h2>
                <p>
                  {t(
                    'AxiomArc clusters classroom assignment mistakes into misconception categories with small-group privacy suppression.',
                    'AxiomArc कक्षा के असाइनमेंट की गलतियों को श्रेणियों में दिखाता है और छोटे समूहों की गोपनीयता सुरक्षित रखता है।',
                  )}
                </p>
                <div
                  className="mini-bars"
                  aria-label={t(
                    'Sample misconception counts',
                    'नमूना गलती संख्या',
                  )}
                >
                  <div className="mini-bar-row">
                    <div className="row spread">
                      <span>{t('Sign error', 'चिह्न की गलती')}</span>
                      <strong>12</strong>
                    </div>
                    <div className="mini-track">
                      <span style={{ width: '100%' }} />
                    </div>
                  </div>
                  <div className="mini-bar-row">
                    <div className="row spread">
                      <span>{t('Distribution', 'वितरण नियम')}</span>
                      <strong>7</strong>
                    </div>
                    <div className="mini-track">
                      <span style={{ width: '58%' }} />
                    </div>
                  </div>
                  <div className="mini-bar-row">
                    <div className="row spread">
                      <span>{t('Unit conversion', 'इकाई परिवर्तन')}</span>
                      <span className="mini-suppressed">
                        {t('Suppressed', 'गोपनीय')}
                      </span>
                    </div>
                  </div>
                </div>
              </article>

              <article className="panel pathway-box flow">
                <h3>
                  {t(
                    lang === 'hi'
                      ? 'हिन्दी और अंग्रेज़ी में समान रूप से उपलब्ध'
                      : 'Built equally for English & हिन्दी',
                    'अंग्रेज़ी और हिन्दी दोनों में समान अनुभव',
                  )}
                </h3>
                <p>
                  {t(
                    'Switch language anytime without losing your saved working or current step.',
                    'अपना हल या प्रगति खोए बिना कभी भी भाषा बदलें।',
                  )}
                </p>
                <div className="row wrap-actions">
                  <Link className="btn primary" to="/get-started">
                    {t('Choose your pathway', 'अपना मार्ग चुनें')}
                    <ArrowRight />
                  </Link>
                  <Link className="btn secondary" to="/practice">
                    {t('Try tutor', 'अभ्यास खोलें')}
                  </Link>
                </div>
              </article>
            </div>
          </div>
        </section>

        <section className="how" id="how">
          <div className="wrap">
            <div className="row spread">
              <h2>{intro}</h2>
              <div className="segments">
                {audience.map((label, i) => (
                  <button
                    type="button"
                    key={i}
                    aria-pressed={teachers === (i === 1)}
                    onClick={() => select(i === 1)}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>
            <ol className="steps-grid">
              {content.map(({ icon: Icon, title, body }, i) => (
                <li key={i}>
                  <div className="row">
                    <span className="tile">
                      <Icon />
                    </span>
                    <span className="rule" />
                    <span className="count">0{i + 1}</span>
                  </div>
                  <h3>{title}</h3>
                  <p>{body}</p>
                </li>
              ))}
            </ol>
          </div>
        </section>
      </main>
      <footer className="row spread wrap">
        <HomeLogo />
        <div className="row wrap-actions">
          {nav}
          <Link to="/get-started">{t('Get started', 'शुरू करें')}</Link>
          <Link to="/sign-in">{t('Sign in', 'साइन इन')}</Link>
        </div>
      </footer>
    </div>
  )
}
