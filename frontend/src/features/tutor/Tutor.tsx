import { useEffect, useRef, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useSearchParams } from 'react-router'
import {
  ArrowDown,
  Bot,
  Calculator,
  Camera,
  Check,
  CheckCheck,
  CornerDownLeft,
  Info,
  LineChart,
  LoaderCircle,
  LockKeyhole,
  MessageSquare,
  PenLine,
  PlayCircle,
  Plus,
  Save,
  Send,
  Sparkles,
  Unlock,
} from 'lucide-react'
import { useLocale } from '../../i18n/locale'
import { BrandLogo } from '../../components/shared/BrandLogo'
import { Dialog, Failure, Loading } from '../../components/shared/States'
import { Unsaved } from '../../components/shared/Unsaved'
import { ApiError, fixtureMode, randomId } from '../../services/api/http'
import type { Account } from '../../services/api/session'
import {
  study,
  type Attempt,
  type Work,
  type Feedback,
} from '../../services/api/study'
import { chatApi, type ChatMessage } from '../../services/api/chat'
import {
  learningDnaApi,
  type TeachingMode,
} from '../../services/api/learningDna'
import { VerificationBadge } from '../../components/shared/VerificationBadge'
import { GraphStudio } from '../learning_dna/GraphStudio'
import { MathMotion } from '../learning_dna/MathMotion'
import '../learning_dna/learning_dna.css'
import { Photo } from './Photo'
import { Lines } from './Lines'
import './tutor.css'

const SYMBOLS = [
  '²',
  '³',
  '√',
  '±',
  '−',
  '×',
  '÷',
  '=',
  '≠',
  '≤',
  '≥',
  'π',
  'θ',
  '(',
  ')',
]

export default function Tutor({ account }: { account?: Account }) {
  const [params] = useSearchParams()
  const id = params.get('resume')
  const task = params.get('task')
  const record = useQuery({
    queryKey: ['attempt', id, task],
    queryFn: ({ signal }) =>
      id ? study.load(id, signal) : study.task(task!, signal),
    enabled: !!(task || id),
    staleTime: 0,
    gcTime: 0,
  })
  if (id || task) {
    if (record.isPending) return <Loading />
    if (record.error)
      return <Failure error={record.error} retry={record.refetch} />
  }
  return (
    <Editor
      key={params.toString()}
      initial={record.data}
      accountName={account?.name}
      accountRole={account?.role}
    />
  )
}

type Action =
  | 'save'
  | 'check'
  | 'check_final'
  | 'reveal'
  | 'submit'
  | 'linear'
  | 'quadratic'
type CursorTarget =
  | { kind: 'line'; index: number; el: HTMLInputElement | null }
  | { kind: 'problem' | 'step'; el: HTMLTextAreaElement | null }

function autoResize(el: HTMLTextAreaElement | null) {
  if (!el) return
  el.style.height = 'auto'
  el.style.height = Math.min(el.scrollHeight, 168) + 'px'
}

