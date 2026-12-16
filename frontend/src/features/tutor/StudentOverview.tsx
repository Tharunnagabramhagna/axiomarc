import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router'
import {
  ArrowRight,
  BookOpen,
  History,
  Lightbulb,
  PenLine,
  Plus,
  Users,
} from 'lucide-react'
import { useLocale } from '../../i18n/locale'
import type { Account } from '../../services/api/session'
import { classroomApi } from '../../services/api/classroom'
import { study } from '../../services/api/study'
import {
  Dialog,
  EmptyState,
  Failure,
  PageHeader,
  Skeleton,
} from '../../components/shared/States'
import './tutor.css'

export default function StudentOverview({ account }: { account: Account }) {
  const { t } = useLocale()
  const [joinOpen, setJoinOpen] = useState(false)

  const school = useQuery({
    queryKey: ['school', account.role],
    queryFn: ({ signal }) => classroomApi.list(signal),
  })
  const privateHistory = useQuery({
    queryKey: ['history', false],
    queryFn: ({ signal }) => study.history(false, signal),
  })
  const classHistory = useQuery({
    queryKey: ['history', true],
    queryFn: ({ signal }) => study.history(true, signal),
  })

  const recentAttempts = [
    ...(privateHistory.data ?? []),
    ...(classHistory.data ?? []),
  ].slice(0, 5)
  const rooms = school.data?.rooms ?? []
  const published = (school.data?.assignments ?? []).filter((a) => a.published)

  return (
    <div className="flow" style={{ gap: '24px' }}>
      <PageHeader
        eyebrow={t('Student workspace', 'छात्र कार्यक्षेत्र')}
        title={t('Welcome, ', 'नमस्ते, ') + account.name}
        subtitle={t(
          'Work through maths and physics step by step. Find the first mistake and learn with guided hints.',
          'गणित और भौतिकी के सवाल चरणबद्ध हल करें। पहली गलती पहचानें और संकेतों से सीखें।',
        )}
        actions={
          <>
            <Link className="btn primary" to="/practice">
              <PenLine />
              {t('Start practice', 'अभ्यास शुरू करें')}
            </Link>
            <button
              type="button"
              className="btn secondary"
              onClick={() => setJoinOpen(true)}
            >
              <Plus />
              {t('Join class', 'कक्षा से जुड़ें')}
            </button>
          </>
        }
      />

      <div className="overview-grid">
        <section className="panel flow">
          <div className="row spread wrap-actions">
            <h2 className="row">
              <History />
              {t('Continue learning', 'सीखना जारी रखें')}
            </h2>
            <Link className="link text-sm" to="/history">
              {t('All history', 'पूरा इतिहास')}
            </Link>
          </div>
          {privateHistory.isPending || classHistory.isPending ? (
            <Skeleton rows={3} height={46} />
          ) : privateHistory.error || classHistory.error ? (
            <Failure error={privateHistory.error ?? classHistory.error} />
          ) : recentAttempts.length === 0 ? (
            <EmptyState
              icon={<PenLine />}
              title={t('No saved work yet', 'अभी कोई काम सहेजा नहीं है')}
              description={t(
                'Start a private practice problem or open a class assignment to save your steps.',
                'अपने चरण सहेजने के लिए निजी अभ्यास शुरू करें या कक्षा असाइनमेंट खोलें।',
              )}
              action={
                <Link className="btn secondary" to="/practice">
                  {t('Open tutor', 'ट्यूटर खोलें')}
                </Link>
              }
            />
          ) : (
            <div>
              {recentAttempts.map((row) => (
                <Link
                  key={row.id}
                  to={'/practice?resume=' + encodeURIComponent(row.id)}
                  className="row spread list-item"
                >
                  <div className="flow" style={{ gap: '4px', minWidth: 0 }}>
                    <span className="math">{row.problem}</span>
                    <span className="text-sm muted">
                      {row.task
                        ? t('Class assignment', 'कक्षा असाइनमेंट')
                        : t('Private practice', 'निजी अभ्यास')}
                    </span>
                  </div>
                  <span className="row">
                    <span className="badge">
                      {row.submitted
                        ? t('Submitted', 'जमा किया')
                        : t('Resume', 'जारी रखें')}
                    </span>
                    <ArrowRight />
                  </span>
                </Link>
              ))}
            </div>
          )}
        </section>

        <section className="panel flow">
          <div className="row spread wrap-actions">
            <h2 className="row">
              <BookOpen />
              {t('Class assignments', 'कक्षा के असाइनमेंट')}
            </h2>
            <Link className="link text-sm" to="/classes">
              {t('Manage classes', 'कक्षाएँ देखें')}
            </Link>
          </div>
          {school.isPending ? (
            <Skeleton rows={3} height={46} />
          ) : school.error ? (
            <Failure error={school.error} retry={school.refetch} />
          ) : rooms.length === 0 ? (
            <EmptyState
              icon={<Users />}
              title={t('No classes joined yet', 'अभी किसी कक्षा से नहीं जुड़े हैं')}
              description={t(
                'Enter the join code from your teacher to see published assignments.',
                'प्रकाशित असाइनमेंट देखने के लिए शिक्षक का दिया कक्षा कोड लिखें।',
              )}
              action={
                <button
                  type="button"
                  className="btn secondary"
                  onClick={() => setJoinOpen(true)}
                >
                  {t('Join class', 'कक्षा से जुड़ें')}
                </button>
              }
            />
          ) : published.length === 0 ? (
            <EmptyState
              icon={<BookOpen />}
              title={t(
                'No published assignments yet',
                'अभी कोई प्रकाशित असाइनमेंट नहीं है',
              )}
              description={t(
                'You are enrolled in classes, and new assignments will appear here once your teacher publishes them.',
                'आप कक्षाओं में जुड़े हैं। शिक्षक द्वारा प्रकाशित करने पर नए असाइनमेंट यहाँ दिखेंगे।',
              )}
              action={
                <Link className="btn secondary" to="/classes">
                  {t('View classes', 'कक्षाएँ देखें')}
                </Link>
              }
            />
          ) : (
            <div>
              {published.map((a) => (
                <div key={a.id} className="row spread wrap-actions list-item">
                  <div className="flow" style={{ gap: '4px' }}>
                    <h3>{a.title}</h3>
                    <span className="text-sm muted">
                      {t('Questions', 'प्रश्न')} {a.questions.length}
                    </span>
                  </div>
                  <Link
                    className="btn secondary"
                    to={'/practice?task=' + encodeURIComponent(a.id + ':0')}
                  >
                    {t('Open question 1', 'प्रश्न 1 खोलें')}
                    <ArrowRight />
                  </Link>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>

      <section
        className="notice"
        aria-label={t('Learning guidance', 'सीखने के निर्देश')}
      >
        <Lightbulb />
        <span>
          {t(
            'Private practice stays completely private — it never appears in your teacher’s class insights.',
            'निजी अभ्यास पूरी तरह निजी रहता है — यह कभी भी शिक्षक के कक्षा विश्लेषण में नहीं दिखता।',
          )}
        </span>
      </section>

      {joinOpen && <JoinClassDialog close={() => setJoinOpen(false)} />}
    </div>
  )
}

function JoinClassDialog({ close }: { close: () => void }) {
  const { t } = useLocale()
  const cache = useQueryClient()
  const [code, setCode] = useState('')
  const submit = useMutation({
    mutationFn: classroomApi.join,
    onSuccess: async () => {
      await cache.invalidateQueries({ queryKey: ['school'] })
      close()
    },
  })
  return (
    <Dialog
      title={t('Join class', 'कक्षा से जुड़ें')}
      close={() => {
        if (!submit.isPending) close()
      }}
    >
      <form
        className="flow"
        onSubmit={(e) => {
          e.preventDefault()
          if (code.trim() && !submit.isPending) submit.mutate(code.trim())
        }}
      >
        <label>
          {t('Class code', 'कक्षा कोड')}
          <input
            required
            maxLength={100}
            value={code}
            onChange={(e) => setCode(e.target.value)}
            placeholder="ARC101"
          />
        </label>
        <Failure error={submit.error} />
        <button
          disabled={!code.trim() || submit.isPending}
          className="btn primary"
        >
          {submit.isPending
            ? t('Please wait…', 'प्रतीक्षा करें…')
            : t('Join class', 'कक्षा से जुड़ें')}
        </button>
      </form>
    </Dialog>
  )
}
