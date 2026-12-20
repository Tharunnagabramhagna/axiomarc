import { useMutation } from '@tanstack/react-query'
import {
  AlertCircle,
  LockKeyhole,
  Move,
  RotateCcw,
  ZoomIn,
  ZoomOut,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { useLocale } from '../../i18n/locale'
import { Failure } from '../../components/shared/States'
import {
  learningDnaApi,
  type GraphEvaluateData,
} from '../../services/api/learningDna'
import './learning_dna.css'

const SVG_W = 640
const SVG_H = 400

export function GraphStudio({
  attemptId,
  activeProblem,
  initialExpression = 'x^2 - 1',
}: {
  attemptId?: string | null
  activeProblem?: string | null
  initialExpression?: string
}) {
  const { t, lang } = useLocale()
  const [preset, setPreset] = useState<
    'quadratic' | 'linear' | 'trig' | 'custom'
  >('quadratic')
  const [paramA, setParamA] = useState(1)
  const [paramB, setParamB] = useState(0)
  const [paramC, setParamC] = useState(-1)
  const [customExpr, setCustomExpr] = useState(initialExpression)
  const [compareExpr, setCompareExpr] = useState('')
  const [xMin, setXMin] = useState(-8)
  const [xMax, setXMax] = useState(8)
  const [hovered, setHovered] = useState<{ x: number; y: number } | null>(null)
  const [data, setData] = useState<GraphEvaluateData | null>(null)

  const computedExpr =
    preset === 'quadratic'
      ? `${paramA}*x^2 + (${paramB})*x + (${paramC})`
      : preset === 'linear'
        ? `${paramA}*x + (${paramC})`
        : preset === 'trig'
          ? `sin(x)`
          : customExpr

  const evalGraph = useMutation({
    mutationFn: (exprs: { expression: string; label?: string }[]) =>
      learningDnaApi.evaluateGraph({
        expressions: exprs,
        xMin,
        xMax,
        samples: 220,
        attemptId: attemptId ?? null,
        activeProblem: activeProblem ?? null,
        language: lang,
      }),
    onSuccess: setData,
  })

  const isEquationInput = (raw: string) => {
    const stripped = raw
      .trim()
      .replace(/^[yY]\s*=\s*/, '')
      .replace(/^f\s*\(\s*x\s*\)\s*=\s*/i, '')
    return stripped.includes('=')
  }
  const hasEquationSyntax =
    isEquationInput(computedExpr) ||
    (compareExpr.trim().length > 0 && isEquationInput(compareExpr))

  useEffect(() => {
    if (hasEquationSyntax) return
    const list: { expression: string; label?: string }[] = [
      { expression: computedExpr, label: computedExpr },
    ]
    if (compareExpr.trim()) {
      list.push({ expression: compareExpr.trim(), label: compareExpr.trim() })
    }
    const timer = window.setTimeout(() => {
      evalGraph.mutate(list)
    }, 180)
    return () => window.clearTimeout(timer)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    computedExpr,
    compareExpr,
    xMin,
    xMax,
    lang,
    attemptId,
    hasEquationSyntax,
  ])

  const yMin = data?.yMin ?? -8
  const yMax = data?.yMax ?? 8

  const toSvgX = (x: number) => ((x - xMin) / (xMax - xMin)) * SVG_W
  const toSvgY = (y: number) => SVG_H - ((y - yMin) / (yMax - yMin)) * SVG_H

  const axisXZero = yMin <= 0 && yMax >= 0 ? toSvgY(0) : null
  const axisYZero = xMin <= 0 && xMax >= 0 ? toSvgX(0) : null

  function zoom(factor: number) {
    const cx = (xMin + xMax) / 2
    const half = Math.max(1, Math.min(50, ((xMax - xMin) / 2) * factor))
    setXMin(Number((cx - half).toFixed(2)))
    setXMax(Number((cx + half).toFixed(2)))
  }

  function pan(fraction: number) {
    const span = xMax - xMin
    const delta = span * fraction
    setXMin(Number(Math.max(-100, xMin + delta).toFixed(2)))
    setXMax(Number(Math.min(100, xMax + delta).toFixed(2)))
  }

  return (
    <div className="flow" style={{ gap: '12px' }}>
      <div className="row spread wrap-actions">
        <div className="row wrap-actions" style={{ gap: '6px' }}>
          {(
            [
              ['quadratic', t('Quadratic', 'द्विघात')],
              ['linear', t('Linear', 'रैखिक')],
              ['trig', t('Trig (sin)', 'त्रिकोणमिति (sin)')],
              ['custom', t('Custom', 'कस्टम')],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              className={
                'btn composer-mini-btn ' +
                (preset === key ? 'primary' : 'secondary')
              }
              onClick={() => {
                setPreset(key)
                if (key === 'custom') setCustomExpr(initialExpression)
              }}
            >
              {label}
            </button>
          ))}
        </div>
        <div className="row" style={{ gap: '4px' }}>
          <button
            type="button"
            className="btn ghost composer-mini-btn"
            aria-label={t('Pan left', 'बाएँ खिसकाएँ')}
            onClick={() => pan(-0.2)}
          >
            <Move /> ←
          </button>
          <button
            type="button"
            className="btn ghost composer-mini-btn"
            aria-label={t('Pan right', 'दाएँ खिसकाएँ')}
            onClick={() => pan(0.2)}
          >
            →
          </button>
          <button
            type="button"
            className="btn ghost composer-mini-btn"
            aria-label={t('Zoom in', 'ज़ूम इन')}
            onClick={() => zoom(0.75)}
          >
            <ZoomIn />
          </button>
          <button
            type="button"
            className="btn ghost composer-mini-btn"
            aria-label={t('Zoom out', 'ज़ूम आउट')}
            onClick={() => zoom(1.33)}
          >
            <ZoomOut />
          </button>
          <button
            type="button"
            className="btn ghost composer-mini-btn"
            aria-label={t('Reset view', 'दृश्य रीसेट करें')}
            onClick={() => {
              setXMin(-8)
              setXMax(8)
              setParamA(1)
              setParamB(0)
              setParamC(-1)
            }}
          >
            <RotateCcw />
          </button>
        </div>
      </div>

      {(preset === 'quadratic' || preset === 'linear') && (
        <div className="graph-slider-grid">
          <label className="graph-slider-item">
            <span>
              {preset === 'quadratic' ? 'a' : 'm'}: <strong>{paramA}</strong>
            </span>
            <input
              type="range"
              min={-5}
              max={5}
              step={0.5}
              value={paramA}
              onChange={(e) => setParamA(Number(e.target.value))}
            />
          </label>
          {preset === 'quadratic' && (
            <label className="graph-slider-item">
              <span>
                b: <strong>{paramB}</strong>
              </span>
              <input
                type="range"
                min={-6}
                max={6}
                step={0.5}
                value={paramB}
                onChange={(e) => setParamB(Number(e.target.value))}
              />
            </label>
          )}
          <label className="graph-slider-item">
            <span>
              {preset === 'quadratic' ? 'c' : 'b'}: <strong>{paramC}</strong>
            </span>
            <input
              type="range"
              min={-6}
              max={6}
              step={0.5}
              value={paramC}
              onChange={(e) => setParamC(Number(e.target.value))}
            />
          </label>
        </div>
      )}

      {preset === 'custom' && (
        <div className="row wrap-actions" style={{ gap: '10px' }}>
          <label style={{ flex: '1 1 200px' }}>
            {t('Function f(x)', 'फ़ंक्शन f(x)')}
            <input
              className="math"
              value={customExpr}
              placeholder="e.g. x^2 - 4, 2x + 3, tan(x)"
              onChange={(e) => setCustomExpr(e.target.value)}
            />
          </label>
        </div>
      )}

      <label style={{ maxWidth: '340px' }}>
        {t('Compare with g(x) (optional)', 'g(x) से तुलना करें (वैकल्पिक)')}
        <input
          className="math"
          value={compareExpr}
          placeholder="e.g. x + 1"
          onChange={(e) => setCompareExpr(e.target.value)}
        />
      </label>

      {hasEquationSyntax ? (
        <div className="notice warning" role="alert">
          <AlertCircle />
          <span>
            {t(
              "Enter an explicit function like '2x + 3', 'x^2 - 4', or 'sin(x)' rather than an equation with '='.",
              "समीकरण ('=') के बजाय स्पष्ट फ़ंक्शन लिखें, जैसे '2x + 3', 'x^2 - 4', या 'sin(x)'।",
            )}
          </span>
        </div>
      ) : (
        <Failure error={evalGraph.error} />
      )}

      {data?.status === 'blocked_answer_lock' ? (
        <div className="notice warning" role="alert">
          <LockKeyhole />
          <span>{data.message}</span>
        </div>
      ) : (
        <figure className="flow" style={{ gap: '8px', margin: 0 }}>
          <div className="graph-svg-wrap">
            <svg
              viewBox={`0 0 ${SVG_W} ${SVG_H}`}
              className="graph-svg"
              role="img"
              aria-label={
                data?.accessibleDescription ||
                t('Interactive mathematical graph', 'इंटरैक्टिव गणितीय ग्राफ़')
              }
              onMouseMove={(e) => {
                const rect = e.currentTarget.getBoundingClientRect()
                const px = (e.clientX - rect.left) / rect.width
                const py = (e.clientY - rect.top) / rect.height
                setHovered({
                  x: Number((xMin + px * (xMax - xMin)).toFixed(2)),
                  y: Number((yMax - py * (yMax - yMin)).toFixed(2)),
                })
              }}
              onMouseLeave={() => setHovered(null)}
            >
              {/* Subtle grid */}
              {Array.from({ length: 9 }).map((_, idx) => {
                const x = (idx / 8) * SVG_W
                const y = (idx / 8) * SVG_H
                return (
                  <g key={idx} opacity="0.22">
                    <line
                      x1={x}
                      y1={0}
                      x2={x}
                      y2={SVG_H}
                      stroke="currentColor"
                      strokeWidth="0.7"
                    />
                    <line
                      x1={0}
                      y1={y}
                      x2={SVG_W}
                      y2={y}
                      stroke="currentColor"
                      strokeWidth="0.7"
                    />
                  </g>
                )
              })}

              {/* Axes */}
              {axisXZero !== null && (
                <line
                  x1={0}
                  y1={axisXZero}
                  x2={SVG_W}
                  y2={axisXZero}
                  stroke="currentColor"
                  strokeWidth="1.6"
                  opacity="0.7"
                />
              )}
              {axisYZero !== null && (
                <line
                  x1={axisYZero}
                  y1={0}
                  x2={axisYZero}
                  y2={SVG_H}
                  stroke="currentColor"
                  strokeWidth="1.6"
                  opacity="0.7"
                />
              )}

              {/* Curves */}
              {data?.curves.map((curve, ci) =>
                curve.segments.map((seg, si) => {
                  const d = seg
                    .map(
                      (pt, pi) =>
                        `${pi === 0 ? 'M' : 'L'} ${toSvgX(pt.x).toFixed(1)} ${toSvgY(pt.y).toFixed(1)}`,
                    )
                    .join(' ')
                  return (
                    <path
                      key={`${ci}-${si}`}
                      d={d}
                      fill="none"
                      stroke={curve.color}
                      strokeWidth="2.6"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                    />
                  )
                }),
              )}

              {/* Roots & Intersections ONLY when NOT answer-locked */}
              {!data?.answerLocked &&
                data?.roots.map((pt, i) => (
                  <circle
                    key={`r-${i}`}
                    cx={toSvgX(pt.x)}
                    cy={toSvgY(pt.y)}
                    r="5"
                    fill="#10b981"
                    stroke="#ffffff"
                    strokeWidth="1.5"
                  />
                ))}
              {!data?.answerLocked &&
                data?.intersections.map((pt, i) => (
                  <circle
                    key={`i-${i}`}
                    cx={toSvgX(pt.x)}
                    cy={toSvgY(pt.y)}
                    r="5.5"
                    fill="#f59e0b"
                    stroke="#ffffff"
                    strokeWidth="1.5"
                  />
                ))}
            </svg>
          </div>
          <figcaption className="row spread wrap-actions text-sm muted">
            <span>{data?.accessibleDescription}</span>
            {hovered && (
              <span className="math">
                ({hovered.x}, {hovered.y})
              </span>
            )}
          </figcaption>
          {data?.answerLocked && (
            <div className="notice">
              <AlertCircle />
              <span className="text-sm">
                {t(
                  'Root markers and intersections are hidden while an active problem is answer-locked.',
                  'सक्रिय समस्या लॉक रहने के दौरान मूल और प्रतिच्छेदन बिंदु छिपे रहते हैं।',
                )}
              </span>
            </div>
          )}
          {!data?.answerLocked &&
            ((data?.roots.length ?? 0) > 0 ||
              (data?.intersections.length ?? 0) > 0) && (
              <div className="row wrap-actions text-sm" style={{ gap: '12px' }}>
                {data && data.roots.length > 0 && (
                  <span>
                    <strong>{t('Roots', 'मूल')}:</strong>{' '}
                    {data.roots.map((r) => `(${r.x}, 0)`).join(', ')}
                  </span>
                )}
                {data && data.intersections.length > 0 && (
                  <span>
                    <strong>{t('Intersections', 'प्रतिच्छेदन')}:</strong>{' '}
                    {data.intersections
                      .map((p) => `(${p.x}, ${p.y})`)
                      .join(', ')}
                  </span>
                )}
              </div>
            )}
        </figure>
      )}
    </div>
  )
}
