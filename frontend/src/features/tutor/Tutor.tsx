import { useEffect, useRef, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useSearchParams } from 'react-router'
import {
  Check,
  CheckCheck,
  FileQuestion,
  Info,
  LoaderCircle,
  LockKeyhole,
  PenLine,
  Save,
  Send,
  Unlock,
} from 'lucide-react'
import { useLocale } from '../../i18n/locale'
import { Dialog, Failure, Loading } from '../../components/shared/States'
import { Unsaved } from '../../components/shared/Unsaved'
import { fixtureMode, randomId } from '../../services/api/http'
import {
  study,
  scenario,
  attempt,
  type Attempt,
  type Work,
  type Feedback,
} from '../../services/api/study'
import { Photo } from './Photo'
import { Lines } from './Lines'
import './tutor.css'

export default function Tutor() {
  const [params] = useSearchParams()
  const id = params.get('resume')
  const task = params.get('task')
  const record = useQuery({
    queryKey: ['attempt', id, task],
    queryFn: ({ signal }) =>
      id ? study.load(id, signal) : scenario('task', attempt, { task }, signal),
    enabled: !!(task || id),
    staleTime: 0,
    gcTime: 0,
  })
  if (id || task) {
    if (record.isPending) return <Loading />
    if (record.error)
      return <Failure error={record.error} retry={record.refetch} />
  }
  return <Editor key={params.toString()} initial={record.data} />
}

