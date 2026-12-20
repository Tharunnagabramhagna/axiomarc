import { useQuery } from '@tanstack/react-query'
import {
  Activity,
  Award,
  CheckCircle2,
  MessageSquare,
  PenLine,
  ShieldCheck,
} from 'lucide-react'
import { Link } from 'react-router'
import {
  EmptyState,
  Failure,
  Loading,
  PageHeader,
} from '../../components/shared/States'
import { useLocale } from '../../i18n/locale'
import { chatApi } from '../../services/api/chat'
import type { Account } from '../../services/api/session'

export function PersonalAnalyticsPage({ account }: { account: Account }) {
  const { t } = useLocale()
  const query = useQuery({
    queryKey: ['personal-practice-analytics', account.role],
    queryFn: ({ signal }) => chatApi.personalAnalytics(account.role, signal),
  })

  if (query.isPending) return <Loading />
  if (query.error) return <Failure error={query.error} retry={query.refetch} />

  const data = query.data
  const maxTopic = Math.max(1, ...data.topicBreakdown.map((b) => b.count))
  const maxMistake = Math.max(1, ...data.mistakeCategories.map((b) => b.count))

  return (
    <div className="flow" style={{ maxWidth: '1040px' }}>
      <PageHeader
        eyebrow={
          account.role === 'teacher'
            ? t('Teacher Personal Practice', 'शिक्षक निजी अभ्यास')
            : t('Personal Practice Analytics', 'निजी अभ्यास विश्लेषण')
        }
        title={t('Personal practice & progress', 'मेरा अभ्यास और प्रगति')}
        subtitle={t(
          'Real-time metrics computed exclusively from your private AI Tutor practice—completely isolated from student classroom analytics.',
          'आपके निजी AI ट्यूटर अभ्यास के वास्तविक आँकड़े—कक्षा के छात्रों के डेटा से पूरी तरह अलग।',
        )}
        actions={
          <Link to="/tutor" className="btn primary">
            <PenLine />
            {t('Open AI Tutor', 'AI ट्यूटर खोलें')}
          </Link>
        }
      />

      <div className="notice">
        <ShieldCheck />
        <span>
          {t(
            'Scope: Personal Private Practice only. These attempts and chats never appear in any classroom assignments or misconception insights.',
            'दायरा: केवल आपका निजी अभ्यास। ये प्रयास किसी भी कक्षा विश्लेषण में शामिल नहीं होते।',
          )}
        </span>
      </div>

      <div className="analytics-grid">
        <div className="panel flow" style={{ gap: '6px' }}>
          <span className="text-sm muted">
            {t('Problems attempted', 'प्रयास किए गए प्रश्न')}
          </span>
          <strong style={{ fontSize: '1.8rem' }}>
            {data.problemsAttempted}
          </strong>
        </div>
        <div className="panel flow" style={{ gap: '6px' }}>
          <span className="text-sm muted">
            {t('Verified correct', 'सत्यापित सही हल')}
          </span>
          <strong style={{ fontSize: '1.8rem' }} className="success">
            {data.verifiedCorrectSolutions}
          </strong>
        </div>
        <div className="panel flow" style={{ gap: '6px' }}>
          <span className="text-sm muted">
            {t('Step accuracy', 'चरण सटीकता')}
          </span>
          <strong style={{ fontSize: '1.8rem' }}>{data.accuracyRate}%</strong>
        </div>
        <div className="panel flow" style={{ gap: '6px' }}>
          <span className="text-sm muted">
            {t('AI Tutor chats', 'AI ट्यूटर संवाद')}
          </span>
          <strong style={{ fontSize: '1.8rem' }}>
            {data.conversationsCount}
          </strong>
        </div>
      </div>

      {data.problemsAttempted === 0 && data.conversationsCount === 0 ? (
        <div className="panel">
          <EmptyState
            icon={<Activity />}
            title={t(
              'No personal practice recorded yet',
              'अभी तक कोई निजी अभ्यास नहीं',
            )}
            description={t(
              'Start solving linear or quadratic problems or ask conceptual math questions in your personal AI Tutor workspace.',
              'अपने निजी AI ट्यूटर में समीकरण हल करें या अवधारणात्मक प्रश्न पूछें।',
            )}
            action={
              <Link to="/tutor" className="btn primary">
                <MessageSquare />
                {t('Start practicing', 'अभ्यास शुरू करें')}
              </Link>
            }
          />
        </div>
      ) : (
        <>
          <div className="analytics-split">
            <section className="panel flow" aria-labelledby="topics-heading">
              <h2 id="topics-heading">{t('Topic breakdown', 'विषय विभाजन')}</h2>
              {data.topicBreakdown.length === 0 ? (
                <p className="text-sm muted">
                  {t(
                    'Solve problems to build topic stats.',
                    'आँकड़े देखने के लिए प्रश्न हल करें।',
                  )}
                </p>
              ) : (
                <div className="flow" style={{ gap: '12px' }}>
                  {data.topicBreakdown.map((item) => (
                    <div key={item.key} className="analytics-bar-row">
                      <div className="row spread text-sm">
                        <strong>{item.label}</strong>
                        <span>{item.count}</span>
                      </div>
                      <div className="analytics-bar-track">
                        <div
                          className="analytics-bar-fill"
                          style={{
                            width: `${Math.round((item.count / maxTopic) * 100)}%`,
                          }}
                        />
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>

            <section className="panel flow" aria-labelledby="mistakes-heading">
              <h2 id="mistakes-heading">
                {t('Mistake categories', 'गलतियों के प्रकार')}
              </h2>
              {data.mistakeCategories.length === 0 ? (
                <div className="row" style={{ gap: '8px' }}>
                  <CheckCircle2 className="success" />
                  <p className="text-sm muted">
                    {t(
                      'No repeated step mistakes recorded yet.',
                      'अभी तक कोई दोहराई गई चरण गलती नहीं मिली।',
                    )}
                  </p>
                </div>
              ) : (
                <div className="flow" style={{ gap: '12px' }}>
                  {data.mistakeCategories.map((item) => (
                    <div key={item.key} className="analytics-bar-row">
                      <div className="row spread text-sm">
                        <strong>{item.label}</strong>
                        <span>{item.count}</span>
                      </div>
                      <div className="analytics-bar-track">
                        <div
                          className="analytics-bar-fill"
                          style={{
                            width: `${Math.round((item.count / maxMistake) * 100)}%`,
                          }}
                        />
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>
          </div>

          <section className="panel flow" aria-labelledby="recent-heading">
            <h2 id="recent-heading">
              {t('Recent personal problems', 'हाल के निजी प्रश्न')}
            </h2>
            {data.recentProblems.length === 0 ? (
              <p className="text-sm muted">
                {t(
                  'No saved practice problems yet.',
                  'अभी तक कोई सहेजा गया प्रश्न नहीं है।',
                )}
              </p>
            ) : (
              <div className="flow" style={{ gap: '10px' }}>
                {data.recentProblems.map((prob) => (
                  <div
                    key={prob.id}
                    className="row spread wrap-actions"
                    style={{
                      padding: '10px 14px',
                      borderRadius: '12px',
                      border: '1px solid var(--border)',
                      background: 'var(--surface-subtle)',
                    }}
                  >
                    <div className="flow" style={{ gap: '2px', minWidth: 0 }}>
                      <strong className="math">
                        {prob.problemText ||
                          t('Untitled problem', 'शीर्षकहीन प्रश्न')}
                      </strong>
                      <span className="text-sm muted">
                        {t('Checks', 'जाँच')}: {prob.attemptCount} ·{' '}
                        {prob.latestOutcome === 'complete_and_correct'
                          ? t('Verified complete', 'पूर्ण और सही')
                          : prob.status}
                      </span>
                    </div>
                    <Link
                      to={`/tutor?resume=${encodeURIComponent(prob.id)}`}
                      className="btn secondary"
                    >
                      <Award />
                      {t('Resume', 'जारी रखें')}
                    </Link>
                  </div>
                ))}
              </div>
            )}
          </section>
        </>
      )}
    </div>
  )
}
