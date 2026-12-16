import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import {
  ArrowRight,
  ArrowUpRight,
  ScanLine,
  ListChecks,
  Lightbulb,
  BookOpenCheck,
  ChartNoAxesCombined,
  Users,
  ChevronDown,
  Atom,
  Menu,
  X,
} from 'lucide-react'
import steps from '../../assets/steps.svg'
import { useLocale } from '../../i18n/locale'
import { HomeLogo, Tools } from '../../components/shared/Tools'
import './landing.css'

export function Landing() {
  const { t } = useLocale()
  const [teachers, setTeachers] = useState(false)
  const [menu, setMenu] = useState(false)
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
          <Link className="btn primary" to="/sign-in">
            {t('Sign in', 'साइन इन')}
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
          </nav>
        )}
      </header>
      <main id="main">
        <section className="hero wrap">
          <div className="pitch">
            <div className="subject row">
              <Atom />
              {t('Maths & Physics', 'गणित और भौतिकी')}
            </div>
            <h1>
              {t('Understand', 'समझें')}
              <br />
              <em>{t('every step.', 'हर कदम।')}</em>
            </h1>
            <p>
              {t(
                'Find the first mistake in your working and learn how to fix it with guided hints in English or Hindi.',
                'अपने हल में पहली गलती पहचानें और हिन्दी या अंग्रेज़ी में संकेतों की मदद से उसे सुधारना सीखें।',
              )}
            </p>
            <div className="row actions">
              <Link className="btn primary" to="/practice">
                {t('Start learning', 'सीखना शुरू करें')}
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
          </div>
          <div className="hero-art" aria-hidden="true">
            <img src={steps} width="520" height="290" alt="" />
            <i>y = x² + 3x</i>
            <i>F = ma</i>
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
        <div className="row">
          {nav}
          <Link to="/sign-in">{t('Sign in', 'साइन इन')}</Link>
        </div>
      </footer>
    </div>
  )
}
