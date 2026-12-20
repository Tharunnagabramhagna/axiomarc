import {
  AlertTriangle,
  Camera,
  ImageUp,
  LoaderCircle,
  PenLine,
  Plus,
  Sparkles,
  Trash2,
} from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import {
  study,
  type ExtractedLineItem,
  type Transcription,
} from '../../services/api/study'
import { Dialog, Failure } from '../../components/shared/States'
import { useLocale } from '../../i18n/locale'
import { ApiError, fixtureMode } from '../../services/api/http'

type Props = {
  assigned: boolean
  hasLines: boolean
  disabled?: boolean
  openSignal?: number
  onDraftSteps?: (() => void) | undefined
  onTypeManually?: (() => void) | undefined
  apply: (problem: string, lines?: string[]) => void
}

export function Photo({
  assigned,
  hasLines,
  disabled,
  openSignal = 0,
  onDraftSteps,
  onTypeManually,
  apply,
}: Props) {
  const { t } = useLocale()
  const [photo, setPhoto] = useState<{ file: File; url: string }>()
  const [invalid, setInvalid] = useState(false)
  const [menuOpen, setMenuOpen] = useState(false)
  const generation = useRef(0)
  const wrapRef = useRef<HTMLDivElement>(null)
  const triggerRef = useRef<HTMLButtonElement>(null)
  const menuRef = useRef<HTMLDivElement>(null)
  const lastSignal = useRef(openSignal)

  useEffect(
    () => () => {
      if (photo) URL.revokeObjectURL(photo.url)
    },
    [photo],
  )

  useEffect(() => {
    if (openSignal > lastSignal.current) {
      lastSignal.current = openSignal
      setMenuOpen(true)
    }
  }, [openSignal])

  useEffect(() => {
    if (!menuOpen) return
    const raf = requestAnimationFrame(() => {
      const items =
        menuRef.current?.querySelectorAll<HTMLElement>('[role="menuitem"]')
      const firstVisible = Array.from(items ?? []).find(
        (el) => el.offsetParent !== null,
      )
      firstVisible?.focus()
    })
    function onPointerDown(e: PointerEvent) {
      if (!wrapRef.current?.contains(e.target as Node)) {
        setMenuOpen(false)
      }
    }
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === 'Escape') {
        e.preventDefault()
        setMenuOpen(false)
        triggerRef.current?.focus()
        return
      }
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        const items = Array.from(
          menuRef.current?.querySelectorAll<HTMLElement>('[role="menuitem"]') ??
            [],
        ).filter((el) => el.offsetParent !== null)
        if (!items.length) return
        e.preventDefault()
        const idx = items.indexOf(document.activeElement as HTMLElement)
        const delta = e.key === 'ArrowDown' ? 1 : -1
        const next = (idx + delta + items.length) % items.length
        items[next]?.focus()
      }
    }
    window.addEventListener('pointerdown', onPointerDown)
    window.addEventListener('keydown', onKeyDown)
    return () => {
      cancelAnimationFrame(raf)
      window.removeEventListener('pointerdown', onPointerDown)
      window.removeEventListener('keydown', onKeyDown)
    }
  }, [menuOpen])

  async function pick(file?: File) {
    setMenuOpen(false)
    if (!file) return
    const token = ++generation.current
    if (
      !['image/jpeg', 'image/png', 'image/webp'].includes(file.type) ||
      file.size > 8 * 1024 * 1024 ||
      !file.size
    ) {
      setInvalid(true)
      return
    }
    const url = URL.createObjectURL(file)
    try {
      const img = new Image()
      img.src = url
      await img.decode()
      if (!img.naturalHeight || !img.naturalWidth) throw Error()
      if (token !== generation.current) {
        URL.revokeObjectURL(url)
        return
      }
      setInvalid(false)
      setPhoto({ file, url })
    } catch {
      URL.revokeObjectURL(url)
      setInvalid(true)
    }
  }

  function close() {
    generation.current++
    setPhoto(undefined)
    setInvalid(false)
  }

  function renderPickInputs(inMenu: boolean) {
    return [false, true].map((camera) => (
      <label
        key={String(camera)}
        role={inMenu ? 'menuitem' : undefined}
        tabIndex={inMenu ? 0 : undefined}
        className={
          (inMenu ? 'attach-item upload' : 'btn secondary upload') +
          (camera ? ' camera' : '')
        }
        onKeyDown={(e) => {
          if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault()
            e.currentTarget.querySelector('input')?.click()
          }
        }}
      >
        {camera ? <Camera /> : <ImageUp />}
        <span>
          {camera
            ? t('Take Photo', 'फ़ोटो लें')
            : t('Upload Image', 'फ़ोटो अपलोड करें')}
        </span>
        <input
          type="file"
          accept="image/jpeg,image/png,image/webp"
          capture={camera ? 'environment' : undefined}
          onChange={(e) => {
            void pick(e.currentTarget.files?.[0])
            e.currentTarget.value = ''
          }}
        />
      </label>
    ))
  }

  const warning = invalid && (
    <p className="attach-alert error" role="alert">
      {t(
        'Choose a valid JPEG, PNG or WebP image up to 8 MB.',
        '8 MB तक की सही JPEG, PNG या WebP फ़ोटो चुनें।',
      )}
    </p>
  )

  return (
    <div ref={wrapRef} className="attach-wrap">
      <button
        ref={triggerRef}
        type="button"
        className={'composer-plus' + (menuOpen ? ' open' : '')}
        disabled={disabled}
        aria-haspopup="menu"
        aria-expanded={menuOpen}
        aria-label={t('Attach image or steps', 'फ़ोटो या चरण जोड़ें')}
        onClick={() => {
          setInvalid(false)
          setMenuOpen((o) => !o)
        }}
      >
        <Plus />
      </button>

      {menuOpen && (
        <div
          ref={menuRef}
          role="menu"
          className="attach-popover"
          aria-label={t('Attachment options', 'संलग्नक विकल्प')}
        >
          {renderPickInputs(true)}
          {onDraftSteps && (
            <button
              type="button"
              role="menuitem"
              className="attach-item"
              onClick={() => {
                setMenuOpen(false)
                onDraftSteps()
              }}
            >
              <PenLine />
              <span>{t('Write working steps', 'पहले हल के चरण लिखें')}</span>
            </button>
          )}
        </div>
      )}

      {!photo && warning}

      {photo && (
        <Dialog
          title={t('Review photo', 'फ़ोटो जाँचें')}
          className="photo-review-dialog"
          close={close}
        >
          <div className="photo-review-layout">
            <div className="photo-review-media flow">
              <img
                className="preview"
                alt={t('Selected photo', 'चुनी गई फ़ोटो')}
                src={photo.url}
              />
              <div className="row wrap-actions">
                {renderPickInputs(false)}
                <button type="button" className="btn ghost" onClick={close}>
                  <Trash2 />
                  {t('Remove attachment', 'फ़ोटो हटाएँ')}
                </button>
              </div>
              {warning}
            </div>
            <div className="photo-review-editor flow">
              <Review
                key={photo.url}
                file={photo.file}
                assigned={assigned}
                hasLines={hasLines}
                onTypeManually={() => {
                  close()
                  onTypeManually?.()
                }}
                apply={(problem, lines) => {
                  apply(problem, lines)
                  close()
                }}
              />
            </div>
          </div>
        </Dialog>
      )}
    </div>
  )
}

