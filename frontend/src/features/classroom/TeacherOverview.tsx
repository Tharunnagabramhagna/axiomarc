import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'
import {
  ArrowRight,
  BookOpen,
  ChartColumn,
  GraduationCap,
  Plus,
  ShieldCheck,
  Users,
} from 'lucide-react'
import { useLocale } from '../../i18n/locale'
import type { Account } from '../../services/api/session'
import { classroomApi } from '../../services/api/classroom'
import { randomId } from '../../services/api/http'
import {
  EmptyState,
  Failure,
  PageHeader,
  Skeleton,
} from '../../components/shared/States'
import { ClassForm } from './School'
import { Draft } from './Draft'
import type { Assignment } from '../../services/api/school'
import './school.css'

export default function TeacherOverview({ account }: { account: Account }) {
  const { t, lang } = useLocale()
  const [createOpen, setCreateOpen] = useState(false)
  const [draft, setDraft] = useState<Assignment>()

  const school = useQuery({
    queryKey: ['school', account.role],
    queryFn: ({ signal }) => classroomApi.list(signal),
  })
  const rooms = school.data?.rooms ?? []
  const assignments = school.data?.assignments ?? []
  const firstRoom = rooms[0]

  const insights = useQuery({
    queryKey: ['insights', firstRoom?.id ?? '', '', lang],
    queryFn: ({ signal }) =>
      classroomApi.insights(firstRoom!.id, '', signal, lang),
    enabled: !!firstRoom,
    staleTime: 0,
  })

  const labels: Record<string, string> = {
    sign: t('Sign error', 'चिह्न की गलती'),
    units: t('Unit conversion', 'इकाई परिवर्तन'),
    distribution: t('Distribution', 'वितरण नियम'),
    SIGN_ERROR: t('Sign error', 'चिह्न त्रुटि'),
    OPERATION_ERROR: t('Operation error', 'संक्रिया त्रुटि'),
    FACTORING_ERROR: t('Factoring error', 'गुणनखंड त्रुटि'),
    EQUIVALENCE_ERROR: t('Equivalence error', 'समतुल्यता त्रुटि'),
    ARITHMETIC_ERROR: t('Arithmetic error', 'अंकगणित त्रुटि'),
    UNSUPPORTED_STEP: t('Unsupported step', 'असमर्थित चरण'),
  }
  const formatInsightLabel = (row: {
    label: string
    categoryLabel?: string | null | undefined
  }) =>
    row.categoryLabel ??
    labels[row.label] ??
    row.label
      .toLowerCase()
      .replaceAll('_', ' ')
      .replace(/\b\w/g, (c) => c.toUpperCase())

  function newAssignment() {
    if (!firstRoom) return
    setDraft({
      classId: firstRoom.id,
      id: randomId(),
      title: '',
      questions: [''],
      version: 0,
      published: false,
    })
  }

  return (
    <div className="flow" style={{ gap: '24px' }}>
      <PageHeader
        eyebrow={t('Teacher studio', 'शिक्षक स्टूडियो')}
        title={t('Welcome, ', 'नमस्ते, ') + account.name}
        subtitle={t(
          'Manage classrooms, publish verified assignments, and inspect aggregate misconceptions.',
          'कक्षाएँ प्रबंधित करें, असाइनमेंट प्रकाशित करें, और कक्षा की आम गलतियों का विश्लेषण देखें।',
        )}
        actions={
          <>
            <Link to="/tutor" className="btn secondary">
              <GraduationCap />
              {t('AI Tutor', 'AI ट्यूटर')}
            </Link>
            <button
              type="button"
              className="btn secondary"
              onClick={() => setCreateOpen(true)}
            >
              <Plus />
              {t('Create class', 'कक्षा बनाएँ')}
            </button>
            {firstRoom && (
              <button
                type="button"
                className="btn primary"
                onClick={newAssignment}
              >
                <BookOpen />
                {t('New assignment', 'नया असाइनमेंट')}
              </button>
            )}
          </>
        }
      />

      {school.isPending ? (
        <div className="panel">
          <Skeleton rows={4} height={46} />
        </div>
      ) : school.error ? (
        <Failure error={school.error} retry={school.refetch} />
      ) : !firstRoom ? (
        <EmptyState
          icon={<Users />}
          title={t('No classes yet', 'अभी कोई कक्षा नहीं है')}
          description={t(
            'Create your first class to generate a join code and set assignments.',
            'कोड बनाने और असाइनमेंट देने के लिए अपनी पहली कक्षा बनाएँ।',
          )}
          action={
            <button
              type="button"
              className="btn primary"
              onClick={() => setCreateOpen(true)}
            >
              <Plus />
              {t('Create class', 'कक्षा बनाएँ')}
            </button>
          }
        />
      ) : (
        <>
          <div className="teacher-stats">
            <div className="stat-chip">
              <span>{t('Classes', 'कक्षाएँ')}</span>
              <strong>{rooms.length}</strong>
            </div>
            <div className="stat-chip">
              <span>{t('Published assignments', 'प्रकाशित असाइनमेंट')}</span>
              <strong>{assignments.filter((a) => a.published).length}</strong>
            </div>
            <div className="stat-chip">
              <span>{t('Drafts', 'मसौदे')}</span>
              <strong>{assignments.filter((a) => !a.published).length}</strong>
            </div>
          </div>

          <div className="teacher-grid">
            <section className="panel flow">
              <div className="row spread wrap-actions">
                <h2 className="row">
                  <GraduationCap />
                  {t('Your classes', 'आपकी कक्षाएँ')}
                </h2>
                <Link className="link text-sm" to="/classes">
                  {t('Manage classes', 'कक्षाएँ प्रबंधित करें')}
                </Link>
              </div>
              <div>
                {rooms.map((r) => {
                  const classAssignments = assignments.filter(
                    (a) => a.classId === r.id,
                  )
                  const pubCount = classAssignments.filter(
                    (a) => a.published,
                  ).length
                  const draftCount = classAssignments.length - pubCount
                  return (
                    <div
                      key={r.id}
                      className="row spread wrap-actions list-item"
                    >
                      <div className="flow" style={{ gap: '4px' }}>
                        <div className="row" style={{ gap: '8px' }}>
                          <h3>{r.name}</h3>
                          <span
                            className={`status-pill ${r.enrollmentStatus ?? 'open'}`}
                          >
                            {(r.enrollmentStatus ?? 'open') === 'full'
                              ? t('Full', 'पूर्ण')
                              : (r.enrollmentStatus ?? 'open') === 'paused'
                                ? t('Paused', 'रुका हुआ')
                                : t('Open', 'खुला')}
                          </span>
                        </div>
                        <span className="text-sm muted">
                          {r.code && (
                            <>
                              {t('Code', 'कोड')}:{' '}
                              <strong className="font-mono">{r.code}</strong>{' '}
                              ·{' '}
                            </>
                          )}
                          {pubCount} {t('published', 'प्रकाशित')} · {draftCount}{' '}
                          {t('drafts', 'मसौदे')}
                          {typeof r.studentCount === 'number' && (
                            <>
                              {' '}
                              · {r.studentCount}/{r.maxStudents ?? 100}{' '}
                              {t('students', 'छात्र')} (
                              {r.remainingSeats ??
                                Math.max(
                                  0,
                                  (r.maxStudents ?? 100) - r.studentCount,
                                )}{' '}
                              {t('left', 'शेष')})
                            </>
                          )}
                        </span>
                      </div>
                      <Link
                        className="btn secondary"
                        to={'/assignments?room=' + encodeURIComponent(r.id)}
                      >
                        {t('Assignments', 'असाइनमेंट')}
                        <ArrowRight />
                      </Link>
                    </div>
                  )
                })}
              </div>
            </section>

            <section className="panel flow">
              <div className="row spread wrap-actions">
                <h2 className="row">
                  <ChartColumn />
                  {t('Misconception snapshot', 'गलतियों का सारांश')}
                </h2>
                <Link
                  className="link text-sm"
                  to={'/insights?room=' + encodeURIComponent(firstRoom.id)}
                >
                  {t('Full insights', 'पूरा विश्लेषण')}
                </Link>
              </div>
              <p className="text-sm muted">{firstRoom.name}</p>
              {insights.isPending ? (
                <Skeleton rows={3} height={24} />
              ) : insights.error ? (
                <Failure error={insights.error} retry={insights.refetch} />
              ) : !(insights.data ?? []).length ? (
                <EmptyState
                  icon={<ChartColumn />}
                  title={t('No insights yet', 'अभी कोई आँकड़े नहीं')}
                  description={t(
                    'Aggregate counts appear once students work on published class assignments.',
                    'छात्रों के प्रकाशित असाइनमेंट हल करने पर यहाँ आँकड़े दिखेंगे।',
                  )}
                />
              ) : (
                <div className="flow" style={{ gap: '12px' }}>
                  {(insights.data ?? []).map((row) => (
                    <div key={row.label} className="row spread">
                      <span>{formatInsightLabel(row)}</span>
                      {row.count !== null ? (
                        <strong>
                          {row.count} {t('students', 'छात्र')}
                        </strong>
                      ) : (
                        <span className="suppressed">
                          {t('Suppressed', 'गोपनीय')}
                        </span>
                      )}
                    </div>
                  ))}
                </div>
              )}
              <div className="notice">
                <ShieldCheck />
                <span>
                  {t(
                    'Small groups are hidden. Private practice is excluded.',
                    'छोटे समूह छिपे हैं। निजी अभ्यास शामिल नहीं है।',
                  )}
                </span>
              </div>
            </section>
          </div>
        </>
      )}

      {createOpen && (
        <ClassForm
          teacher
          title={t('Create class', 'कक्षा बनाएँ')}
          close={() => setCreateOpen(false)}
          selected={() => {}}
        />
      )}
      {draft && (
        <Draft
          initial={draft}
          rooms={rooms}
          close={() => setDraft(undefined)}
        />
      )}
    </div>
  )
}
