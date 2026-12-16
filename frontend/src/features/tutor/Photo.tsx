import { Camera, ImageUp } from 'lucide-react'
import { useEffect, useState, useRef } from 'react'
import { study, type Transcription } from '../../services/api/study'
import { Dialog, Failure, Loading } from '../../components/shared/States'
import { useLocale } from '../../i18n/locale'
import { ApiError, fixtureMode } from '../../services/api/http'

type Props = {
  assigned: boolean
  hasLines: boolean
  apply: (problem: string, lines?: string[]) => void
}
export function Photo({ assigned, hasLines, apply }: Props) {
  const { t } = useLocale()
  const [photo, setPhoto] = useState<{ file: File; url: string }>()
  const [invalid, setInvalid] = useState(false)
  const generation = useRef(0)
  useEffect(
    () => () => {
      if (photo) URL.revokeObjectURL(photo.url)
    },
    [photo],
  )
  async function pick(file?: File) {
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
  const controls = (
    <div className="row wrap-actions">
      {[false, true].map((camera) => (
        <label
          key={String(camera)}
          className={'btn secondary upload' + (camera ? ' camera' : '')}
        >
          {camera ? <Camera /> : <ImageUp />}
          {camera
            ? t('Take Photo', 'फ़ोटो लें')
            : t('Upload Image', 'फ़ोटो अपलोड करें')}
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
      ))}
    </div>
  )
  const warning = invalid && (
    <p className="error" role="alert">
      {t(
        'Choose a valid JPEG, PNG or WebP image up to 8 MB.',
        '8 MB तक की सही JPEG, PNG या WebP फ़ोटो चुनें।',
      )}
    </p>
  )
  return photo ? (
    <Dialog title={t('Review photo', 'फ़ोटो जाँचें')} close={close}>
      <div className="flow">
        <img
          className="preview"
          alt={t('Selected photo', 'चुनी गई फ़ोटो')}
          src={photo.url}
        />
        {controls}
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
  ) : (
    <>
      {controls}
      {warning}
    </>
  )
}
function Review({ file, assigned, hasLines, apply }: Props & { file: File }) {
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
          <p>
            {t(
              'Sample transcription only. Upload a synthetic image.',
              'केवल नमूना पाठ। काल्पनिक फ़ोटो ही अपलोड करें।',
            )}
          </p>
        )}
        <Failure error={error} />
        {pending ? (
          <Loading />
        ) : (
          <button type="button" className="btn primary" onClick={extract}>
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
            <p>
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
