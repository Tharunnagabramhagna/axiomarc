import { useEffect, useId, useRef, type ReactNode } from 'react'
import { AlertCircle, LoaderCircle, X } from 'lucide-react'
import { useLocale } from '../../i18n/locale'
import { ApiError } from '../../services/api/http'

export function Loading() {
  const { t } = useLocale()
  return (
    <div
      className="flow"
      role="status"
      aria-label={t('Loading…', 'लोड हो रहा है…')}
    >
      <div className="loading row">
        <LoaderCircle className="spin" />
        <span>{t('Loading…', 'लोड हो रहा है…')}</span>
      </div>
    </div>
  )
}

export function Skeleton({
  rows = 3,
  height = 18,
}: {
  rows?: number
  height?: number
}) {
  const { t } = useLocale()
  return (
    <div
      className="skeleton-stack"
      role="status"
      aria-label={t('Loading…', 'लोड हो रहा है…')}
    >
      {Array.from({ length: rows }, (_, i) => (
        <div
          key={i}
          className="skeleton"
          aria-hidden="true"
          style={{
            height: `${height}px`,
            width: i === rows - 1 && rows > 1 ? '68%' : '100%',
          }}
        />
      ))}
    </div>
  )
}

export function EmptyState({
  icon,
  title,
  description,
  action,
}: {
  icon: ReactNode
  title: string
  description?: string
  action?: ReactNode
}) {
  return (
    <div className="empty-state">
      <div className="tile-icon" aria-hidden="true">
        {icon}
      </div>
      <div className="flow" style={{ gap: '6px' }}>
        <h2>{title}</h2>
        {description && <p>{description}</p>}
      </div>
      {action}
    </div>
  )
}

export function PageHeader({
  eyebrow,
  title,
  subtitle,
  actions,
}: {
  eyebrow?: string
  title: string
  subtitle?: string
  actions?: ReactNode
}) {
  return (
    <div className="page-header">
      <div className="page-header-copy">
        {eyebrow && <span className="page-header-eyebrow">{eyebrow}</span>}
        <h1>{title}</h1>
        {subtitle && <p>{subtitle}</p>}
      </div>
      {actions && <div className="row wrap-actions">{actions}</div>}
    </div>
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
      'Access denied. You do not have permission for this action.',
      'अनुमति नहीं मिली। आपको इस कार्य की अनुमति नहीं है।',
    ),
    role_forbidden: t(
      'This action is not allowed for your current session role. If you signed into another account in another tab, refresh or switch accounts.',
      'आपके वर्तमान सत्र की भूमिका के लिए यह कार्य अनुमत नहीं है। यदि आपने किसी दूसरे टैब में अन्य खाते से साइन इन किया है, तो पृष्ठ रीफ़्रेश करें या खाता बदलें।',
    ),
    answer_locked: t(
      'The final answer is still locked. Complete 3 genuine attempts or the 3-step hint ladder first.',
      'अंतिम उत्तर अभी बंद है। पहले 3 वास्तविक प्रयास या 3-चरणीय संकेत श्रृंखला पूरी करें।',
    ),
    already_enrolled: t(
      'You are already enrolled in this class.',
      'आप पहले से ही इस कक्षा में जुड़े हुए हैं।',
    ),
    classroom_full: t(
      'This classroom is full. No seats are remaining.',
      'यह कक्षा भर चुकी है। कोई सीट उपलब्ध नहीं है।',
    ),
    enrollment_paused: t(
      'Enrollment for this class is currently paused by the teacher.',
      'शिक्षक ने अभी इस कक्षा में नया प्रवेश रोक रखा है।',
    ),
    capacity_below_enrollment: t(
      'Cannot reduce capacity below the current number of enrolled students.',
      'वर्तमान जुड़े छात्रों की संख्या से कम क्षमता नहीं रखी जा सकती।',
    ),
    rate_limited: t(
      'Too many requests. Please wait a moment and try again.',
      'बहुत अधिक अनुरोध। कृपया थोड़ा इंतज़ार करें और फिर कोशिश करें।',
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
    request_conflict: t(
      'This check request ID conflicted with a different step payload. Please try checking again.',
      'यह जाँच अनुरोध किसी भिन्न चरण डेटा से टकराया। कृपया फिर से जाँचें।',
    ),
    duplicate: t(
      'An account with this email already exists.',
      'इस ईमेल से पहले से एक खाता मौजूद है।',
    ),
    invalid_otp: t(
      'Incorrect verification code. Check your email and try again.',
      'सत्यापन कोड गलत है। अपना ईमेल जाँचें और फिर प्रयास करें।',
    ),
    challenge_expired: t(
      'Verification code expired or already used. Request a new code.',
      'सत्यापन कोड समाप्त हो गया है या उपयोग हो चुका है। नया कोड माँगें।',
    ),
    otp_max_attempts: t(
      'Too many incorrect verification attempts. Start a new code request.',
      'बहुत अधिक गलत प्रयास। कृपया नया कोड अनुरोध शुरू करें।',
    ),
    resend_cooldown: t(
      'Please wait before requesting another verification code.',
      'कृपया नया सत्यापन कोड माँगने से पहले थोड़ा रुकें।',
    ),
    email_unavailable: t(
      'Email delivery is not configured on this server yet.',
      'इस सर्वर पर ईमेल डिलीवरी अभी कॉन्फ़िगर नहीं है।',
    ),
    recent_auth_required: t(
      'Confirm your current password (or sign in again) before changing security settings.',
      'सुरक्षा सेटिंग्स बदलने से पहले अपना वर्तमान पासवर्ड पुष्टि करें या फिर साइन इन करें।',
    ),
    cannot_unlink_last_auth: t(
      'Set a password or link another account before unlinking your only sign-in method.',
      'अपना एकमात्र साइन-इन तरीका हटाने से पहले पासवर्ड सेट करें या कोई अन्य खाता जोड़ें।',
    ),
    current_password_required: t(
      'Enter your current password to continue.',
      'जारी रखने के लिए अपना वर्तमान पासवर्ड दर्ज करें।',
    ),
    same_password: t(
      'Choose a new password that is different from your current password.',
      'वर्तमान पासवर्ड से अलग एक नया पासवर्ड चुनें।',
    ),
    oauth_not_configured: t(
      'This external sign-in provider is not configured yet.',
      'यह बाहरी साइन-इन सेवा अभी कॉन्फ़िगर नहीं है।',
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
  className,
  children,
}: {
  title: string
  close: () => void
  className?: string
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
      className={className}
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
