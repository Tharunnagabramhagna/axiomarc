import { useEffect, useId, useRef, type ReactNode } from 'react'
import { AlertCircle, LoaderCircle, X } from 'lucide-react'
import { useLocale } from '../../i18n/locale'
import { ApiError } from '../../services/api/http'

export function Loading() {
  const { t } = useLocale()
  return (
    <p className="loading" role="status">
      <LoaderCircle className="spin" />
      {t('Loading…', 'लोड हो रहा है…')}
    </p>
  )
}
export function Failure({
  error,
  retry,
}: {
  error: unknown
  retry?: () => void
}) {
  const { t } = useLocale()
  if (!error) return null
  const code = error instanceof ApiError ? error.code : 'failed'
  const messages = {
    offline: t(
      'Connection lost. Check your network and retry.',
      'कनेक्शन टूट गया। नेटवर्क जाँचें और फिर कोशिश करें।',
    ),
    timeout: t(
      'The request timed out. Check saved work before retrying.',
      'समय सीमा पूरी हो गई। दोबारा कोशिश से पहले सहेजा काम जाँचें।',
    ),
    credentials: t('Incorrect email or password.', 'ईमेल या पासवर्ड गलत है।'),
    expired: t(
      'Your session expired. Sign in again.',
      'सत्र समाप्त हो गया। फिर से साइन इन करें।',
    ),
    denied: t(
      'Access denied. This action is locked.',
      'अनुमति नहीं मिली। यह क्रिया बंद है।',
    ),
    invalid: t(
      'Unexpected response. Please retry.',
      'अमान्य जवाब मिला। फिर कोशिश करें।',
    ),
    unavailable: t(
      'This service is not connected yet.',
      'यह सेवा अभी उपलब्ध नहीं है।',
    ),
    unreadable: t(
      'Could not read this image. Try a clearer photo or type the text.',
      'फ़ोटो साफ़ नहीं है। दूसरी फ़ोटो लें या टाइप करें।',
    ),
    code: t(
      'Class code not found. Check with your teacher.',
      'कोड नहीं मिला। शिक्षक से पूछें।',
    ),
    conflict: t(
      'This item changed. Reopen it before saving again.',
      'यह काम बदल गया है। सहेजने से पहले फिर खोलें।',
    ),
    failed: t(
      'The request failed. Please try again.',
      'अनुरोध विफल रहा। फिर कोशिश करें।',
    ),
  }
  return (
    <div className="notice error" role="alert">
      <AlertCircle />
      <span>{messages[code]}</span>
      {retry && (
        <button type="button" className="link" onClick={retry}>
          {t('Retry', 'फिर कोशिश करें')}
        </button>
      )}
    </div>
  )
}
export function Dialog({
  title,
  close,
  children,
}: {
  title: string
  close: () => void
  children: ReactNode
}) {
  const ref = useRef<HTMLDialogElement>(null)
  const id = useId()
  const { t } = useLocale()
  useEffect(() => {
    const el = ref.current!
    el.showModal()
    return () => el.close()
  }, [])
  return (
    <dialog
      ref={ref}
      aria-labelledby={id}
      onCancel={(e) => {
        e.preventDefault()
        close()
      }}
    >
      <div className="row spread">
        <h2 id={id}>{title}</h2>
        <button
          type="button"
          className="icon"
          aria-label={t('Close', 'बंद करें')}
          onClick={close}
        >
          <X />
        </button>
      </div>
      {children}
    </dialog>
  )
}
