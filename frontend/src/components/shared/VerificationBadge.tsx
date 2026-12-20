import {
  AlertTriangle,
  CheckCircle2,
  HelpCircle,
  LockKeyhole,
  ShieldAlert,
  Sparkles,
  XCircle,
} from 'lucide-react'
import { useLocale } from '../../i18n/locale'

export function VerificationBadge({
  provenance,
  compact = false,
}: {
  provenance: string | null | undefined
  compact?: boolean
}) {
  const { t } = useLocale()
  const key = provenance || 'needs_clarification'

  const meta: Record<
    string,
    { label: string; cls: string; icon: typeof CheckCircle2 }
  > = {
    sympy_verified: {
      label: t('Verified by SymPy', 'SymPy द्वारा सत्यापित'),
      cls: 'verified-badge ok',
      icon: CheckCircle2,
    },
    partially_verified: {
      label: t('Partially Verified', 'आंशिक सत्यापित'),
      cls: 'verified-badge warn',
      icon: AlertTriangle,
    },
    incorrect_step: {
      label: t('Incorrect Step Detected', 'गलत चरण मिला'),
      cls: 'verified-badge err',
      icon: XCircle,
    },
    gemini_explanation: {
      label: t('Gemini Explanation', 'Gemini व्याख्या'),
      cls: 'verified-badge ai',
      icon: Sparkles,
    },
    needs_clarification: {
      label: t('Needs Clarification', 'स्पष्टीकरण आवश्यक'),
      cls: 'verified-badge neutral',
      icon: HelpCircle,
    },
    verification_unavailable: {
      label: t('Verification Unavailable', 'सत्यापन उपलब्ध नहीं'),
      cls: 'verified-badge neutral',
      icon: ShieldAlert,
    },
    answer_locked: {
      label: t('Answer Locked', 'उत्तर लॉक है'),
      cls: 'verified-badge lock',
      icon: LockKeyhole,
    },
  }

  const info = meta[key] ?? {
    label: t('Needs Clarification', 'स्पष्टीकरण आवश्यक'),
    cls: 'verified-badge neutral',
    icon: HelpCircle,
  }
  const Icon = info.icon
  return (
    <span className={info.cls + (compact ? ' compact' : '')}>
      <Icon aria-hidden="true" />
      <span>{info.label}</span>
    </span>
  )
}
