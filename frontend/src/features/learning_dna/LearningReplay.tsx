import { useQuery } from '@tanstack/react-query'
import { History, LockKeyhole } from 'lucide-react'
import { useState } from 'react'
import { useLocale } from '../../i18n/locale'
import { EmptyState, Failure, Loading } from '../../components/shared/States'
import { VerificationBadge } from '../../components/shared/VerificationBadge'
import { learningDnaApi } from '../../services/api/learningDna'
import './learning_dna.css'

export function LearningReplay() {
  const { t, lang } = useLocale()
  const [selectedId, setSelectedId] = useState<string | null>(null)

  const listQuery = useQuery({
    queryKey: ['learning-replay-list'],
    queryFn: ({ signal }) => learningDnaApi.listReplays(signal),
  })

  const items = listQuery.data ?? []
  const activeId = selectedId ?? items[0]?.attemptId ?? null

  const detailQuery = useQuery({
    queryKey: ['learning-replay-detail', activeId, lang],
    queryFn: ({ signal }) => learningDnaApi.getReplay(activeId!, lang, signal),
    enabled: !!activeId,
  })

  if (listQuery.isPending) return <Loading />
  if (listQuery.error) {
    return <Failure error={listQuery.error} retry={listQuery.refetch} />
  }

  if (items.length === 0) {
    return (
      <EmptyState
        icon={<History />}
        title={t('No learning replays yet', 'अभी कोई लर्निंग रीप्ले उपलब्ध नहीं')}
        description={t(
          'Complete a step check in the AI Tutor to record an immutable chronological replay of your working.',
          'अपनी कार्यप्रणाली का अपरिवर्तनीय क्रम देखने के लिए AI ट्यूटर में चरण जाँच करें।',
        )}
      />
    )
  }

  const detail = detailQuery.data

  return (
    <div className="analytics-split">
      <div className="flow" style={{ gap: '8px' }}>
        <h3>{t('Recorded attempts', 'दर्ज प्रयास')}</h3>
        <div className="replay-list">
          {items.map((row) => (
            <button
              key={row.attemptId}
              type="button"
              className={
                'atlas-node' + (row.attemptId === activeId ? ' selected' : '')
              }
              onClick={() => setSelectedId(row.attemptId)}
            >
              <strong className="math">{row.problemText}</strong>
              <span className="text-sm muted">
                {row.mode === 'class'
                  ? t('Classwork', 'कक्षा कार्य')
                  : t('Private practice', 'निजी अभ्यास')}{' '}
                · {row.eventCount} {t('check(s)', 'जाँच')} · {row.mistakeCount}{' '}
                {t('mistake(s)', 'गलती')}
              </span>
            </button>
          ))}
        </div>
      </div>

      <div className="flow" style={{ gap: '10px', minWidth: 0 }}>
        {detailQuery.isPending ? (
          <Loading />
        ) : detailQuery.error ? (
          <Failure error={detailQuery.error} retry={detailQuery.refetch} />
        ) : detail ? (
          <>
            <div className="row spread wrap-actions">
              <h3 className="math">{detail.problemText}</h3>
              {detail.answerLocked && (
                <span className="verified-badge lock compact">
                  <LockKeyhole />
                  <span>{t('Answer Locked', 'उत्तर लॉक है')}</span>
                </span>
              )}
            </div>
            <p className="text-sm muted">{detail.summaryNote}</p>
            {detail.timeline.length === 0 ? (
              <p className="text-sm muted">
                {t(
                  'No check events were recorded for this attempt yet.',
                  'इस प्रयास के लिए अभी तक कोई जाँच घटना दर्ज नहीं है।',
                )}
              </p>
            ) : (
              <div className="replay-list">
                {detail.timeline.map((ev) => (
                  <article
                    key={ev.id}
                    className={
                      'replay-step-card ' +
                      (ev.provenance === 'incorrect_step'
                        ? 'incorrect'
                        : ev.outcome === 'complete_and_correct'
                          ? 'ok'
                          : '')
                    }
                  >
                    <div className="row spread wrap-actions">
                      <strong>{ev.stepLabel}</strong>
                      <VerificationBadge provenance={ev.provenance} compact />
                    </div>
                    {ev.workingLines.length > 0 && (
                      <ol style={{ margin: 0, paddingLeft: '20px' }}>
                        {ev.workingLines.map((ln, idx) => (
                          <li key={idx} className="math text-sm">
                            {ln}
                          </li>
                        ))}
                      </ol>
                    )}
                    {ev.mistakeCategoryLabel && (
                      <span className="intent-pill">
                        {ev.mistakeCategoryLabel}
                      </span>
                    )}
                    {ev.explanation && (
                      <p className="text-sm">{ev.explanation}</p>
                    )}
                    {ev.hint && (
                      <p className="text-sm" style={{ color: 'var(--accent)' }}>
                        {t('Hint', 'संकेत')}: {ev.hint}
                      </p>
                    )}
                  </article>
                ))}
              </div>
            )}
          </>
        ) : null}
      </div>
    </div>
  )
}
