import {
  Camera,
  ImageUp,
  LoaderCircle,
  PenLine,
  Plus,
  Sparkles,
  Trash2,
} from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { study, type Transcription } from '../../services/api/study'
import { Dialog, Failure } from '../../components/shared/States'
import { useLocale } from '../../i18n/locale'
import { ApiError, fixtureMode } from '../../services/api/http'

type Props = {
  assigned: boolean
  hasLines: boolean
  disabled?: boolean
  openSignal?: number
  onDraftSteps?: (() => void) | undefined
  apply: (problem: string, lines?: string[]) => void
}

export function Photo({
  assigned,
  hasLines,
  disabled,
  openSignal = 0,
  onDraftSteps,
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
        <Dialog title={t('Review photo', 'फ़ोटो जाँचें')} close={close}>
          <div className="flow">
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
            <Review
              key={photo.url}
              file={photo.file}
              assigned={assigned}
              hasLines={hasLines}
              apply={(problem, lines) => {
                apply(problem, lines)
                close()
              }}
            />
          </div>
        </Dialog>
      )}
    </div>
  )
}

function Review({
  file,
  assigned,
  hasLines,
  apply,
}: {
  file: File
  assigned: boolean
  hasLines: boolean
  apply: (problem: string, lines?: string[]) => void
}) {
  const { t } = useLocale()
  const [data, setData] = useState<Transcription>()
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
      setData(await study.extract(file, controller.current.signal))
    } catch (err) {
      setError(err instanceof Error ? err : new ApiError('failed'))
    } finally {
      setPending(false)
    }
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
        {pending ? (
          <p className="loading-inline row" role="status">
            <LoaderCircle className="spin" />
            <span>
              {t('Extracting problem text…', 'फ़ोटो से पाठ पढ़ा जा रहा है…')}
            </span>
          </p>
        ) : (
          <button type="button" className="btn primary" onClick={extract}>
            <Sparkles />
            {t('Extract text', 'पाठ पढ़ें')}
          </button>
        )}
      </>
    )

  return (
    <>
      {!assigned && (
        <>
          {data.uncertain.length > 0 && (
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
              value={data.problem}
              onChange={(e) => setData({ ...data, problem: e.target.value })}
            />
          </label>
          {data.lines.length > 0 && (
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
        <label>
          {t('Extracted steps', 'फ़ोटो के चरण')}
          <textarea
            value={data.lines.join('\n')}
            onChange={(e) =>
              setData({ ...data, lines: e.target.value.split('\n') })
            }
          />
        </label>
      )}
      <button
        type="button"
        className="btn primary"
        disabled={
          assigned ? !data.lines.some((l) => l.trim()) : !data.problem.trim()
        }
        onClick={() =>
          apply(
            data.problem,
            include ? data.lines.filter((l) => l.trim()) : undefined,
          )
        }
      >
        {t('Confirm text', 'पाठ की पुष्टि करें')}
      </button>
    </>
  )
}