type Action = 'save' | 'check' | 'reveal' | 'submit' | 'linear' | 'quadratic'
function Editor({ initial }: { initial: Attempt | undefined }) {
  const { t, lang } = useLocale()
  const cache = useQueryClient()
  const [id] = useState(() => initial?.id ?? randomId())
  const [saved, setSaved] = useState(initial)
  const [work, setWork] = useState<Work>(
    initial ?? { problem: '', lines: [''], task: null },
  )
  const [editing, setEditing] = useState(!initial)
  const [feedback, setFeedback] = useState<Feedback>()
  const [answer, setAnswer] = useState('')
  const [busy, setBusy] = useState<Action>()
  const [error, setError] = useState<unknown>()
  const [confirm, setConfirm] = useState(false)
  const generation = useRef(0)
  const controller = useRef<AbortController | null>(null)
  const submitted = !!saved?.submitted
  const dirty =
    work.problem !== (saved?.problem ?? '') ||
    JSON.stringify(work.lines) !== JSON.stringify(saved?.lines ?? [''])
  const complete =
    !!work.problem.trim() && work.lines.every((line) => !!line.trim())
  const locked =
    busy === 'submit' || submitted || busy === 'linear' || busy === 'quadratic'
  useEffect(() => () => controller.current?.abort(), [])
  function change(next: Work) {
    generation.current++
    controller.current?.abort()
    controller.current = null
    if (busy !== 'save' && busy !== 'submit') setBusy(undefined)
    setWork(next)
    setError(null)
    setFeedback(undefined)
    setAnswer('')
  }
  async function run(action: Action) {
    if (busy || submitted) return
    const snapshot = generation.current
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
      if (action === 'check') {
        setAnswer('')
        const verdict = await study.check(id, work.lines, lang, ctrl.signal)
        if (generation.current === snapshot) setFeedback(verdict)
      }
      if (action === 'reveal') {
        const reveal = await study.reveal(id, ctrl.signal)
        if (generation.current === snapshot) setAnswer(reveal.answer)
      }
      if (action === 'submit') {
        setSaved(await study.submit(id, version))
        void cache.invalidateQueries({ queryKey: ['history'] })
        void cache.invalidateQueries({ queryKey: ['attempt'] })
        setFeedback(undefined)
        setAnswer('')
      }
    } catch (err) {
      if (snapshot === generation.current && !ctrl.signal.aborted) {
        setError(err)
        setFeedback(undefined)
        setAnswer('')
      }
    } finally {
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
  return (
    <div className="flow">
      <Unsaved active={dirty || !!busy} />
      <div className="row spread wrap-actions">
        <h1>
          {work.task
            ? t('Class assignment', 'कक्षा असाइनमेंट')
            : t('Private practice', 'निजी अभ्यास')}
        </h1>
        <div className="row">
          <span role="status" className={'status-pill ' + statusTone}>
            {status}
          </span>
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
        </div>
      </div>
      <div className="study-grid">
        <section className="panel flow">
          <h2 className="row">
            <FileQuestion />
            {t('Problem', 'प्रश्न')}
          </h2>
          {editing ? (
            <>
              <label>
                {t('Type or paste your problem', 'प्रश्न लिखें या पेस्ट करें')}
                <textarea
                  rows={4}
                  className="math"
                  disabled={locked}
                  placeholder="2x + 3 = 11"
                  value={work.problem}
                  onChange={(e) => change({ ...work, problem: e.target.value })}
                />
              </label>
              <button
                type="button"
                className="btn primary"
                disabled={!work.problem.trim() || !!busy}
                onClick={() => setEditing(false)}
              >
                <Check />
                {t('Confirm problem', 'प्रश्न पक्का करें')}
              </button>
            </>
          ) : (
            <div className="question">
              <p className="math">{work.problem}</p>
              {!work.task && !submitted && (
                <button
                  type="button"
                  className="link"
                  disabled={!!busy}
                  onClick={() => setEditing(true)}
                >
                  {t('Edit problem', 'प्रश्न बदलें')}
                </button>
              )}
            </div>
          )}
          {!locked && (
            <Photo
              assigned={!!work.task}
              hasLines={work.lines.some((l) => l.trim())}
              apply={(problem, lines) => {
                const existing = work.lines.some((l) => l.trim())
                  ? work.lines
                  : []
                change({
                  ...work,
                  problem: work.task ? work.problem : problem,
                  lines: lines?.length ? [...existing, ...lines] : work.lines,
                })
                setEditing(false)
              }}
            />
          )}
          {fixtureMode && !work.task && !dirty && !saved && editing && (
            <div className="samples flow">
              <strong>{t('Try a sample', 'नमूना आज़माएँ')}</strong>
              <div className="row wrap-actions">
                <button
                  type="button"
                  className="btn secondary"
                  disabled={!!busy}
                  onClick={() => run('linear')}
                >
                  {t('Linear', 'रैखिक')}
                </button>
                <button
                  type="button"
                  className="btn secondary"
                  disabled={!!busy}
                  onClick={() => run('quadratic')}
                >
                  {t('Quadratic', 'द्विघात')}
                </button>
              </div>
            </div>
          )}
        </section>
        <section className="panel flow">
          <h2 className="row">
            <PenLine />
            {t('Your working', 'आपका हल')}
          </h2>
          <p>
            {t(
              'Use one line per step. Press Enter to add a line.',
              'हर चरण नई पंक्ति में लिखें। पंक्ति जोड़ने के लिए Enter दबाएँ।',
            )}
          </p>
          <p className="text-sm muted">
            {fixtureMode
              ? t(
                  'Fixture checker verifies the Linear and Quadratic samples; other steps are marked unverified.',
                  'डेमो जाँच केवल रैखिक और द्विघात नमूने जाँचती है; अन्य चरण असत्यापित दिखेंगे।',
                )
              : t(
                  'Supported algebraic and physics transforms are checked by the backend; unsupported steps are marked unverified.',
                  'समर्थित गणित और भौतिकी चरण बैकएंड द्वारा जाँचे जाते हैं; असमर्थित चरण असत्यापित दिखेंगे।',
                )}
          </p>
          <Lines
            readOnly={locked}
            lines={work.lines}
            change={(lines) => change({ ...work, lines })}
            feedback={feedback}
          />
          {feedback?.status === 'correct' && (
            <div className="notice success" role="status">
              <CheckCheck />
              {t('These steps check out.', 'ये चरण सही हैं।')}
            </div>
          )}
          {feedback?.status === 'unsupported' && (
            <div className="notice" role="status">
              <Info />
              <span>
                {t(
                  'These steps could not be verified. No verdict was recorded.',
                  'इन चरणों की जाँच नहीं हो सकी। कोई निर्णय नहीं दिया गया।',
                )}
              </span>
            </div>
          )}
          <Failure error={error} />
          {busy && (
            <p className="loading-inline row text-sm muted" role="status">
              <LoaderCircle className="spin" />
              {t('Working…', 'प्रतीक्षा करें…')}
            </p>
          )}
          {!submitted && (
            <>
              <div className="row wrap-actions spread">
                <button
                  type="button"
                  className="btn primary"
                  disabled={!!busy || !complete || editing}
                  onClick={() => run('check')}
                >
                  <CheckCheck />
                  {feedback?.status === 'incorrect' && feedback.answerLocked
                    ? t('Next hint', 'अगला संकेत')
                    : t('Check steps', 'चरण जाँचें')}
                </button>
                {answer ? (
                  <div className="notice success answer-box" role="status">
                    <Unlock />
                    <span>{t('Answer', 'उत्तर')}</span>
                    <strong className="math">{answer}</strong>
                  </div>
                ) : (
                  <button
                    type="button"
                    className="btn secondary"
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
              {work.task && (
                <button
                  type="button"
                  className="btn secondary"
                  disabled={!!busy || !complete}
                  onClick={() => setConfirm(true)}
                >
                  <Send />
                  {t('Submit work', 'काम जमा करें')}
                </button>
              )}
            </>
          )}
        </section>
      </div>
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
