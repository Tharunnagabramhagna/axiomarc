import { useRef } from 'react'
import { CircleAlert, Lightbulb, Plus, Trash2 } from 'lucide-react'
import { BrandLogo } from '../../components/shared/BrandLogo'
import { useLocale } from '../../i18n/locale'
import type { Feedback } from '../../services/api/study'

type Props = {
  lines: string[]
  change: (lines: string[]) => void
  feedback: Feedback | undefined
  readOnly: boolean
  onFocusLine?: (index: number, el: HTMLInputElement | null) => void
}
function categoryLabel(
  category: string,
  t: (en: string, hi: string) => string,
) {
  if (category === 'SIGN_ERROR') return t('Sign error', 'चिह्न की गलती')
  if (category === 'UNIT_CONVERSION')
    return t('Unit conversion', 'इकाई परिवर्तन')
  if (category === 'DISTRIBUTION' || category === 'DISTRIBUTION_ERROR')
    return t('Distribution', 'वितरण नियम')
  return category
    .toLowerCase()
    .replaceAll('_', ' ')
    .replace(/\b\w/g, (c) => c.toUpperCase())
}
export function Lines({
  lines,
  change,
  feedback,
  readOnly,
  onFocusLine,
}: Props) {
  const { t } = useLocale()
  const inputs = useRef<(HTMLInputElement | null)[]>([])
  function focus(i: number) {
    requestAnimationFrame(() => inputs.current[i]?.focus())
  }
  function add(i: number) {
    const next = lines.slice()
    next.splice(i + 1, 0, '')
    change(next)
    focus(i + 1)
  }
  function remove(i: number) {
    change(lines.filter((_, idx) => i !== idx))
    focus(Math.min(i, lines.length - 2))
  }
  return (
    <div className="flow">
      <ol className="working">
        {lines.map((value, i) => {
          const wrong =
            feedback?.status === 'incorrect' &&
            feedback.firstWrongLine === i + 1
          return (
            <li key={i} className={wrong ? 'wrong' : ''}>
              <div className="row">
                <span className="number">{i + 1}</span>
                <input
                  className="math"
                  ref={(el) => {
                    inputs.current[i] = el
                  }}
                  aria-label={t('Line ', 'पंक्ति ') + (i + 1)}
                  aria-invalid={wrong}
                  aria-describedby={wrong ? 'hint' : undefined}
                  autoComplete="off"
                  spellCheck={false}
                  readOnly={readOnly}
                  placeholder={t('Write a step', 'चरण लिखें')}
                  value={value}
                  onFocus={(e) => onFocusLine?.(i, e.currentTarget)}
                  onKeyDown={(e) => {
                    if (e.nativeEvent.isComposing || readOnly) return
                    if (e.key === 'Enter') {
                      e.preventDefault()
                      add(i)
                    }
                    if (e.key === 'ArrowUp' && i > 0) focus(i - 1)
                    if (e.key === 'ArrowDown' && i < lines.length - 1)
                      focus(i + 1)
                  }}
                  onChange={(e) =>
                    change(lines.map((l, n) => (n === i ? e.target.value : l)))
                  }
                />
                {!readOnly && (
                  <button
                    type="button"
                    className="icon"
                    disabled={lines.length === 1}
                    onClick={() => remove(i)}
                    aria-label={t('Remove line ', 'पंक्ति हटाएँ ') + (i + 1)}
                  >
                    <Trash2 />
                  </button>
                )}
              </div>
              {wrong && (
                <div className="hint" id="hint" role="status">
                  <div className="tutor-turn-badge">
                    <span className="tutor-avatar" aria-hidden="true">
                      <BrandLogo variant="mark" alt="" />
                    </span>
                    <strong className="error row">
                      <CircleAlert />
                      {t('Revisit line ', 'पंक्ति जाँचें ')}
                      {i + 1}
                      {feedback.category
                        ? ' · ' + categoryLabel(feedback.category, t)
                        : ''}
                    </strong>
                  </div>
                  {feedback.explanation && <p>{feedback.explanation}</p>}
                  <div className="row">
                    <Lightbulb />
                    <span>{feedback.hint}</span>
                  </div>
                </div>
              )}
            </li>
          )
        })}
      </ol>
      {!readOnly && (
        <button
          type="button"
          className="btn secondary self-start"
          onClick={() => add(lines.length - 1)}
        >
          <Plus />
          {t('Add line', 'पंक्ति जोड़ें')}
        </button>
      )}
    </div>
  )
}