function toLineItems(data: Transcription): ExtractedLineItem[] {
  if (data.lineItems && data.lineItems.length > 0) {
    return data.lineItems
  }
  return data.lines.map((text, idx) => ({
    id: `line-${idx + 1}`,
    lineNumber: idx + 1,
    text,
    uncertain: false,
    uncertainSymbols: [],
    reason: null,
  }))
}

function Review({
  file,
  assigned,
  hasLines,
  onTypeManually,
  apply,
}: {
  file: File
  assigned: boolean
  hasLines: boolean
  onTypeManually: () => void
  apply: (problem: string, lines?: string[]) => void
}) {
  const { t } = useLocale()
  const [data, setData] = useState<Transcription>()
  const [items, setItems] = useState<ExtractedLineItem[]>([])
  const [include, setInclude] = useState(assigned || !hasLines)
  const [error, setError] = useState<unknown>()
  const [pending, setPending] = useState(false)
  const controller = useRef<AbortController | null>(null)
  useEffect(() => () => controller.current?.abort(), [])

  async function extract() {
    if (pending) return
    setError(null)
    setPending(true)
    controller.current = new AbortController()
    try {
      const result = await study.extract(file, controller.current.signal)
      setData(result)
      setItems(toLineItems(result))
    } catch (err) {
      setError(err instanceof Error ? err : new ApiError('failed'))
    } finally {
      setPending(false)
    }
  }

  function updateItem(idx: number, nextText: string) {
    setItems((prev) =>
      prev.map((item, i) => (i === idx ? { ...item, text: nextText } : item)),
    )
  }

  function addItemAfter(idx: number) {
    setItems((prev) => {
      const next = prev.slice()
      next.splice(idx + 1, 0, {
        id: `manual-${Date.now()}-${idx + 2}`,
        lineNumber: idx + 2,
        text: '',
        uncertain: false,
        uncertainSymbols: [],
        reason: null,
      })
      return next.map((item, n) => ({ ...item, lineNumber: n + 1 }))
    })
  }

  function removeItem(idx: number) {
    setItems((prev) =>
      prev
        .filter((_, i) => i !== idx)
        .map((item, n) => ({ ...item, lineNumber: n + 1 })),
    )
  }

  if (!data)
    return (
      <>
        {fixtureMode && (
          <p className="text-sm muted">
            {t(
              'Sample transcription only. Upload a synthetic image.',
              'केवल नमूना पाठ। काल्पनिक फ़ोटो ही अपलोड करें।',
            )}
          </p>
        )}
        <Failure error={error} />
        {!!error && (
          <div className="notice" role="status">
            <div className="flow" style={{ gap: '8px' }}>
              <span className="text-sm">
                {t(
                  'Unreadable or timed-out photos are never marked wrong. Retake or upload a clearer photo, or type your working manually.',
                  'अस्पष्ट या समय-सीमा समाप्त फ़ोटो को गलत नहीं माना जाता। साफ़ फ़ोटो दोबारा लें या अपलोड करें, अथवा हल हाथ से लिखें।',
                )}
              </span>
              <div className="row wrap-actions">
                <button
                  type="button"
                  className="btn secondary composer-mini-btn"
                  onClick={onTypeManually}
                >
                  <PenLine />
                  {t('Type manually', 'हाथ से लिखें')}
                </button>
              </div>
            </div>
          </div>
        )}
        {pending ? (
          <p className="loading-inline row" role="status">
            <LoaderCircle className="spin" />
            <span>
              {t(
                'Analyzing image & structuring your steps…',
                'फ़ोटो का विश्लेषण कर चरण व्यवस्थित किए जा रहे हैं…',
              )}
            </span>
          </p>
        ) : (
          <button type="button" className="btn primary" onClick={extract}>
            <Sparkles />
            {error
              ? t('Try extraction again', 'फिर से पाठ पढ़ें')
              : t('Extract text', 'पाठ पढ़ें')}
          </button>
        )}
      </>
    )

  const editedLines = items.map((item) => item.text.trim()).filter(Boolean)
  const hasPerLineFlags = items.some((item) => item.uncertain)

  return (
    <>
      {!assigned && (
        <>
          {!hasPerLineFlags && data.uncertain.length > 0 && (
            <p className="text-sm">
              {t('Check unclear symbols', 'अस्पष्ट चिह्न जाँचें')} ·{' '}
              {data.uncertain.map((s, i) => (
                <mark key={i}>{s}</mark>
              ))}
            </p>
          )}
          <label>
            {t('Extracted problem', 'फ़ोटो का प्रश्न')}
            <textarea
              className="math"
              rows={2}
              value={data.problem}
              onChange={(e) => setData({ ...data, problem: e.target.value })}
            />
          </label>
          {items.length > 0 && (
            <label className="row">
              <input
                type="checkbox"
                checked={include}
                onChange={(e) => setInclude(e.target.checked)}
              />
              {t('Append extracted steps', 'फ़ोटो के चरण जोड़ें')}
            </label>
          )}
        </>
      )}
      {include && (
        <div className="flow" style={{ gap: '10px' }}>
          <div className="row spread">
            <span className="text-sm" style={{ fontWeight: 650 }}>
              {t('Extracted steps', 'फ़ोटो के चरण')}
            </span>
            <button
              type="button"
              className="btn ghost composer-mini-btn"
              onClick={() => addItemAfter(items.length - 1)}
            >
              <Plus />
              {t('Add line', 'पंक्ति जोड़ें')}
            </button>
          </div>
          <ol className="extracted-lines-list">
            {items.map((item, idx) => (
              <li
                key={item.id}
                className={
                  'extracted-line-row' + (item.uncertain ? ' uncertain' : '')
                }
              >
                <div className="row" style={{ gap: '8px' }}>
                  <span className="number">{idx + 1}</span>
                  <input
                    className="math"
                    aria-label={
                      t('Extracted line ', 'निकाली गई पंक्ति ') + (idx + 1)
                    }
                    value={item.text}
                    onChange={(e) => updateItem(idx, e.target.value)}
                  />
                  <button
                    type="button"
                    className="icon"
                    disabled={items.length <= 1}
                    aria-label={
                      t('Remove extracted line ', 'निकाली गई पंक्ति हटाएँ ') +
                      (idx + 1)
                    }
                    onClick={() => removeItem(idx)}
                  >
                    <Trash2 />
                  </button>
                </div>
                {item.uncertain && (
                  <p className="extracted-line-flag" role="note">
                    <AlertTriangle />
                    <span>
                      {t('Review line ', 'पंक्ति जाँचें ')}
                      {idx + 1}
                      {item.uncertainSymbols.length > 0 && (
                        <>
                          {' · '}
                          {item.uncertainSymbols.map((sym, si) => (
                            <mark key={si}>{sym}</mark>
                          ))}
                        </>
                      )}
                      {item.reason ? ` · ${item.reason}` : ''}
                    </span>
                  </p>
                )}
              </li>
            ))}
          </ol>
        </div>
      )}
      <button
        type="button"
        className="btn primary"
        disabled={assigned ? editedLines.length === 0 : !data.problem.trim()}
        onClick={() => apply(data.problem, include ? editedLines : undefined)}
      >
        {t('Confirm text', 'पाठ की पुष्टि करें')}
      </button>
    </>
  )
}
