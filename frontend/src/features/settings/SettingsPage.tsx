import { useMutation, useQuery } from '@tanstack/react-query'
import {
  AlertCircle,
  Camera,
  CheckCircle2,
  KeyRound,
  Link2,
  MailCheck,
  ShieldCheck,
  ShieldOff,
  Sparkles,
  Trash2,
  Unlink,
} from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { useLocale } from '../../i18n/locale'
import { Failure, PageHeader } from '../../components/shared/States'
import { fixtureMode } from '../../services/api/http'
import {
  changePassword,
  confirmDisableTwoStep,
  confirmEnableTwoStep,
  deleteAvatar,
  getAuthProviders,
  resendSettingsTwoStep,
  startDisableTwoStep,
  startEnableTwoStep,
  unlinkOAuthProvider,
  updateProfile,
  uploadAvatar,
  type Account,
  type OAuthProvider,
  type ThemePreference,
  type TwoStepToggleStart,
} from '../../services/api/session'

export function SettingsPage({
  account,
  accept,
  preferencesForm,
  oauthNotice,
}: {
  account: Account
  accept: (next: Account) => void
  preferencesForm: ReactNode
  oauthNotice?: string | null
}) {
  const { t, themeMode, setThemeMode, reducedMotion, setReducedMotion } =
    useLocale()
  const student = account.role === 'student'

  const providersQuery = useQuery({
    queryKey: ['auth-providers'],
    queryFn: ({ signal }) => getAuthProviders(signal),
  })
  const providers = providersQuery.data ?? {
    google: false,
    facebook: false,
    emailDelivery: false,
  }

  // Profile name & appearance
  const [displayName, setDisplayName] = useState(account.name)
  const [profileSaved, setProfileSaved] = useState('')
  const [avatarError, setAvatarError] = useState('')

  const saveProfile = useMutation({
    mutationFn: (payload: {
      name?: string
      theme?: ThemePreference
      reducedMotion?: boolean
    }) => updateProfile(payload),
    onSuccess: (updated) => {
      accept(updated)
      setThemeMode(updated.theme)
      setReducedMotion(updated.reducedMotion)
      setProfileSaved(t('Profile updated', 'प्रोफ़ाइल अपडेट की गई'))
    },
  })

  const avatarUpload = useMutation({
    mutationFn: uploadAvatar,
    onSuccess: (updated) => {
      setAvatarError('')
      accept(updated)
    },
  })

  const avatarDelete = useMutation({
    mutationFn: deleteAvatar,
    onSuccess: (updated) => {
      setAvatarError('')
      accept(updated)
    },
  })

  // Password section
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [revokeOtherSessions, setRevokeOtherSessions] = useState(true)
  const [pwdMessage, setPwdMessage] = useState('')
  const [pwdValidation, setPwdValidation] = useState('')

  const passwordMutation = useMutation({
    mutationFn: changePassword,
    onSuccess: (updated) => {
      accept(updated)
      setCurrentPassword('')
      setNewPassword('')
      setConfirmPassword('')
      setPwdValidation('')
      setPwdMessage(
        t(
          'Password updated. Other active sessions were signed out.',
          'पासवर्ड अपडेट हो गया। अन्य सक्रिय सत्र बंद कर दिए गए।',
        ),
      )
    },
  })

  // 2FA security section
  const [twoStepPwd, setTwoStepPwd] = useState('')
  const [twoStepChallenge, setTwoStepChallenge] = useState<
    (TwoStepToggleStart & { action: 'enable' | 'disable' }) | null
  >(null)
  const [otpCode, setOtpCode] = useState('')
  const [twoStepMessage, setTwoStepMessage] = useState('')

  const startEnable = useMutation({
    mutationFn: () =>
      startEnableTwoStep(
        account.hasPassword && twoStepPwd ? twoStepPwd : undefined,
      ),
    onSuccess: (ch) => {
      setTwoStepMessage('')
      setOtpCode('')
      setTwoStepChallenge({ ...ch, action: 'enable' })
    },
  })

  const startDisable = useMutation({
    mutationFn: () =>
      startDisableTwoStep(
        account.hasPassword && twoStepPwd ? twoStepPwd : undefined,
      ),
    onSuccess: (ch) => {
      setTwoStepMessage('')
      setOtpCode('')
      setTwoStepChallenge({ ...ch, action: 'disable' })
    },
  })

  const confirm2fa = useMutation({
    mutationFn: () => {
      if (!twoStepChallenge) throw new Error('Missing challenge')
      return twoStepChallenge.action === 'enable'
        ? confirmEnableTwoStep(twoStepChallenge.challengeId, otpCode)
        : confirmDisableTwoStep(twoStepChallenge.challengeId, otpCode)
    },
    onSuccess: (updated) => {
      accept(updated)
      setTwoStepPwd('')
      setOtpCode('')
      setTwoStepChallenge(null)
      setTwoStepMessage(
        updated.twoStepEnabled
          ? t(
              'Email 2-step verification is now active.',
              'ईमेल दो-चरणीय सत्यापन अब सक्रिय है।',
            )
          : t(
              'Email 2-step verification has been disabled.',
              'ईमेल दो-चरणीय सत्यापन बंद कर दिया गया है।',
            ),
      )
    },
  })

  const resend2fa = useMutation({
    mutationFn: () => {
      if (!twoStepChallenge) throw new Error('Missing challenge')
      return resendSettingsTwoStep(twoStepChallenge.challengeId)
    },
    onSuccess: (ch) => {
      if (twoStepChallenge) {
        setTwoStepChallenge({ ...ch, action: twoStepChallenge.action })
      }
    },
  })

  const unlinkOAuth = useMutation({
    mutationFn: (provider: OAuthProvider) => unlinkOAuthProvider(provider),
    onSuccess: accept,
  })

  const initials = (account.name.trim()[0] ?? 'A').toUpperCase()

  return (
    <div className="flow" style={{ maxWidth: '820px' }}>
      <PageHeader
        eyebrow={student ? t('Student', 'छात्र') : t('Teacher', 'शिक्षक')}
        title={t('Profile & settings', 'प्रोफ़ाइल और सेटिंग्स')}
        subtitle={t(
          'Manage your language, Liquid Glass appearance, profile avatar, password, and 2-step account security.',
          'अपनी भाषा, दृश्य थीम, प्रोफ़ाइल फ़ोटो, पासवर्ड और दो-चरणीय सुरक्षा प्रबंधित करें।',
        )}
      />

      {oauthNotice && (
        <div className="notice" role="status">
          <CheckCircle2 />
          <span>{oauthNotice}</span>
        </div>
      )}

      {/* Primary preferences form preserved for language preference workflows */}
      <section className="panel flow" aria-labelledby="pref-heading">
        <h2 id="pref-heading">{t('Language preference', 'भाषा वरीयता')}</h2>
        {preferencesForm}
      </section>

      {/* Profile & Avatar */}
      <section className="panel flow" aria-labelledby="avatar-heading">
        <div className="row spread">
          <div>
            <h2 id="avatar-heading">
              {t('Profile & avatar', 'प्रोफ़ाइल और अवतार')}
            </h2>
            {account.email && <p className="text-sm muted">{account.email}</p>}
          </div>
          <span className="badge">
            {account.role === 'teacher'
              ? t('Teacher account', 'शिक्षक खाता')
              : t('Student account', 'छात्र खाता')}
          </span>
        </div>

        <div
          className="row wrap-actions"
          style={{ gap: '16px', alignItems: 'center' }}
        >
          <div
            style={{
              width: '72px',
              height: '72px',
              borderRadius: '50%',
              overflow: 'hidden',
              background: 'var(--accent-soft)',
              color: 'var(--accent)',
              display: 'grid',
              placeItems: 'center',
              fontSize: '1.5rem',
              fontWeight: 700,
              flex: 'none',
              border: '2px solid var(--border-strong)',
            }}
          >
            {account.avatarUrl ? (
              <img
                src={account.avatarUrl}
                alt={t('Profile avatar', 'प्रोफ़ाइल फ़ोटो')}
                className="user-avatar-img"
              />
            ) : (
              <span aria-hidden="true">{initials}</span>
            )}
          </div>

          <div className="row wrap-actions" style={{ gap: '10px' }}>
            <label
              className="btn secondary upload"
              aria-disabled={fixtureMode || avatarUpload.isPending}
            >
              <Camera />
              <span>
                {avatarUpload.isPending
                  ? t('Uploading…', 'अपलोड हो रहा है…')
                  : t('Upload photo', 'फ़ोटो अपलोड करें')}
              </span>
              <input
                type="file"
                accept="image/png,image/jpeg,image/webp"
                disabled={fixtureMode || avatarUpload.isPending}
                onChange={(e) => {
                  const file = e.currentTarget.files?.[0]
                  e.currentTarget.value = ''
                  if (!file) return
                  if (
                    !['image/png', 'image/jpeg', 'image/webp'].includes(
                      file.type,
                    ) ||
                    file.size > 5 * 1024 * 1024
                  ) {
                    setAvatarError(
                      t(
                        'Select a PNG, JPEG, or WebP image under 5 MB.',
                        '5 MB से कम का PNG, JPEG या WebP चित्र चुनें।',
                      ),
                    )
                    return
                  }
                  setAvatarError('')
                  avatarUpload.mutate(file)
                }}
              />
            </label>
            {account.avatarUrl && (
              <button
                type="button"
                className="btn ghost"
                disabled={fixtureMode || avatarDelete.isPending}
                onClick={() => avatarDelete.mutate()}
              >
                <Trash2 />
                {t('Remove photo', 'फ़ोटो हटाएँ')}
              </button>
            )}
          </div>
        </div>
        {avatarError && (
          <p className="error" role="alert">
            {avatarError}
          </p>
        )}
        <Failure error={avatarUpload.error || avatarDelete.error} />

        <div
          className="row wrap-actions"
          style={{ gap: '12px', alignItems: 'flex-end' }}
        >
          <div style={{ flex: '1 1 240px', minWidth: 0 }}>
            <label htmlFor="settings-display-name">
              {t('Display name', 'प्रदर्शित नाम')}
            </label>
            <input
              id="settings-display-name"
              value={displayName}
              maxLength={150}
              onChange={(e) => {
                setProfileSaved('')
                setDisplayName(e.target.value)
              }}
            />
          </div>
          <button
            type="button"
            className="btn secondary"
            disabled={
              fixtureMode ||
              saveProfile.isPending ||
              !displayName.trim() ||
              displayName.trim() === account.name
            }
            onClick={() => saveProfile.mutate({ name: displayName.trim() })}
          >
            {t('Save name', 'नाम सहेजें')}
          </button>
        </div>

        {/* Appearance & motion */}
        <div className="flow" style={{ gap: '10px', paddingTop: '6px' }}>
          <label htmlFor="settings-theme">
            <Sparkles
              style={{
                display: 'inline',
                width: '15px',
                height: '15px',
                marginRight: '6px',
                verticalAlign: 'text-bottom',
              }}
            />
            {t('Theme appearance', 'थीम और दिखावट')}
          </label>
          <div className="row wrap-actions" style={{ gap: '10px' }}>
            {(['system', 'light', 'dark'] as const).map((modeOpt) => (
              <button
                key={modeOpt}
                type="button"
                className={
                  'btn ' + (themeMode === modeOpt ? 'primary' : 'secondary')
                }
                onClick={() => {
                  setThemeMode(modeOpt)
                  if (!fixtureMode) saveProfile.mutate({ theme: modeOpt })
                }}
              >
                {modeOpt === 'system'
                  ? t('System', 'सिस्टम')
                  : modeOpt === 'light'
                    ? t('Light', 'हल्की')
                    : t('Dark', 'गहरी')}
              </button>
            ))}
          </div>
          <label className="row choice">
            <input
              type="checkbox"
              checked={reducedMotion}
              onChange={(e) => {
                const next = e.currentTarget.checked
                setReducedMotion(next)
                if (!fixtureMode) saveProfile.mutate({ reducedMotion: next })
              }}
            />
            <span>
              {t('Reduce floating motion & animations', 'तैरते हुए एनीमेशन कम करें')}
            </span>
          </label>
        </div>
        {profileSaved && (
          <p className="text-sm success" role="status">
            {profileSaved}
          </p>
        )}
        <Failure error={saveProfile.error} />
      </section>

      {/* Password & Session Security */}
      <section className="panel flow" aria-labelledby="pwd-heading">
        <div className="row spread">
          <h2 id="pwd-heading">
            <KeyRound
              style={{
                display: 'inline',
                width: '18px',
                height: '18px',
                marginRight: '8px',
                verticalAlign: 'text-bottom',
              }}
            />
            {account.hasPassword
              ? t('Password & sessions', 'पासवर्ड और सत्र')
              : t('Set a local password', 'स्थानीय पासवर्ड सेट करें')}
          </h2>
        </div>

        {account.hasPassword && (
          <div>
            <label htmlFor="pwd-current">
              {t('Current password', 'वर्तमान पासवर्ड')}
            </label>
            <input
              id="pwd-current"
              type="password"
              autoComplete="current-password"
              value={currentPassword}
              onChange={(e) => setCurrentPassword(e.target.value)}
            />
          </div>
        )}
        <div className="row wrap-actions" style={{ gap: '12px' }}>
          <div style={{ flex: '1 1 220px', minWidth: 0 }}>
            <label htmlFor="pwd-new">
              {t(
                'New password (min 8 characters)',
                'नया पासवर्ड (कम से कम 8 अक्षर)',
              )}
            </label>
            <input
              id="pwd-new"
              type="password"
              autoComplete="new-password"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
            />
          </div>
          <div style={{ flex: '1 1 220px', minWidth: 0 }}>
            <label htmlFor="pwd-confirm">
              {t('Confirm new password', 'नए पासवर्ड की पुष्टि करें')}
            </label>
            <input
              id="pwd-confirm"
              type="password"
              autoComplete="new-password"
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
            />
          </div>
        </div>
        <label className="row choice">
          <input
            type="checkbox"
            checked={revokeOtherSessions}
            onChange={(e) => setRevokeOtherSessions(e.currentTarget.checked)}
          />
          <span>
            {t(
              'Sign out other devices after updating password',
              'पासवर्ड बदलने के बाद अन्य उपकरणों से साइन आउट करें',
            )}
          </span>
        </label>
        {pwdValidation && (
          <p className="error" role="alert">
            {pwdValidation}
          </p>
        )}
        {pwdMessage && (
          <p className="text-sm success" role="status">
            {pwdMessage}
          </p>
        )}
        <Failure error={passwordMutation.error} />
        <div>
          <button
            type="button"
            className="btn secondary"
            disabled={fixtureMode || passwordMutation.isPending}
            onClick={() => {
              setPwdMessage('')
              passwordMutation.reset()
              if (account.hasPassword && !currentPassword) {
                setPwdValidation(
                  t('Enter your current password.', 'वर्तमान पासवर्ड दर्ज करें।'),
                )
                return
              }
              if (newPassword.length < 8) {
                setPwdValidation(
                  t(
                    'Password must be at least 8 characters.',
                    'पासवर्ड कम से कम 8 अक्षरों का होना चाहिए।',
                  ),
                )
                return
              }
              if (newPassword !== confirmPassword) {
                setPwdValidation(
                  t('New passwords do not match.', 'नए पासवर्ड मेल नहीं खाते।'),
                )
                return
              }
              setPwdValidation('')
              passwordMutation.mutate({
                ...(account.hasPassword ? { currentPassword } : {}),
                newPassword,
                revokeOtherSessions,
              })
            }}
          >
            {passwordMutation.isPending
              ? t('Updating…', 'अपडेट हो रहा है…')
              : account.hasPassword
                ? t('Update password', 'पासवर्ड बदलें')
                : t('Set password', 'पासवर्ड सेट करें')}
          </button>
        </div>
      </section>

      {/* Email 2-Step Verification */}
      <section className="panel flow" aria-labelledby="twofa-heading">
        <div className="row spread">
          <h2 id="twofa-heading">
            <MailCheck
              style={{
                display: 'inline',
                width: '18px',
                height: '18px',
                marginRight: '8px',
                verticalAlign: 'text-bottom',
              }}
            />
            {t('Email 2-step verification', 'ईमेल दो-चरणीय सत्यापन')}
          </h2>
          <span
            className={'status-pill ' + (account.twoStepEnabled ? 'saved' : '')}
          >
            {account.twoStepEnabled ? (
              <>
                <ShieldCheck
                  style={{ width: '14px', height: '14px', marginRight: '5px' }}
                />
                {t('Enabled', 'सक्रिय')}
              </>
            ) : (
              <>
                <ShieldOff
                  style={{ width: '14px', height: '14px', marginRight: '5px' }}
                />
                {t('Off', 'बंद')}
              </>
            )}
          </span>
        </div>

        <p className="text-sm muted">
          {t(
            'Require a 6-digit one-time verification code sent to your account email whenever you sign in.',
            'साइन इन करते समय अपने ईमेल पर भेजे जाने वाले 6-अंकीय कोड से अतिरिक्त सुरक्षा जोड़ें।',
          )}
        </p>

        {!providers.emailDelivery && !fixtureMode && (
          <div className="notice">
            <AlertCircle />
            <span>
              {t(
                'Email delivery is not configured on this server yet. Contact the administrator before enabling email 2-step verification.',
                'इस सर्वर पर ईमेल सेवा अभी कॉन्फ़िगर नहीं है।',
              )}
            </span>
          </div>
        )}

        {!twoStepChallenge ? (
          <div className="flow" style={{ gap: '10px' }}>
            {account.hasPassword && (
              <div style={{ maxWidth: '340px' }}>
                <label htmlFor="twofa-pwd">
                  {t(
                    'Confirm password to change 2-step verification',
                    'बदलाव के लिए पासवर्ड दर्ज करें',
                  )}
                </label>
                <input
                  id="twofa-pwd"
                  type="password"
                  autoComplete="current-password"
                  value={twoStepPwd}
                  onChange={(e) => setTwoStepPwd(e.target.value)}
                />
              </div>
            )}
            <div>
              {account.twoStepEnabled ? (
                <button
                  type="button"
                  className="btn secondary"
                  disabled={
                    fixtureMode ||
                    !providers.emailDelivery ||
                    startDisable.isPending
                  }
                  onClick={() => startDisable.mutate()}
                >
                  {startDisable.isPending
                    ? t('Sending code…', 'कोड भेजा जा रहा है…')
                    : t('Turn off 2-step verification', '2-चरणीय सत्यापन बंद करें')}
                </button>
              ) : (
                <button
                  type="button"
                  className="btn primary"
                  disabled={
                    fixtureMode ||
                    !providers.emailDelivery ||
                    startEnable.isPending
                  }
                  onClick={() => startEnable.mutate()}
                >
                  {startEnable.isPending
                    ? t('Sending code…', 'कोड भेजा जा रहा है…')
                    : t('Enable 2-step verification', '2-चरणीय सत्यापन सक्षम करें')}
                </button>
              )}
            </div>
          </div>
        ) : (
          <div className="flow" style={{ gap: '10px' }}>
            <p className="text-sm">
              {t(
                `Enter the 6-digit code sent to ${twoStepChallenge.maskedEmail}.`,
                `${twoStepChallenge.maskedEmail} पर भेजा गया 6-अंकीय कोड दर्ज करें।`,
              )}
            </p>
            <div
              className="row wrap-actions"
              style={{ gap: '10px', alignItems: 'flex-end' }}
            >
              <div style={{ width: '200px' }}>
                <label htmlFor="twofa-otp">
                  {t('6-digit verification code', '6-अंकीय सत्यापन कोड')}
                </label>
                <input
                  id="twofa-otp"
                  inputMode="numeric"
                  maxLength={6}
                  placeholder="000000"
                  value={otpCode}
                  onChange={(e) =>
                    setOtpCode(e.target.value.replace(/\D/g, '').slice(0, 6))
                  }
                />
              </div>
              <button
                type="button"
                className="btn primary"
                disabled={otpCode.length !== 6 || confirm2fa.isPending}
                onClick={() => confirm2fa.mutate()}
              >
                {t('Verify & apply', 'सत्यापित करें')}
              </button>
              <button
                type="button"
                className="btn ghost"
                disabled={resend2fa.isPending}
                onClick={() => resend2fa.mutate()}
              >
                {t('Resend code', 'कोड फिर भेजें')}
              </button>
              <button
                type="button"
                className="btn ghost"
                onClick={() => {
                  setTwoStepChallenge(null)
                  setOtpCode('')
                }}
              >
                {t('Cancel', 'रद्द करें')}
              </button>
            </div>
          </div>
        )}
        {twoStepMessage && (
          <p className="text-sm success" role="status">
            {twoStepMessage}
          </p>
        )}
        <Failure
          error={
            startEnable.error ||
            startDisable.error ||
            confirm2fa.error ||
            resend2fa.error
          }
        />
      </section>

      {/* Connected external sign-in accounts */}
      <section className="panel flow" aria-labelledby="oauth-heading">
        <h2 id="oauth-heading">
          <Link2
            style={{
              display: 'inline',
              width: '18px',
              height: '18px',
              marginRight: '8px',
              verticalAlign: 'text-bottom',
            }}
          />
          {t('Connected sign-in accounts', 'जुड़े हुए साइन-इन खाते')}
        </h2>
        <div className="flow" style={{ gap: '10px' }}>
          {(['google', 'facebook'] as const).map((provider) => {
            const linked = account.linkedProviders.includes(provider)
            const configured =
              provider === 'google' ? providers.google : providers.facebook
            const label = provider === 'google' ? 'Google' : 'Facebook'
            const cannotUnlinkLast =
              linked &&
              !account.hasPassword &&
              account.linkedProviders.length <= 1
            return (
              <div key={provider} className="row spread">
                <div className="row" style={{ gap: '8px' }}>
                  <strong>{label}</strong>
                  <span className={'status-pill ' + (linked ? 'saved' : '')}>
                    {linked
                      ? t('Connected', 'जुड़ा हुआ')
                      : t('Not connected', 'जुड़ा नहीं है')}
                  </span>
                </div>
                {linked ? (
                  <button
                    type="button"
                    className="btn secondary"
                    disabled={cannotUnlinkLast || unlinkOAuth.isPending}
                    onClick={() => unlinkOAuth.mutate(provider)}
                  >
                    <Unlink />
                    {t('Disconnect', 'हटाएँ')}
                  </button>
                ) : configured ? (
                  <a
                    className="btn secondary"
                    href={`/api/auth/oauth/${provider}/start?mode=link&next=/profile`}
                  >
                    {t(`Connect ${label}`, `${label} जोड़ें`)}
                  </a>
                ) : (
                  <span className="text-sm muted">
                    {t('Not configured on server', 'सर्वर पर कॉन्फ़िगर नहीं')}
                  </span>
                )}
              </div>
            )
          })}
        </div>
        <Failure error={unlinkOAuth.error} />
      </section>
    </div>
  )
}