function Editor({
  initial,
  accountName,
  accountRole,
}: {
  initial: Attempt | undefined
  accountName: string | undefined
  accountRole: 'student' | 'teacher' | undefined
}) {
  const { t, lang } = useLocale()
  const cache = useQueryClient()
  const [id] = useState(() => initial?.id ?? randomId())
  const [saved, setSaved] = useState(initial)
  const [work, setWork] = useState<Work>(
    initial ?? { problem: '', lines: [''], task: null },
  )
  const [editing, setEditing] = useState(!initial)
  const [draftStepsOpen, setDraftStepsOpen] = useState(() => !!initial || false)
  const [feedback, setFeedback] = useState<Feedback>()
  const [answer, setAnswer] = useState('')
  const [busy, setBusy] = useState<Action>()
  const [error, setError] = useState<unknown>()
  const [confirm, setConfirm] = useState(false)
  const [stepDraft, setStepDraft] = useState('')
  const [symbolsToggled, setSymbolsToggled] = useState<boolean | null>(null)
  const [attachSignal, setAttachSignal] = useState(0)
  const [scrolledUp, setScrolledUp] = useState(false)
  const [chatMode, setChatMode] = useState(false)
  const [chatDraft, setChatDraft] = useState('')
  const [chatPending, setChatPending] = useState(false)
  const [chatError, setChatError] = useState<unknown>()
  const [conversationId, setConversationId] = useState<string | null>(null)
  const [chatMessages, setChatMessages] = useState<ChatMessage[]>([])
  const [teachingModeOverride, setTeachingModeOverride] =
    useState<TeachingMode | null>(null)
  const [graphOpen, setGraphOpen] = useState(false)
  const [motionOpen, setMotionOpen] = useState(false)

  const dnaPrefs = useQuery({
    queryKey: ['learning-dna', lang],
    queryFn: ({ signal }) => learningDnaApi.getDashboard(lang, signal),
    staleTime: 60000,
  })
  const teachingMode: TeachingMode =
    teachingModeOverride ?? dnaPrefs.data?.teachingMode ?? 'socratic'

  const recentPrivate = useQuery({
    queryKey: ['history', false],
    queryFn: ({ signal }) => study.history(false, signal),
    enabled: !initial && !work.task,
  })

  const generation = useRef(0)
  const controller = useRef<AbortController | null>(null)
  const busyRef = useRef<Action | null>(null)
  const pendingCheckRef = useRef<{ key: string; requestId: string } | null>(
    null,
  )
  const threadRef = useRef<HTMLDivElement>(null)
  const problemInputRef = useRef<HTMLTextAreaElement>(null)
  const stepInputRef = useRef<HTMLTextAreaElement>(null)
  const activeTarget = useRef<CursorTarget>({
    kind: 'line',
    index: 0,
    el: null,
  })

  const submitted = !!saved?.submitted
  const dirty =
    work.problem !== (saved?.problem ?? '') ||
    JSON.stringify(work.lines) !== JSON.stringify(saved?.lines ?? [''])
  const complete =
    !!work.problem.trim() && work.lines.every((line) => !!line.trim())
  const locked =
    busy === 'submit' || submitted || busy === 'linear' || busy === 'quadratic'

  const hasDraftLines = draftStepsOpen || work.lines.some((l) => !!l.trim())
  const symbolsOpen = symbolsToggled ?? (!editing || draftStepsOpen)
  const showWelcome =
    editing &&
    !work.problem.trim() &&
    !hasDraftLines &&
    !saved &&
    !work.task &&
    !busy &&
    chatMessages.length === 0 &&
    !chatPending

  const firstName = accountName?.trim().split(/\s+/)[0] ?? ''
  const latestSaved = (recentPrivate.data ?? [])[0]

  useEffect(() => () => controller.current?.abort(), [])

  useEffect(() => {
    autoResize(problemInputRef.current)
  }, [work.problem, editing])

  useEffect(() => {
    autoResize(stepInputRef.current)
  }, [stepDraft, editing])

  function updateScrollCue() {
    const el = threadRef.current
    if (!el) return
    const distanceFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight
    setScrolledUp(distanceFromBottom > 72)
  }

  function scrollToLatest() {
    const el = threadRef.current
    if (!el) return
    const reduced = window.matchMedia(
      '(prefers-reduced-motion: reduce)',
    ).matches
    el.scrollTo({
      top: el.scrollHeight,
      behavior: reduced ? 'auto' : 'smooth',
    })
  }

  function change(next: Work) {
    generation.current++
    pendingCheckRef.current = null
    controller.current?.abort()
    controller.current = null
    if (busy !== 'save' && busy !== 'submit') setBusy(undefined)
    setWork(next)
    setError(null)
    setFeedback(undefined)
    setAnswer('')
  }

  function insertSymbol(symbol: string) {
    if (locked) return
    const target = activeTarget.current
    const canRestoreFocus = (el: HTMLElement | null) => {
      if (!el) return false
      const active = document.activeElement
      return (
        active === el ||
        active === document.body ||
        active === null ||
        active.classList.contains('symbol-btn')
      )
    }
    if (target.kind === 'problem' && target.el) {
      const el = target.el
      const start = el.selectionStart ?? work.problem.length
      const end = el.selectionEnd ?? work.problem.length
      const nextText =
        work.problem.slice(0, start) + symbol + work.problem.slice(end)
      change({ ...work, problem: nextText })
      requestAnimationFrame(() => {
        if (!canRestoreFocus(el)) return
        el.focus()
        const pos = start + symbol.length
        el.setSelectionRange(pos, pos)
      })
      return
    }
    if (target.kind === 'step' && target.el) {
      const el = target.el
      const start = el.selectionStart ?? stepDraft.length
      const end = el.selectionEnd ?? stepDraft.length
      const nextStep = stepDraft.slice(0, start) + symbol + stepDraft.slice(end)
      setStepDraft(nextStep)
      requestAnimationFrame(() => {
        if (!canRestoreFocus(el)) return
        el.focus()
        const pos = start + symbol.length
        el.setSelectionRange(pos, pos)
      })
      return
    }
    const idx = Math.min(
      target.kind === 'line' ? target.index : 0,
      work.lines.length - 1,
    )
    const input = target.kind === 'line' ? target.el : null
    const current = work.lines[idx] ?? ''
    const start = input?.selectionStart ?? current.length
    const end = input?.selectionEnd ?? current.length
    const nextLine = current.slice(0, start) + symbol + current.slice(end)
    change({
      ...work,
      lines: work.lines.map((l, i) => (i === idx ? nextLine : l)),
    })
    requestAnimationFrame(() => {
      if (input && canRestoreFocus(input)) {
        input.focus()
        const pos = start + symbol.length
        input.setSelectionRange(pos, pos)
      }
    })
  }

  async function sendTutorChat(explicitMessage?: string) {
    const text = (explicitMessage ?? chatDraft).trim()
    if (!text || chatPending) return
    setChatError(undefined)
    setChatPending(true)
    if (!explicitMessage) setChatDraft('')
    try {
      const turn = await chatApi.sendMessage({
        conversationId,
        attemptId: saved ? id : null,
        message: text,
        ...(work.problem.trim() ? { problemText: work.problem.trim() } : {}),
        workingLines: work.lines.map((l) => l.trim()).filter(Boolean),
        answerLocked: feedback ? feedback.answerLocked : true,
        language: lang,
        mode: work.task ? 'assignment' : 'private',
        teachingMode,
      })
      setConversationId(turn.conversationId)
      setChatMessages(turn.messages)
      requestAnimationFrame(() => scrollToLatest())
    } catch (err) {
      setChatError(err)
      if (!explicitMessage) setChatDraft(text)
    } finally {
      setChatPending(false)
    }
  }

  function appendStepFromComposer(rawValue?: string) {
    const clean = (rawValue ?? stepInputRef.current?.value ?? stepDraft).trim()
    if (!clean || locked) return
    const nextLines =
      work.lines.length === 1 && !(work.lines[0] ?? '').trim()
        ? [clean]
        : [...work.lines, clean]
    change({ ...work, lines: nextLines })
    setDraftStepsOpen(true)
    setStepDraft('')
    requestAnimationFrame(() => {
      stepInputRef.current?.focus()
      scrollToLatest()
    })
  }

  function focusManualEntry() {
    setDraftStepsOpen(true)
    requestAnimationFrame(() => {
      if (editing) {
        problemInputRef.current?.focus()
      } else {
        document.querySelector<HTMLInputElement>('.working input')?.focus()
      }
    })
  }

  async function run(action: Action) {
    if (busyRef.current || busy || submitted) return
    const snapshot = generation.current
    busyRef.current = action
    setError(null)
    setBusy(action)
    const ctrl = new AbortController()
    controller.current = ctrl
    try {
      if (action === 'linear' || action === 'quadratic') {
        const example = await study.example(action, ctrl.signal)
        if (generation.current === snapshot) {
          change(example)
          setEditing(false)
          setDraftStepsOpen(true)
        }
        return
      }
      let version = saved?.version ?? 0
      if (dirty || !version) {
        const result = await study.save(work, id, version)
        setSaved(result)
        version = result.version
        void cache.invalidateQueries({ queryKey: ['history'] })
        void cache.invalidateQueries({ queryKey: ['attempt'] })
      }
      if (generation.current !== snapshot) return
      if (action === 'check' || action === 'check_final') {
        setAnswer('')
        const isFinal = action === 'check_final'
        const payloadKey = JSON.stringify({
          id,
          lines: work.lines,
          language: lang,
          isFinal,
        })
        const requestId =
          pendingCheckRef.current?.key === payloadKey
            ? pendingCheckRef.current.requestId
            : randomId()
        pendingCheckRef.current = { key: payloadKey, requestId }
        const verdict = await study.check(
          id,
          work.lines,
          lang,
          ctrl.signal,
          isFinal,
          requestId,
        )
        pendingCheckRef.current = null
        if (generation.current === snapshot) {
          setFeedback(verdict)
          requestAnimationFrame(scrollToLatest)
        }
      }
      if (action === 'reveal') {
        const reveal = await study.reveal(id, ctrl.signal)
        if (generation.current === snapshot) {
          setAnswer(reveal.answer)
          requestAnimationFrame(scrollToLatest)
        }
      }
      if (action === 'submit') {
        setSaved(await study.submit(id, version))
        void cache.invalidateQueries({ queryKey: ['history'] })
        void cache.invalidateQueries({ queryKey: ['attempt'] })
        setFeedback(undefined)
        setAnswer('')
        requestAnimationFrame(scrollToLatest)
      }
    } catch (err) {
      if (
        (action === 'check' || action === 'check_final') &&
        err instanceof ApiError &&
        err.status >= 400 &&
        err.status < 500
      ) {
        pendingCheckRef.current = null
      }
      if (snapshot === generation.current && !ctrl.signal.aborted) {
        setError(err)
        setFeedback(undefined)
        setAnswer('')
        requestAnimationFrame(scrollToLatest)
      }
    } finally {
      busyRef.current = null
      if (
        controller.current === ctrl ||
        action === 'save' ||
        action === 'submit'
      ) {
        if (controller.current === ctrl) controller.current = null
        setBusy(undefined)
      }
    }
  }

  const status = submitted
    ? t('Submitted', 'जमा किया')
    : busy === 'save'
      ? t('Saving…', 'सहेज रहे हैं…')
      : dirty
        ? t('Unsaved changes', 'बदलाव बाकी हैं')
        : saved?.version
          ? t('Saved', 'सहेजा गया')
          : t('New work', 'नया काम')
  const statusTone = submitted
    ? 'submitted'
    : busy === 'save'
      ? 'saving'
      : dirty
        ? 'dirty'
        : saved?.version
          ? 'saved'
          : 'fresh'

  const disabledReason = editing
    ? t(
        'Confirm your problem statement first to enable step checking.',
        'चरण जाँचने के लिए पहले प्रश्न की पुष्टि करें।',
      )
    : !complete
      ? t(
          'Enter at least one non-empty step (remove any blank lines) to enable Check steps.',
          'चरण जाँचने के लिए कम से कम एक भरा हुआ चरण लिखें (खाली पंक्ति हटाएँ)।',
        )
      : ''

  const showLinesSheet = !editing || hasDraftLines

  const symbolBar = !locked && symbolsOpen && (
    <div
      className="symbol-bar"
      role="toolbar"
      aria-label={t('Math symbols', 'गणित के चिह्न')}
    >
      <span className="symbol-bar-label">{t('Symbols', 'चिह्न')}</span>
      {SYMBOLS.map((s) => (
        <button
          key={s}
          type="button"
          className="symbol-btn"
          onMouseDown={(e) => e.preventDefault()}
          onClick={() => insertSymbol(s)}
          aria-label={t('Insert ', 'डालें ') + s}
        >
          {s}
        </button>
      ))}
    </div>
  )

  return (
    <div className="tutor-workspace">
      <Unsaved active={dirty || !!busy} />

      {!showWelcome && (
        <div className="tutor-session-bar">
          <div className="tutor-session-title-wrap">
            <span className="tutor-session-eyebrow">
              {work.task
                ? t('Classroom assignment', 'कक्षा असाइनमेंट')
                : t('Private practice', 'निजी अभ्यास')}
            </span>
            <div className="row" style={{ gap: '10px', flexWrap: 'wrap' }}>
              <h1 className="tutor-session-title">
                {work.task
                  ? t('Class assignment', 'कक्षा असाइनमेंट')
                  : t('Private practice', 'निजी अभ्यास')}
              </h1>
              <span role="status" className={'status-pill ' + statusTone}>
                {status}
              </span>
            </div>
          </div>

          <div className="row wrap-actions">
            {!submitted && (
              <button
                type="button"
                className="btn secondary"
                disabled={!!busy || editing || (!dirty && !!saved?.version)}
                onClick={() => run('save')}
              >
                <Save />
                {t('Save', 'सहेजें')}
              </button>
            )}
            {work.task && !submitted && (
              <button
                type="button"
                className="btn primary"
                disabled={!!busy || !complete || editing}
                onClick={() => setConfirm(true)}
              >
                <Send />
                {t('Submit work', 'काम जमा करें')}
              </button>
            )}
          </div>
        </div>
      )}

      <div className="tutor-thread-wrap">
        <div
          ref={threadRef}
          className="tutor-thread"
          onScroll={updateScrollCue}
        >
          {showWelcome ? (
            <section
              className="tutor-welcome"
              aria-label={t('Start a practice session', 'नया अभ्यास शुरू करें')}
            >
              <div className="welcome-mark-wrap" aria-hidden="true">
                <span className="welcome-halo" />
                <BrandLogo variant="mark" alt="" />
              </div>

              <div className="welcome-copy">
                <span className="badge">
                  <Sparkles />
                  {firstName
                    ? t('Welcome back, ', 'स्वागत है, ') + firstName
                    : t('Guided tutor · Private', 'मार्गदर्शित अभ्यास')}
                </span>
                <h1>
                  {t('What are we learning today?', 'आज हम क्या सीख रहे हैं?')}
                </h1>
                <p>
                  {t(
                    'Enter an equation or word problem below, or attach a handwritten problem to check your reasoning step by step.',
                    'नीचे एक समीकरण या प्रश्न लिखें, या चरणबद्ध जाँच के लिए अपने हल की फ़ोटो संलग्न करें।',
                  )}
                </p>
              </div>

              <div className="starter-grid">
                {fixtureMode && (
                  <>
                    <button
                      type="button"
                      className="starter-chip"
                      disabled={!!busy}
                      onClick={() => run('linear')}
                    >
                      <Calculator />
                      <div>
                        <strong>
                          {t('Solve linear equation', 'रैखिक समीकरण हल करें')}
                        </strong>
                        <span>
                          {t(
                            'Try step-by-step check sample',
                            'चरण-दर-चरण जाँच नमूना देखें',
                          )}
                        </span>
                      </div>
                    </button>
                    <button
                      type="button"
                      className="starter-chip"
                      disabled={!!busy}
                      onClick={() => run('quadratic')}
                    >
                      <Sparkles />
                      <div>
                        <strong>
                          {t(
                            'Factor quadratic equation',
                            'द्विघात समीकरण हल करें',
                          )}
                        </strong>
                        <span>
                          {t(
                            'Spot sign errors with guided hints',
                            'संकेतों से चिह्न की गलती पकड़ें',
                          )}
                        </span>
                      </div>
                    </button>
                  </>
                )}

                <button
                  type="button"
                  className="starter-chip"
                  disabled={!!busy || chatPending}
                  onClick={() => {
                    setChatMode(true)
                    void sendTutorChat(
                      t('What is a natural number?', 'प्राकृतिक संख्या क्या है?'),
                    )
                  }}
                >
                  <MessageSquare />
                  <div>
                    <strong>
                      {t('Ask a math concept', 'गणितीय अवधारणा पूछें')}
                    </strong>
                    <span>
                      {t(
                        'e.g. What is a natural number?',
                        'उदा. प्राकृतिक संख्या क्या है?',
                      )}
                    </span>
                  </div>
                </button>

                <button
                  type="button"
                  className="starter-chip"
                  disabled={!!busy}
                  onClick={() => setAttachSignal((s) => s + 1)}
                >
                  <Camera />
                  <div>
                    <strong>
                      {t('Upload handwritten working', 'हस्तलिखित हल अपलोड करें')}
                    </strong>
                    <span>
                      {t(
                        'Review and confirm extracted text',
                        'निकाले गए पाठ को जाँचें और पक्का करें',
                      )}
                    </span>
                  </div>
                </button>

                <button
                  type="button"
                  className="starter-chip"
                  disabled={!!busy}
                  onClick={() => {
                    setDraftStepsOpen(true)
                    requestAnimationFrame(() => {
                      const first =
                        document.querySelector<HTMLInputElement>(
                          '.working input',
                        )
                      first?.focus()
                    })
                  }}
                >
                  <PenLine />
                  <div>
                    <strong>
                      {t('Write working steps first', 'पहले हल के चरण लिखें')}
                    </strong>
                    <span>
                      {t(
                        'Draft numbered steps before confirming',
                        'पुष्टि से पहले चरणबद्ध पंक्तियाँ लिखें',
                      )}
                    </span>
                  </div>
                </button>
              </div>

              {latestSaved && (
                <Link
                  to={
                    (accountRole === 'teacher'
                      ? '/tutor?resume='
                      : '/practice?resume=') +
                    encodeURIComponent(latestSaved.id)
                  }
                  className="welcome-resume-pill"
                >
                  <CornerDownLeft />
                  <span>{t('Continue saved:', 'पिछला जारी रखें:')}</span>
                  <strong className="math">{latestSaved.problem}</strong>
                </Link>
              )}
            </section>
          ) : (
            <div className="conversation-feed">
              {!editing ? (
                <>
                  <article className="turn turn-student">
                    <span className="turn-label">
                      {t('Problem statement', 'प्रश्न')}
                    </span>
                    <div className="question-card question">
                      <p className="math">{work.problem}</p>
                      {!work.task && !submitted && (
                        <div>
                          <button
                            type="button"
                            className="link text-sm"
                            disabled={!!busy}
                            onClick={() => setEditing(true)}
                          >
                            {t('Edit problem', 'प्रश्न बदलें')}
                          </button>
                        </div>
                      )}
                    </div>
                  </article>

                  <article className="turn turn-tutor">
                    <div className="turn-tutor-head">
                      <span className="tutor-avatar" aria-hidden="true">
                        <BrandLogo variant="mark" alt="" />
                      </span>
                      <strong>{t('AxiomArc Tutor', 'AxiomArc शिक्षक')}</strong>
                    </div>
                    <p className="turn-tutor-copy">
                      {t(
                        'Enter each mathematical step on its own line below. Press Enter to add the next line, then choose Check steps when ready.',
                        'नीचे हर गणितीय चरण अलग पंक्ति में लिखें। नई पंक्ति जोड़ने के लिए Enter दबाएँ और तैयार होने पर चरण जाँचें।',
                      )}{' '}
                      <span className="muted">
                        {fixtureMode
                          ? t(
                              'Fixture checker verifies the Linear and Quadratic samples; other steps are marked unverified.',
                              'डेमो जाँच केवल रैखिक और द्विघात नमूने जांचती है; अन्य चरण असत्यापित दिखेंगे।',
                            )
                          : t(
                              'Supported algebraic and physics transforms are checked by the backend; unsupported steps are marked unverified.',
                              'समर्थित गणित और भौतिकी चरण बैकएंड द्वारा जाँचे जाते हैं; असमर्थित चरण असत्यापित दिखेंगे।',
                            )}
                      </span>
                    </p>
                  </article>
                </>
              ) : (
                <article className="turn turn-tutor">
                  <div className="turn-tutor-head">
                    <span className="tutor-avatar" aria-hidden="true">
                      <BrandLogo variant="mark" alt="" />
                    </span>
                    <strong>{t('Problem setup', 'प्रश्न तैयारी')}</strong>
                  </div>
                  <p className="turn-tutor-copy">
                    {t(
                      'Confirm your problem statement in the composer below before checking steps. Your numbered working stays preserved.',
                      'चरण जाँचने से पहले नीचे प्रश्न की पुष्टि करें। आपके लिखे चरण सुरक्षित रहेंगे।',
                    )}
                  </p>
                </article>
              )}

              {showLinesSheet && (
                <section
                  className="working-sheet"
                  aria-label={t('Your working', 'आपका हल')}
                >
                  <div className="working-sheet-head">
                    <h2>{t('Your working', 'आपका हल')}</h2>
                    <span className="badge">
                      {work.lines.length}{' '}
                      {work.lines.length === 1
                        ? t('step', 'चरण')
                        : t('steps', 'चरण')}
                    </span>
                  </div>
                  <Lines
                    readOnly={locked}
                    lines={work.lines}
                    change={(lines) => change({ ...work, lines })}
                    feedback={feedback}
                    onFocusLine={(index, el) => {
                      activeTarget.current = { kind: 'line', index, el }
                    }}
                  />
                </section>
              )}

              {(feedback?.status === 'correct' ||
                feedback?.status === 'incomplete' ||
                feedback?.status === 'unsupported' ||
                error ||
                busy ||
                answer ||
                submitted) && (
                <article className="turn turn-tutor" aria-live="polite">
                  <div className="turn-tutor-head">
                    <span className="tutor-avatar" aria-hidden="true">
                      <BrandLogo variant="mark" alt="" />
                    </span>
                    <strong>{t('AxiomArc Tutor', 'AxiomArc शिक्षक')}</strong>
                  </div>

                  {feedback?.status === 'correct' &&
                    feedback.outcome === 'complete_and_correct' && (
                      <div className="notice success" role="status">
                        <CheckCheck />
                        <div>
                          <strong>
                            {t('Complete and correct', 'पूर्ण और सही')}
                          </strong>
                          {' · '}
                          <span>
                            {t(
                              'These steps check out. Complete solution verified.',
                              'ये चरण सही हैं। पूरा हल सत्यापित हो गया।',
                            )}
                          </span>
                        </div>
                      </div>
                    )}

                  {feedback?.status === 'correct' &&
                    feedback.outcome !== 'complete_and_correct' && (
                      <div className="notice success" role="status">
                        <Check />
                        <div>
                          <strong>{t('Valid so far', 'अब तक सही')}</strong>
                          {' · '}
                          <span>
                            {t('These steps check out.', 'ये चरण सही हैं।')}{' '}
                            {t(
                              'Continue solving to reach the final answer.',
                              'अंतिम उत्तर तक पहुँचने के लिए आगे हल करें।',
                            )}
                          </span>
                        </div>
                      </div>
                    )}

                  {feedback?.status === 'incomplete' && (
                    <div className="notice warning" role="status">
                      <Info />
                      <div className="flow" style={{ gap: '6px' }}>
                        <strong>{t('Incomplete solution', 'अधूरा हल')}</strong>
                        {feedback.explanation && <p>{feedback.explanation}</p>}
                        {feedback.hint && (
                          <p className="text-sm">{feedback.hint}</p>
                        )}
                      </div>
                    </div>
                  )}

                  {feedback?.status === 'unsupported' && (
                    <div className="notice" role="status">
                      <Info />
                      <div className="flow" style={{ gap: '6px' }}>
                        <span>
                          {t(
                            'These steps could not be verified. No verdict was recorded.',
                            'इन चरणों की जाँच नहीं हो सकी। कोई निर्णय नहीं दिया गया।',
                          )}
                        </span>
                        {feedback.explanation && (
                          <p className="text-sm muted">
                            {feedback.explanation}
                          </p>
                        )}
                        {feedback.nextAction && (
                          <p className="text-sm">{feedback.nextAction}</p>
                        )}
                      </div>
                    </div>
                  )}

                  <Failure error={error} />

                  {busy && (
                    <p
                      className="loading-inline row text-sm muted"
                      role="status"
                    >
                      <LoaderCircle className="spin" />
                      {t('Checking your working…', 'आपके चरण जाँचे जा रहे हैं…')}
                    </p>
                  )}

                  {answer && (
                    <div className="notice success answer-box" role="status">
                      <Unlock />
                      <span>{t('Answer', 'उत्तर')}</span>
                      <strong className="math">{answer}</strong>
                    </div>
                  )}

                  {submitted && (
                    <div className="notice success" role="status">
                      <CheckCheck />
                      <span>
                        {t(
                          'Turned in · This classwork is now read-only in Assignment history.',
                          'जमा हो गया · यह कक्षा कार्य अब असाइनमेंट इतिहास में सुरक्षित है।',
                        )}
                      </span>
                    </div>
                  )}
                </article>
              )}

              {chatMessages.map((msg) => {
                const isUser = msg.role === 'user'
                const struct = (msg.structured ?? {}) as {
                  usedSympy?: boolean
                  reasoningSource?: string
                  provenance?: string
                  stepVerdicts?: {
                    lineNumber: number
                    text: string
                    status: string
                    label: string
                    reason?: string | null
                  }[]
                }
                return (
                  <article
                    key={msg.id}
                    className={
                      'ai-chat-card ' + (isUser ? 'user' : 'assistant')
                    }
                  >
                    <div className="ai-chat-meta">
                      <strong>
                        {isUser ? (
                          firstName || t('You', 'आप')
                        ) : (
                          <>
                            <Bot
                              style={{
                                display: 'inline',
                                width: '14px',
                                height: '14px',
                                marginRight: '4px',
                                verticalAlign: 'text-bottom',
                              }}
                            />
                            {t('AxiomArc AI Tutor', 'AxiomArc AI ट्यूटर')}
                          </>
                        )}
                      </strong>
                      {msg.intent && (
                        <span className="intent-pill">
                          {msg.intent.replaceAll('_', ' ')}
                        </span>
                      )}
                      {!isUser && (
                        <VerificationBadge
                          provenance={
                            struct.provenance ??
                            (struct.usedSympy
                              ? 'sympy_verified'
                              : 'gemini_explanation')
                          }
                          compact
                        />
                      )}
                    </div>
                    <p style={{ whiteSpace: 'pre-wrap' }}>{msg.content}</p>
                    {!isUser &&
                      struct.stepVerdicts &&
                      struct.stepVerdicts.length > 0 && (
                        <ul className="step-verdicts-list">
                          {struct.stepVerdicts.map((sv) => (
                            <li
                              key={sv.lineNumber}
                              className="step-verdict-row"
                            >
                              <span className="math">
                                {sv.lineNumber}. {sv.text}
                              </span>
                              <span className="status-pill">{sv.label}</span>
                            </li>
                          ))}
                        </ul>
                      )}
                  </article>
                )
              })}

              {chatPending && (
                <p className="loading-inline row text-sm muted" role="status">
                  <LoaderCircle className="spin" />
                  {t('AI Tutor is thinking…', 'AI ट्यूटर उत्तर तैयार कर रहा है…')}
                </p>
              )}
              <Failure error={chatError} />
            </div>
          )}
        </div>

        {!showWelcome && scrolledUp && (
          <button
            type="button"
            className="scroll-latest-btn"
            onClick={scrollToLatest}
            aria-label={t('Scroll to latest', 'नीचे आएँ')}
          >
            <ArrowDown />
            <span>{t('Latest', 'नवीनतम')}</span>
          </button>
        )}
      </div>

      {!submitted && (
        <div className="tutor-composer-dock">
          <div className="tutor-composer-inner">
            {symbolBar}

            <div className="composer-mode-bar">
              <div className="row wrap-actions" style={{ gap: '6px' }}>
                <button
                  type="button"
                  className={
                    'btn composer-mini-btn ' +
                    (!chatMode ? 'secondary' : 'ghost')
                  }
                  aria-pressed={!chatMode}
                  onClick={() => setChatMode(false)}
                >
                  <PenLine />
                  {t('Steps & Verify', 'चरण और जाँच')}
                </button>
                <button
                  type="button"
                  className={
                    'btn composer-mini-btn ' +
                    (chatMode ? 'secondary' : 'ghost')
                  }
                  aria-pressed={chatMode}
                  onClick={() => setChatMode(true)}
                >
                  <MessageSquare />
                  {t('Ask AI Tutor', 'AI ट्यूटर से पूछें')}
                </button>
                <button
                  type="button"
                  className="btn ghost composer-mini-btn"
                  onClick={() => setGraphOpen(true)}
                >
                  <LineChart />
                  {t('Graph', 'ग्राफ़')}
                </button>
                <button
                  type="button"
                  className="btn ghost composer-mini-btn"
                  onClick={() => setMotionOpen(true)}
                >
                  <PlayCircle />
                  {t('Motion', 'मोशन')}
                </button>
              </div>
              <div className="row wrap-actions" style={{ gap: '8px' }}>
                <select
                  className="teaching-mode-select"
                  aria-label={t('Teaching mode', 'शिक्षण मोड')}
                  value={teachingMode}
                  onChange={(e) => {
                    const next = e.target.value as TeachingMode
                    setTeachingModeOverride(next)
                    void learningDnaApi
                      .updatePreferences({ teachingMode: next }, lang)
                      .then((updated) =>
                        cache.setQueryData(['learning-dna', lang], updated),
                      )
                      .catch(() => {
                        /* preserve local mode selection */
                      })
                  }}
                >
                  {(
                    dnaPrefs.data?.teachingModes ?? [
                      { id: 'beginner', label: t('Beginner', 'प्रारंभिक') },
                      { id: 'socratic', label: t('Socratic', 'सुकराती') },
                      {
                        id: 'exam_prep',
                        label: t('Exam Prep', 'परीक्षा तैयारी'),
                      },
                      { id: 'revision', label: t('Revision', 'दोहराव') },
                      {
                        id: 'deep_learning',
                        label: t('Deep Learning', 'गहन अध्ययन'),
                      },
                      { id: 'challenge', label: t('Challenge', 'चुनौती') },
                      { id: 'teacher', label: t('Teacher', 'शिक्षक शैली') },
                    ]
                  ).map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.label}
                    </option>
                  ))}
                </select>
                {accountRole === 'teacher' && (
                  <span className="text-sm muted">
                    {t(
                      'Teacher private practice · Isolated from classroom insights',
                      'शिक्षक निजी अभ्यास · कक्षा विश्लेषण से अलग',
                    )}
                  </span>
                )}
              </div>
            </div>

            {chatMode ? (
              <div className="composer-shell">
                <div className="composer-input-row">
                  <div className="composer-field-wrap">
                    <textarea
                      rows={1}
                      className="composer-textarea"
                      disabled={chatPending}
                      aria-label={t(
                        'Ask a math concept question or follow-up',
                        'कोई गणितीय अवधारणा या अनुवर्ती प्रश्न पूछें',
                      )}
                      placeholder={t(
                        'Ask a concept question (e.g. What is a natural number?), formula question, or follow-up…',
                        'अवधारणा पूछें (जैसे प्राकृतिक संख्या क्या है?), सूत्र या अगला प्रश्न लिखें…',
                      )}
                      value={chatDraft}
                      onKeyDown={(e) => {
                        if (
                          e.key === 'Enter' &&
                          !e.shiftKey &&
                          !e.nativeEvent.isComposing
                        ) {
                          e.preventDefault()
                          void sendTutorChat()
                        }
                      }}
                      onChange={(e) => setChatDraft(e.target.value)}
                    />
                  </div>
                  <button
                    type="button"
                    className="btn primary composer-mini-btn"
                    disabled={chatPending || !chatDraft.trim()}
                    onClick={() => void sendTutorChat()}
                  >
                    <Send />
                    {t('Ask AI', 'पूछें')}
                  </button>
                </div>
              </div>
            ) : editing ? (
              <div className="composer-shell">
                <div className="composer-input-row">
                  <Photo
                    assigned={!!work.task}
                    hasLines={work.lines.some((l) => l.trim())}
                    disabled={locked}
                    openSignal={attachSignal}
                    onDraftSteps={
                      !draftStepsOpen && !work.task
                        ? () => setDraftStepsOpen(true)
                        : undefined
                    }
                    onTypeManually={focusManualEntry}
                    apply={(problem, lines) => {
                      const existing = work.lines.some((l) => l.trim())
                        ? work.lines
                        : []
                      change({
                        ...work,
                        problem: work.task ? work.problem : problem,
                        lines: lines?.length
                          ? [...existing, ...lines]
                          : work.lines,
                      })
                      if (lines?.length) setDraftStepsOpen(true)
                      setEditing(false)
                    }}
                  />
                  <div className="composer-field-wrap">
                    <textarea
                      ref={problemInputRef}
                      rows={1}
                      className="composer-textarea math"
                      disabled={locked}
                      aria-label={t(
                        'Type or paste your problem',
                        'प्रश्न लिखें या पेस्ट करें',
                      )}
                      placeholder={t(
                        'Enter your maths or word problem…',
                        'अपना गणित या शब्द प्रश्न यहाँ लिखें…',
                      )}
                      value={work.problem}
                      onFocus={(e) => {
                        activeTarget.current = {
                          kind: 'problem',
                          el: e.currentTarget,
                        }
                      }}
                      onKeyDown={(e) => {
                        if (
                          e.key === 'Enter' &&
                          !e.shiftKey &&
                          !e.nativeEvent.isComposing
                        ) {
                          e.preventDefault()
                          if (work.problem.trim() && !busy) setEditing(false)
                        }
                      }}
                      onChange={(e) =>
                        change({ ...work, problem: e.target.value })
                      }
                    />
                  </div>
                </div>

                <div className="composer-action-row">
                  <div className="row wrap-actions" style={{ gap: '8px' }}>
                    <button
                      type="button"
                      className="btn ghost composer-mini-btn"
                      aria-pressed={symbolsOpen}
                      onClick={() => setSymbolsToggled(!symbolsOpen)}
                    >
                      <span>Σ</span>
                      {t('Symbols', 'चिह्न')}
                    </button>

                    {fixtureMode && !work.task && !dirty && !saved && (
                      <>
                        <button
                          type="button"
                          className="btn secondary composer-mini-btn"
                          disabled={!!busy}
                          onClick={() => run('linear')}
                        >
                          {t('Linear', 'रैखिक')}
                        </button>
                        <button
                          type="button"
                          className="btn secondary composer-mini-btn"
                          disabled={!!busy}
                          onClick={() => run('quadratic')}
                        >
                          {t('Quadratic', 'द्विघात')}
                        </button>
                      </>
                    )}
                  </div>

                  <div className="row" style={{ gap: '8px' }}>
                    <button
                      type="button"
                      className="btn primary"
                      disabled={!work.problem.trim() || !!busy}
                      onClick={() => setEditing(false)}
                    >
                      <Check />
                      {t('Confirm problem', 'प्रश्न पक्का करें')}
                    </button>
                  </div>
                </div>
              </div>
            ) : (
              <div className="composer-shell">
                <div className="composer-input-row">
                  <Photo
                    assigned={!!work.task}
                    hasLines={work.lines.some((l) => l.trim())}
                    disabled={locked}
                    openSignal={attachSignal}
                    onTypeManually={focusManualEntry}
                    apply={(problem, lines) => {
                      const existing = work.lines.some((l) => l.trim())
                        ? work.lines
                        : []
                      change({
                        ...work,
                        problem: work.task ? work.problem : problem,
                        lines: lines?.length
                          ? [...existing, ...lines]
                          : work.lines,
                      })
                      if (lines?.length) setDraftStepsOpen(true)
                      setEditing(false)
                    }}
                  />
                  <div className="composer-field-wrap">
                    <textarea
                      ref={stepInputRef}
                      rows={1}
                      className="composer-textarea math"
                      disabled={locked}
                      aria-label={t(
                        'Add next working step (Enter adds line, Shift+Enter newline)',
                        'अगला गणितीय चरण जोड़ें (Enter से पंक्ति जुड़ेगी)',
                      )}
                      placeholder={t('Add next step…', 'अगला चरण लिखें…')}
                      value={stepDraft}
                      onFocus={(e) => {
                        activeTarget.current = {
                          kind: 'step',
                          el: e.currentTarget,
                        }
                      }}
                      onKeyDown={(e) => {
                        if (
                          e.key === 'Enter' &&
                          !e.shiftKey &&
                          !e.nativeEvent.isComposing
                        ) {
                          e.preventDefault()
                          appendStepFromComposer(e.currentTarget.value)
                        }
                      }}
                      onChange={(e) => setStepDraft(e.target.value)}
                    />
                  </div>
                  {stepDraft.trim() && (
                    <button
                      type="button"
                      className="btn secondary composer-mini-btn"
                      onClick={() => appendStepFromComposer()}
                      aria-label={t('Append step', 'चरण जोड़ें')}
                    >
                      <Plus />
                      {t('Add', 'जोड़ें')}
                    </button>
                  )}
                </div>

                <div className="composer-action-row">
                  <div className="row wrap-actions" style={{ gap: '8px' }}>
                    <button
                      type="button"
                      className="btn ghost composer-mini-btn"
                      aria-pressed={symbolsOpen}
                      onClick={() => setSymbolsToggled(!symbolsOpen)}
                    >
                      <span>Σ</span>
                      {t('Symbols', 'चिह्न')}
                    </button>

                    {!answer && (
                      <button
                        type="button"
                        className="btn secondary composer-mini-btn"
                        onClick={() => run('reveal')}
                        disabled={
                          !!busy || editing || feedback?.answerLocked !== false
                        }
                      >
                        <LockKeyhole />
                        {feedback?.answerLocked === false
                          ? t('Request answer', 'उत्तर माँगें')
                          : t('Answer locked', 'उत्तर बंद है')}
                      </button>
                    )}
                  </div>

                  <div className="row wrap-actions" style={{ gap: '8px' }}>
                    <button
                      type="button"
                      className="btn secondary"
                      disabled={!!busy || !complete || editing}
                      onClick={() => run('check_final')}
                    >
                      <Check />
                      {t('Check final answer', 'अंतिम उत्तर जाँचें')}
                    </button>
                    <button
                      type="button"
                      className="btn primary"
                      disabled={!!busy || !complete || editing}
                      onClick={() => run('check')}
                    >
                      <CheckCheck />
                      {(feedback?.status === 'incorrect' ||
                        feedback?.status === 'incomplete') &&
                      feedback.answerLocked
                        ? t('Next hint', 'अगला संकेत')
                        : t('Check steps', 'चरण जाँचें')}
                    </button>
                  </div>
                </div>
              </div>
            )}

            <div className="composer-meta-row">
              {disabledReason ? (
                <span className="composer-reason">{disabledReason}</span>
              ) : (
                <span className="lock-note">
                  <LockKeyhole style={{ width: '14px', height: '14px' }} />
                  <span>
                    {t(
                      'Answers stay locked until server-verified attempts or the guided hint ladder is completed.',
                      'सत्यापित प्रयासों या मार्गदर्शन संकेत श्रृंखला के पूरे होने तक अंतिम उत्तर बंद रहता है।',
                    )}
                  </span>
                </span>
              )}
            </div>
          </div>
        </div>
      )}

      {graphOpen && (
        <Dialog
          title={t('Graph Studio', 'ग्राफ़ स्टूडियो')}
          className="photo-review-dialog"
          close={() => setGraphOpen(false)}
        >
          <GraphStudio
            attemptId={saved ? id : null}
            activeProblem={work.problem.trim() || null}
          />
        </Dialog>
      )}

      {motionOpen && (
        <Dialog
          title={t('Math Motion', 'मैथ मोशन')}
          className="photo-review-dialog"
          close={() => setMotionOpen(false)}
        >
          <MathMotion
            problemText={work.problem.trim() || '3x + 2 = 14'}
            steps={work.lines.map((l) => l.trim()).filter(Boolean)}
            attemptId={saved ? id : null}
          />
        </Dialog>
      )}

      {confirm && (
        <Dialog
          title={t('Submit this work?', 'काम जमा करें?')}
          close={() => setConfirm(false)}
        >
          <div className="flow">
            <p>
              {t(
                'You cannot edit a submitted solution.',
                'जमा करने के बाद हल बदला नहीं जा सकता।',
              )}
            </p>
            <button
              type="button"
              className="btn primary"
              onClick={() => {
                setConfirm(false)
                void run('submit')
              }}
            >
              {t('Confirm submission', 'जमा करने की पुष्टि करें')}
            </button>
          </div>
        </Dialog>
      )}
    </div>
  )
}
