import { useEffect, useRef, useState, type ReactNode } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, NavLink, useLocation } from 'react-router'
import {
  Activity,
  BookOpen,
  BrainCircuit,
  ChartColumn,
  GraduationCap,
  History,
  LayoutGrid,
  LogOut,
  Menu,
  PanelLeftClose,
  PanelLeftOpen,
  PenLine,
  Plus,
  Search,
  Settings,
  Sparkles,
  UserRound,
  Users,
  X,
} from 'lucide-react'
import { useLocale } from '../../i18n/locale'
import type { Account, Language } from '../../services/api/session'
import { study } from '../../services/api/study'
import { classroomApi } from '../../services/api/classroom'
import { ArcCommand } from '../../features/premium/ArcCommand'
import { BrandLogo } from './BrandLogo'
import { Tools } from './Tools'
import './shell.css'

const SIDEBAR_KEY = 'axiomarc.sidebar'

function readSidebarPref(): boolean {
  try {
    return localStorage.getItem(SIDEBAR_KEY) === 'collapsed'
  } catch {
    return false
  }
}

export function Shell({
  account,
  title,
  signingOut,
  onSignOut,
  onLanguageChange,
  layout = 'default',
  children,
}: {
  account: Account
  title: string
  signingOut: boolean
  onSignOut: () => void
  onLanguageChange?: ((next: Language) => void) | undefined
  layout?: 'default' | 'conversation'
  children: ReactNode
}) {
  const { t, dark } = useLocale()
  const location = useLocation()
  const activeResume = new URLSearchParams(location.search).get('resume')
  const [collapsed, setCollapsed] = useState(readSidebarPref)
  const [mobileOpen, setMobileOpen] = useState(false)
  const [cmdOpen, setCmdOpen] = useState(false)
  const drawerRef = useRef<HTMLElement>(null)
  const openerRef = useRef<HTMLButtonElement>(null)
  const student = account.role === 'student'

  const privateHistory = useQuery({
    queryKey: ['history', false],
    queryFn: ({ signal }) => study.history(false, signal),
  })
  const classHistory = useQuery({
    queryKey: ['history', true],
    queryFn: ({ signal }) => study.history(true, signal),
    enabled: student,
  })
  const schoolData = useQuery({
    queryKey: ['school', 'teacher'],
    queryFn: ({ signal }) => classroomApi.list(signal),
    enabled: !student,
  })

  useEffect(() => {
    document.documentElement.classList.add('workspace-locked')
    return () => {
      document.documentElement.classList.remove('workspace-locked')
    }
  }, [])

  useEffect(() => {
    try {
      localStorage.setItem(SIDEBAR_KEY, collapsed ? 'collapsed' : 'expanded')
    } catch {
      /* Storage may be disabled. */
    }
  }, [collapsed])

  useEffect(() => {
    if (!mobileOpen) return
    const prevOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    drawerRef.current?.focus()
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === 'Escape') {
        setMobileOpen(false)
        openerRef.current?.focus()
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => {
      document.body.style.overflow = prevOverflow
      window.removeEventListener('keydown', onKeyDown)
    }
  }, [mobileOpen])

  const links = student
    ? [
        { to: '/student', icon: LayoutGrid, label: t('Overview', 'होम') },
        { to: '/practice', icon: PenLine, label: t('Practice', 'अभ्यास') },
        {
          to: '/learning-dna',
          icon: BrainCircuit,
          label: t('Learning DNA', 'लर्निंग DNA'),
        },
        {
          to: '/education',
          icon: GraduationCap,
          label: t('Education', 'शिक्षा'),
        },
        {
          to: '/premium',
          icon: Sparkles,
          label: t('Suite', 'सुइट'),
        },
        { to: '/classes', icon: Users, label: t('Classes', 'कक्षाएँ') },
        { to: '/history', icon: History, label: t('History', 'इतिहास') },
        { to: '/profile', icon: Settings, label: t('Settings', 'सेटिंग्स') },
      ]
    : [
        { to: '/teacher', icon: LayoutGrid, label: t('Overview', 'होम') },
        { to: '/tutor', icon: Sparkles, label: t('AI Tutor', 'AI ट्यूटर') },
        {
          to: '/learning-dna',
          icon: BrainCircuit,
          label: t('Learning DNA', 'लर्निंग DNA'),
        },
        {
          to: '/education',
          icon: GraduationCap,
          label: t('Education', 'शिक्षा'),
        },
        {
          to: '/premium',
          icon: Sparkles,
          label: t('Suite', 'सुइट'),
        },
        {
          to: '/teacher/analytics',
          icon: Activity,
          label: t('My Analytics', 'मेरा विश्लेषण'),
        },
        { to: '/classes', icon: Users, label: t('Classes', 'कक्षाएँ') },
        {
          to: '/assignments',
          icon: BookOpen,
          label: t('Assignments', 'असाइनमेंट'),
        },
        { to: '/insights', icon: ChartColumn, label: t('Insights', 'विश्लेषण') },
        { to: '/profile', icon: Settings, label: t('Settings', 'सेटिंग्स') },
      ]

  const recentPrivate = (privateHistory.data ?? []).slice(0, 5)
  const recentAssigned = (classHistory.data ?? []).slice(0, 5)
  const teacherRooms = (schoolData.data?.rooms ?? []).slice(0, 5)

  function renderNavBody(isMobile: boolean) {
    const showExpanded = isMobile || !collapsed
    const closeMobile = () => {
      if (isMobile) setMobileOpen(false)
    }
    return (
      <>
        {student ? (
          <Link
            to="/practice"
            className="btn primary sidebar-cta"
            onClick={closeMobile}
            aria-label={
              !showExpanded ? t('New practice', 'नया अभ्यास') : undefined
            }
            data-tip={
              !showExpanded ? t('New practice', 'नया अभ्यास') : undefined
            }
          >
            <Plus />
            {showExpanded && <span>{t('New practice', 'नया अभ्यास')}</span>}
          </Link>
        ) : (
          <Link
            to="/assignments"
            className="btn primary sidebar-cta"
            onClick={closeMobile}
            aria-label={!showExpanded ? t('Assignments', 'असाइनमेंट') : undefined}
            data-tip={!showExpanded ? t('Assignments', 'असाइनमेंट') : undefined}
          >
            <BookOpen />
            {showExpanded && <span>{t('Assignments', 'असाइनमेंट')}</span>}
          </Link>
        )}

        <div className="sidebar-scroll">
          <nav className="sidebar-nav" aria-label={t('Workspace', 'कार्यक्षेत्र')}>
            {links.map(({ to, icon: Icon, label }) => (
              <NavLink
                key={to}
                to={to}
                onClick={closeMobile}
                className={({ isActive }) =>
                  'sidebar-link' +
                  (isActive ||
                  (to === '/practice' && location.pathname === '/tutor')
                    ? ' active'
                    : '')
                }
                aria-label={!showExpanded ? label : undefined}
                data-tip={!showExpanded ? label : undefined}
              >
                <Icon />
                {showExpanded && <span>{label}</span>}
              </NavLink>
            ))}
          </nav>

          {showExpanded && student && recentPrivate.length > 0 && (
            <div className="sidebar-group">
              <span className="sidebar-label">
                {t('Recent practice', 'हाल का अभ्यास')}
              </span>
              {recentPrivate.map((row) => {
                const isCurrent = activeResume === row.id
                return (
                  <Link
                    key={row.id}
                    to={'/practice?resume=' + encodeURIComponent(row.id)}
                    onClick={closeMobile}
                    aria-current={isCurrent ? 'page' : undefined}
                    className={'sidebar-recent' + (isCurrent ? ' active' : '')}
                  >
                    <span className="sidebar-recent-title">{row.problem}</span>
                    <span className="sidebar-recent-meta">
                      {isCurrent ? t('Open', 'खुला') : t('Resume', 'खोलें')}
                    </span>
                  </Link>
                )
              })}
            </div>
          )}

          {showExpanded && student && recentAssigned.length > 0 && (
            <div className="sidebar-group">
              <span className="sidebar-label">
                {t('Class assignments', 'कक्षा असाइनमेंट')}
              </span>
              {recentAssigned.map((row) => {
                const isCurrent = activeResume === row.id
                return (
                  <Link
                    key={row.id}
                    to={'/practice?resume=' + encodeURIComponent(row.id)}
                    onClick={closeMobile}
                    aria-current={isCurrent ? 'page' : undefined}
                    className={'sidebar-recent' + (isCurrent ? ' active' : '')}
                  >
                    <span className="sidebar-recent-title">{row.problem}</span>
                    <span className="sidebar-recent-meta">
                      {row.submitted ? t('Done', 'जमा') : t('Saved', 'सहेजा')}
                    </span>
                  </Link>
                )
              })}
            </div>
          )}

          {showExpanded && !student && recentPrivate.length > 0 && (
            <div className="sidebar-group">
              <span className="sidebar-label">
                {t('Personal AI Tutor', 'निजी AI ट्यूटर')}
              </span>
              {recentPrivate.map((row) => {
                const isCurrent = activeResume === row.id
                return (
                  <Link
                    key={row.id}
                    to={'/tutor?resume=' + encodeURIComponent(row.id)}
                    onClick={closeMobile}
                    aria-current={isCurrent ? 'page' : undefined}
                    className={'sidebar-recent' + (isCurrent ? ' active' : '')}
                  >
                    <span className="sidebar-recent-title">{row.problem}</span>
                    <span className="sidebar-recent-meta">
                      {isCurrent ? t('Open', 'खुला') : t('Resume', 'खोलें')}
                    </span>
                  </Link>
                )
              })}
            </div>
          )}

          {showExpanded && !student && teacherRooms.length > 0 && (
            <div className="sidebar-group">
              <span className="sidebar-label">{t('Classes', 'कक्षाएँ')}</span>
              {teacherRooms.map((room) => (
                <Link
                  key={room.id}
                  to={'/classes?room=' + encodeURIComponent(room.id)}
                  onClick={closeMobile}
                  className="sidebar-recent"
                >
                  <span className="row" style={{ gap: '8px', minWidth: 0 }}>
                    <GraduationCap />
                    <span className="sidebar-recent-title">{room.name}</span>
                  </span>
                </Link>
              ))}
            </div>
          )}
        </div>

        <div className="sidebar-foot">
          <NavLink
            to="/profile"
            onClick={closeMobile}
            className={({ isActive }) =>
              'sidebar-user' + (isActive ? ' active' : '')
            }
            aria-label={
              !showExpanded
                ? t('Profile & settings', 'प्रोफ़ाइल और सेटिंग्स')
                : undefined
            }
            data-tip={
              !showExpanded
                ? t('Profile & settings', 'प्रोफ़ाइल और सेटिंग्स')
                : undefined
            }
          >
            <span className="user-avatar" aria-hidden="true">
              {account.avatarUrl ? (
                <img
                  src={account.avatarUrl}
                  alt=""
                  className="user-avatar-img"
                />
              ) : (
                <UserRound />
              )}
            </span>
            {showExpanded && (
              <span className="sidebar-user-meta">
                <strong>{account.name}</strong>
                <span>
                  {student ? t('Student', 'छात्र') : t('Teacher', 'शिक्षक')}
                </span>
              </span>
            )}
          </NavLink>
          <button
            type="button"
            className="sidebar-signout"
            disabled={signingOut}
            onClick={() => {
              closeMobile()
              onSignOut()
            }}
            aria-label={!showExpanded ? t('Sign out', 'साइन आउट') : undefined}
            data-tip={!showExpanded ? t('Sign out', 'साइन आउट') : undefined}
          >
            <LogOut />
            {showExpanded && <span>{t('Sign out', 'साइन आउट')}</span>}
          </button>
        </div>
      </>
    )
  }

  return (
    <div className={'app-shell workspace' + (collapsed ? ' collapsed' : '')}>
      <aside className="app-sidebar" aria-label={t('Sidebar', 'साइडबार')}>
        <div className="sidebar-head">
          <Link to="/" className="sidebar-brand" aria-label="AxiomArc">
            <BrandLogo
              variant={collapsed ? 'mark' : 'full'}
              appearance={dark ? 'dark' : 'light'}
            />
          </Link>
          <button
            type="button"
            className="icon ghost"
            aria-expanded={!collapsed}
            aria-label={
              collapsed
                ? t('Expand sidebar', 'साइडबार खोलें')
                : t('Collapse sidebar', 'साइडबार छोटा करें')
            }
            data-tip={
              collapsed ? t('Expand sidebar', 'साइडबार खोलें') : undefined
            }
            onClick={() => setCollapsed((c) => !c)}
          >
            {collapsed ? <PanelLeftOpen /> : <PanelLeftClose />}
          </button>
        </div>
        {renderNavBody(false)}
      </aside>

      <div className="app-body">
        <header className="app-topbar">
          <div className="topbar-left">
            <button
              ref={openerRef}
              type="button"
              className="icon ghost topbar-mobile-btn"
              aria-expanded={mobileOpen}
              aria-label={t('Open navigation', 'नेविगेशन खोलें')}
              onClick={() => setMobileOpen(true)}
            >
              <Menu />
            </button>
            <span className="topbar-title">{title}</span>
            <span className="topbar-role" aria-hidden="true">
              · {student ? t('Student', 'छात्र') : t('Teacher', 'शिक्षक')}
            </span>
          </div>
          <div className="topbar-right">
            <button
              type="button"
              className="icon ghost"
              aria-label={t('Open ArcCommand (Ctrl+K)', 'कमांड खोजें (Ctrl+K)')}
              onClick={() => setCmdOpen(true)}
            >
              <Search />
            </button>
            <Tools onLanguageChange={onLanguageChange} />
            <NavLink
              className="avatar"
              to="/profile"
              aria-label={t('Profile', 'प्रोफ़ाइल')}
            >
              {account.avatarUrl ? (
                <img
                  src={account.avatarUrl}
                  alt=""
                  className="user-avatar-img"
                />
              ) : (
                <UserRound />
              )}
            </NavLink>
          </div>
        </header>

        <main
          className={
            'workspace-main' +
            (layout === 'conversation' ? ' conversation-main' : '')
          }
          id="main"
        >
          {children}
        </main>
      </div>

      {mobileOpen && (
        <>
          <div
            className="drawer-backdrop"
            aria-hidden="true"
            onClick={() => {
              setMobileOpen(false)
              openerRef.current?.focus()
            }}
          />
          <aside
            ref={drawerRef}
            tabIndex={-1}
            role="dialog"
            aria-modal="true"
            aria-label={t('Navigation', 'नेविगेशन')}
            className="app-drawer"
          >
            <div className="sidebar-head">
              <Link to="/" className="sidebar-brand" aria-label="AxiomArc">
                <BrandLogo appearance={dark ? 'dark' : 'light'} />
              </Link>
              <button
                type="button"
                className="icon ghost"
                aria-label={t('Close navigation', 'नेविगेशन बंद करें')}
                onClick={() => {
                  setMobileOpen(false)
                  openerRef.current?.focus()
                }}
              >
                <X />
              </button>
            </div>
            {renderNavBody(true)}
          </aside>
        </>
      )}
      <ArcCommand role={account.role} open={cmdOpen} setOpen={setCmdOpen} />
    </div>
  )
}
