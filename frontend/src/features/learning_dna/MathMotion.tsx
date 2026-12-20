import { useMutation } from '@tanstack/react-query'
import {
  ChevronLeft,
  ChevronRight,
  Pause,
  Play,
  RotateCcw,
  Sparkles,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { useLocale } from '../../i18n/locale'
import { Failure } from '../../components/shared/States'
import { VerificationBadge } from '../../components/shared/VerificationBadge'
import {
  learningDnaApi,
  type MathMotionData,
} from '../../services/api/learningDna'
import './learning_dna.css'

export function MathMotion({
  problemText,
  steps,
  attemptId,
}: {
  problemText?: string
  steps?: string[]
  attemptId?: string | null
}) {
  const { t, lang, reducedMotion } = useLocale()
  const [data, setData] = useState<MathMotionData | null>(null)
  const [frameIdx, setFrameIdx] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [speed, setSpeed] = useState<0.5 | 1 | 1.5 | 2>(1)

  const build = useMutation({
    mutationFn: (useIllustrativePreset: boolean) =>
      learningDnaApi.buildMotion({
        problemText: problemText?.trim() || '3x + 2 = 14',
        steps: useIllustrativePreset
          ? []
          : (steps ?? []).filter((s) => s.trim()),
        attemptId: attemptId ?? null,
        useIllustrativePreset,
        language: lang,
      }),
    onSuccess: (res) => {
      setData(res)
      setFrameIdx(0)
      setPlaying(false)
    },
  })

  useEffect(() => {
    build.mutate(!(steps && steps.some((s) => s.trim())))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [problemText, attemptId, lang])

  useEffect(() => {
    if (!playing || !data || data.frames.length <= 1) return
    const delay = reducedMotion ? 1600 : Math.round(1400 / speed)
    const id = window.setInterval(() => {
      setFrameIdx((prev) => {
        if (prev + 1 >= data.frames.length) {
          setPlaying(false)
          return prev
        }
        return prev + 1
      })
    }, delay)
    return () => window.clearInterval(id)
  }, [playing, data, speed, reducedMotion])

  const frames = data?.frames ?? []
  const active = frames[frameIdx]

  return (
    <div className="flow" style={{ gap: '12px' }}>
      <div className="row spread wrap-actions">
        <div className="row wrap-actions" style={{ gap: '8px' }}>
          <VerificationBadge
            provenance={data?.verificationState ?? 'needs_clarification'}
          />
          {data?.isIllustrative && (
            <span className="status-pill">
              {t('Illustrative example', 'उदाहरण एनीमेशन')}
            </span>
          )}
        </div>
        <button
          type="button"
          className="btn secondary composer-mini-btn"
          disabled={build.isPending}
          onClick={() => build.mutate(true)}
        >
          <Sparkles />
          {t('Load safe example', 'सुरक्षित उदाहरण लोड करें')}
        </button>
      </div>

      {data?.notice && <p className="text-sm muted">{data.notice}</p>}
      <Failure error={build.error} />

      {active && (
        <div className="motion-stage" role="region" aria-live="polite">
          <div className="row spread wrap-actions">
            <span className="intent-pill">
              {t('Step', 'चरण')} {frameIdx + 1} / {frames.length} ·{' '}
              {active.operationLabel}
            </span>
            <span className="status-pill">
              {active.status === 'incorrect'
                ? t('Invalid step', 'गलत चरण')
                : active.status === 'stopped_locked'
                  ? t('Stopped', 'रोका गया')
                  : active.status === 'unverified'
                    ? t('Unverified', 'असत्यापित')
                    : t('Valid', 'मान्य')}
            </span>
          </div>
          <div
            className={
              'motion-expr math' + (active.status === 'incorrect' ? ' err' : '')
            }
          >
            {active.expression}
          </div>
          <p className="text-sm">{active.explanation}</p>
          {active.highlightHint && (
            <p className="text-sm" style={{ color: 'var(--accent)' }}>
              {active.highlightHint}
            </p>
          )}

          <div className="row wrap-actions" style={{ gap: '8px' }}>
            <button
              type="button"
              className="btn secondary composer-mini-btn"
              disabled={frameIdx <= 0}
              onClick={() => {
                setPlaying(false)
                setFrameIdx((i) => Math.max(0, i - 1))
              }}
            >
              <ChevronLeft />
              {t('Prev', 'पिछला')}
            </button>
            <button
              type="button"
              className="btn primary composer-mini-btn"
              disabled={frames.length <= 1}
              onClick={() => {
                if (frameIdx >= frames.length - 1) setFrameIdx(0)
                setPlaying((p) => !p)
              }}
            >
              {playing ? <Pause /> : <Play />}
              {playing ? t('Pause', 'रोकें') : t('Play', 'चलाएँ')}
            </button>
            <button
              type="button"
              className="btn secondary composer-mini-btn"
              disabled={frameIdx + 1 >= frames.length}
              onClick={() => {
                setPlaying(false)
                setFrameIdx((i) => Math.min(frames.length - 1, i + 1))
              }}
            >
              {t('Next', 'अगला')}
              <ChevronRight />
            </button>
            <button
              type="button"
              className="btn ghost composer-mini-btn"
              onClick={() => {
                setPlaying(false)
                setFrameIdx(0)
              }}
            >
              <RotateCcw />
              {t('Replay', 'दोहराएँ')}
            </button>
            <label className="row text-sm" style={{ gap: '6px' }}>
              <span>{t('Speed', 'गति')}</span>
              <select
                className="teaching-mode-select"
                style={{ minWidth: '72px' }}
                value={speed}
                onChange={(e) =>
                  setSpeed(Number(e.target.value) as 0.5 | 1 | 1.5 | 2)
                }
              >
                <option value={0.5}>0.5×</option>
                <option value={1}>1×</option>
                <option value={1.5}>1.5×</option>
                <option value={2}>2×</option>
              </select>
            </label>
          </div>
        </div>
      )}

      {/* Accessible static full-step representation */}
      {frames.length > 0 && (
        <div style={{ overflowX: 'auto' }}>
          <table className="motion-table">
            <thead>
              <tr>
                <th>#</th>
                <th>{t('Expression', 'व्यंजक')}</th>
                <th>{t('Transformation', 'रूपांतरण')}</th>
                <th>{t('Status', 'स्थिति')}</th>
              </tr>
            </thead>
            <tbody>
              {frames.map((fr, idx) => (
                <tr
                  key={`${fr.stepNumber}-${idx}`}
                  className={idx === frameIdx ? 'active-row' : undefined}
                >
                  <td>{idx + 1}</td>
                  <td className="math">{fr.expression}</td>
                  <td>{fr.operationLabel}</td>
                  <td>{fr.status}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
