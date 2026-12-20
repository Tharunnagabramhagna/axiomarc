import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Activity,
  BrainCircuit,
  Compass,
  History,
  LineChart,
  PlayCircle,
  RotateCcw,
  ShieldCheck,
  Sparkles,
  Target,
} from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import {
  Dialog,
  EmptyState,
  Failure,
  Loading,
  PageHeader,
} from '../../components/shared/States'
import { useLocale } from '../../i18n/locale'
import {
  learningDnaApi,
  type KnowledgeAtlasNode,
  type TeachingMode,
} from '../../services/api/learningDna'
import type { Account } from '../../services/api/session'
import { GraphStudio } from './GraphStudio'
import { LearningReplay } from './LearningReplay'
import { MathMotion } from './MathMotion'
import './learning_dna.css'

type TabId = 'overview' | 'mistakes' | 'atlas' | 'graph' | 'motion' | 'replay'

export default function LearningDNAPage({ account }: { account: Account }) {
  const { t, lang } = useLocale()
  const cache = useQueryClient()
  const [tab, setTab] = useState<TabId>('overview')
  const [selectedConcept, setSelectedConcept] = useState<string | null>(null)
  const [resetOpen, setResetOpen] = useState(false)

  const query = useQuery({
    queryKey: ['learning-dna', lang],
    queryFn: ({ signal }) => learningDnaApi.getDashboard(lang, signal),
  })

  const updatePref = useMutation({
    mutationFn: (payload: {
      teachingMode?: TeachingMode
      personalizationEnabled?: boolean
    }) => learningDnaApi.updatePreferences(payload, lang),
    onSuccess: (next) => {
      cache.setQueryData(['learning-dna', lang], next)
    },
  })

  const resetMutation = useMutation({
    mutationFn: () => learningDnaApi.resetProfile(lang),
    onSuccess: (next) => {
      cache.setQueryData(['learning-dna', lang], next)
      setResetOpen(false)
    },
  })

  if (query.isPending) return <Loading />
  if (query.error) return <Failure error={query.error} retry={query.refetch} />

  const dna = query.data
  const practiceRoute = account.role === 'teacher' ? '/tutor' : '/practice'
  const activeNode: KnowledgeAtlasNode | undefined =
    dna.knowledgeAtlas.find((n) => n.id === selectedConcept) ??
    dna.knowledgeAtlas[0]

  const stateLabels: Record<string, string> = {
    not_assessed: t('Not assessed', 'मूल्यांकित नहीं'),
    learning: t('Learning', 'सीख रहे हैं'),
    developing: t('Developing', 'विकासशील'),
    proficient: t('Proficient', 'दक्ष'),
    strong_evidence: t('Strong evidence', 'मजबूत साक्ष्य'),
  }

  return (
    <div className="flow" style={{ maxWidth: '1080px', gap: '20px' }}>
      <PageHeader
        eyebrow={
          account.role === 'teacher'
            ? t('Teacher Personal Learning DNA', 'शिक्षक निजी लर्निंग DNA')
            : t('AxiomArc Learning DNA', 'AxiomArc लर्निंग DNA')
        }
        title={t('Learning DNA & Intelligence', 'लर्निंग DNA और बुद्धिमत्ता')}
        subtitle={t(
          'Adaptive practice insights, Mistake DNA, Knowledge Atlas, Graph Studio, Math Motion, and immutable Learning Replay—strictly derived from verified work.',
          'सत्यापित अभ्यास पर आधारित अनुकूलित सुझाव, गलती विश्लेषण, ज्ञान मानचित्र, ग्राफ़ स्टूडियो और लर्निंग रीप्ले।',
        )}
        actions={
          <Link to={practiceRoute} className="btn primary">
            <Sparkles />
            {t('Open AI Tutor', 'AI ट्यूटर खोलें')}
          </Link>
        }
      />

      {/* Unified tabs */}
      <div
        className="ldna-tabs"
        role="tablist"
        aria-label={t('Learning DNA sections', 'लर्निंग DNA अनुभाग')}
      >
        {(
          [
            ['overview', BrainCircuit, t('Overview', 'सारांश')],
            ['mistakes', Target, t('Mistake DNA', 'गलती DNA')],
            ['atlas', Compass, t('Knowledge Atlas', 'ज्ञान मानचित्र')],
            ['graph', LineChart, t('Graph Studio', 'ग्राफ़ स्टूडियो')],
            ['motion', PlayCircle, t('Math Motion', 'मैथ मोशन')],
            ['replay', History, t('Learning Replay', 'लर्निंग रीप्ले')],
          ] as const
        ).map(([id, Icon, label]) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={tab === id}
            className={'ldna-tab' + (tab === id ? ' active' : '')}
            onClick={() => setTab(id)}
          >
            <Icon aria-hidden="true" />
            <span>{label}</span>
          </button>
        ))}
      </div>

      {tab === 'overview' && (
        <div className="flow" style={{ gap: '18px' }}>
          <div className="notice">
            <ShieldCheck />
            <span>
              {t(
                'Private to your account only. Resetting your derived Learning DNA never deletes classroom memberships, assignments, or historical submissions.',
                'केवल आपके खाते तक सीमित। लर्निंग DNA रीसेट करने से कक्षा या असाइनमेंट डेटा नहीं हटता।',
              )}
            </span>
          </div>

          <div className="analytics-grid">
            <div className="panel flow" style={{ gap: '4px' }}>
              <span className="text-sm muted">
                {t('Verified checks', 'सत्यापित जाँच')}
              </span>
              <strong style={{ fontSize: '1.75rem' }}>
                {dna.totalVerifiedEvents}
              </strong>
            </div>
            <div className="panel flow" style={{ gap: '4px' }}>
              <span className="text-sm muted">
                {t('Assessed problems', 'मूल्यांकित प्रश्न')}
              </span>
              <strong style={{ fontSize: '1.75rem' }}>
                {dna.totalAssessedProblems}
              </strong>
            </div>
            <div className="panel flow" style={{ gap: '4px' }}>
              <span className="text-sm muted">
                {t('Verified complete', 'सत्यापित पूर्ण हल')}
              </span>
              <strong style={{ fontSize: '1.75rem' }} className="success">
                {dna.verifiedCompleteCount}
              </strong>
            </div>
            <div className="panel flow" style={{ gap: '4px' }}>
              <span className="text-sm muted">
                {t('Active teaching mode', 'शिक्षण मोड')}
              </span>
              <select
                className="teaching-mode-select"
                style={{ width: '100%', maxWidth: 'none' }}
                aria-label={t('Active teaching mode', 'शिक्षण मोड')}
                value={dna.teachingMode}
                onChange={(e) =>
                  updatePref.mutate({
                    teachingMode: e.target.value as TeachingMode,
                  })
                }
              >
                {dna.teachingModes.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.label}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {dna.recentImprovement && (
            <div className="notice success">
              <Activity />
              <span>{dna.recentImprovement}</span>
            </div>
          )}

          {/* Adaptive Recommendations */}
          <section className="panel flow" aria-labelledby="rec-heading">
            <div className="row spread wrap-actions">
              <div>
                <h2 id="rec-heading">
                  {t('Recommended next practice', 'अगला अनुशंसित अभ्यास')}
                </h2>
                <p className="text-sm muted">
                  {dna.hasSufficientEvidence
                    ? t(
                        'Personalized from your verified learning evidence.',
                        'आपके सत्यापित अभ्यास साक्ष्य से अनुकूलित।',
                      )
                    : t(
                        'Neutral starter plan until sufficient verified practice exists.',
                        'पर्याप्त साक्ष्य मिलने तक तटस्थ प्रारंभिक अभ्यास।',
                      )}
                </p>
              </div>
              <label className="row choice text-sm">
                <input
                  type="checkbox"
                  checked={dna.personalizationEnabled}
                  onChange={(e) =>
                    updatePref.mutate({
                      personalizationEnabled: e.target.checked,
                    })
                  }
                />
                <span>{t('Adaptive personalization', 'अनुकूलन सक्रिय')}</span>
              </label>
            </div>
            <div className="atlas-grid">
              {dna.recommendations.map((rec) => (
                <article
                  key={rec.id}
                  className="flow"
                  style={{
                    padding: '14px',
                    borderRadius: '14px',
                    border: '1px solid var(--border)',
                    background: 'var(--surface-subtle)',
                  }}
                >
                  <div className="row spread">
                    <span className="intent-pill">{rec.difficulty}</span>
                    {rec.verifiedPrompt && (
                      <span className="status-pill saved">
                        {t('Verified', 'सत्यापित')}
                      </span>
                    )}
                  </div>
                  <strong>{rec.title}</strong>
                  <p className="text-sm muted">{rec.reason}</p>
                  <div className="math text-sm">
                    <strong>{rec.practicePrompt}</strong>
                  </div>
                  <Link to={practiceRoute} className="btn secondary">
                    {t('Practice in AI Tutor', 'AI ट्यूटर में अभ्यास करें')}
                  </Link>
                </article>
              ))}
            </div>
          </section>

          <section className="panel row spread wrap-actions">
            <div className="flow" style={{ gap: '4px' }}>
              <strong>
                {t('Reset derived Learning DNA', 'लर्निंग DNA रीसेट करें')}
              </strong>
              <span className="text-sm muted">{dna.disclaimer}</span>
            </div>
            <button
              type="button"
              className="btn secondary"
              onClick={() => setResetOpen(true)}
            >
              <RotateCcw />
              {t('Reset profile', 'प्रोफ़ाइल रीसेट करें')}
            </button>
          </section>
        </div>
      )}

      {tab === 'mistakes' && (
        <section className="panel flow" aria-labelledby="mistake-dna-heading">
          <h2 id="mistake-dna-heading">{t('Mistake DNA', 'गलती DNA')}</h2>
          {dna.mistakeDNA.length === 0 ? (
            <EmptyState
              icon={<Target />}
              title={t(
                'No verified mistake patterns yet',
                'अभी कोई सत्यापित गलती पैटर्न नहीं मिला',
              )}
              description={t(
                'Mistake DNA only records verified step-check errors—never guesses from a single unverified prompt.',
                'गलती DNA केवल सत्यापित चरण त्रुटियों को दर्ज करता है।',
              )}
            />
          ) : (
            <div className="flow" style={{ gap: '12px' }}>
              {dna.mistakeDNA.map((m) => (
                <article
                  key={m.category}
                  className="flow"
                  style={{
                    padding: '14px',
                    borderRadius: '14px',
                    border: '1px solid var(--border)',
                    background: 'var(--surface-subtle)',
                  }}
                >
                  <div className="row spread wrap-actions">
                    <strong>{m.label}</strong>
                    <span
                      className={
                        'status-pill ' +
                        (m.status === 'resolved'
                          ? 'saved'
                          : m.status === 'recurring'
                            ? 'dirty'
                            : '')
                      }
                    >
                      {m.status.replace('_', ' ')}
                    </span>
                  </div>
                  <p className="text-sm muted">{m.evidenceNote}</p>
                  <p className="text-sm">{m.recommendedAction}</p>
                </article>
              ))}
            </div>
          )}
        </section>
      )}

      {tab === 'atlas' && (
        <section className="panel flow" aria-labelledby="atlas-heading">
          <div className="row spread wrap-actions">
            <div>
              <h2 id="atlas-heading">
                {t('Knowledge Atlas', 'ज्ञान मानचित्र')} · {dna.taxonomyVersion}
              </h2>
              <p className="text-sm muted">{dna.disclaimer}</p>
            </div>
          </div>

          <div className="analytics-split">
            <div
              className="atlas-grid"
              role="list"
              aria-label={t('Mathematical concepts', 'गणितीय अवधारणाएँ')}
            >
              {dna.knowledgeAtlas.map((node) => (
                <button
                  key={node.id}
                  type="button"
                  role="listitem"
                  className={
                    'atlas-node' +
                    (activeNode?.id === node.id ? ' selected' : '')
                  }
                  onClick={() => setSelectedConcept(node.id)}
                >
                  <span className="text-sm muted">{node.topicLabel}</span>
                  <strong>{node.title}</strong>
                  <span className={`atlas-state-pill ${node.state}`}>
                    {stateLabels[node.state] ?? node.state}
                    {node.masteryScore !== null
                      ? ` · ${Math.round(node.masteryScore * 100)}%`
                      : ''}
                  </span>
                </button>
              ))}
            </div>

            {activeNode && (
              <aside
                className="flow"
                style={{
                  padding: '16px',
                  borderRadius: '14px',
                  border: '1px solid var(--border)',
                  background: 'var(--surface-subtle)',
                  alignSelf: 'start',
                }}
              >
                <span className="intent-pill">{activeNode.topicLabel}</span>
                <h3>{activeNode.title}</h3>
                <p className="text-sm">{activeNode.summary}</p>
                <p className="text-sm muted">
                  {t('Evidence checks', 'सत्यापित जाँच')}:{' '}
                  {activeNode.evidenceCount} ·{' '}
                  {t('Distinct problems', 'विभिन्न प्रश्न')}:{' '}
                  {activeNode.distinctProblems} · {t('Correct', 'सही')}:{' '}
                  {activeNode.correctCount} · {t('Incorrect', 'गलत')}:{' '}
                  {activeNode.incorrectCount}
                </p>
                {activeNode.prerequisites.length > 0 && (
                  <p className="text-sm">
                    <strong>{t('Prerequisites', 'आवश्यक आधार')}:</strong>{' '}
                    {activeNode.prerequisites.join(', ')}
                  </p>
                )}
                <p className="text-sm">
                  <strong>{t('Try next', 'अगला अभ्यास')}:</strong>{' '}
                  <span className="math">
                    {activeNode.recommendedPracticePrompt}
                  </span>
                </p>
                <Link to={practiceRoute} className="btn primary">
                  {t('Practice concept', 'इस अवधारणा का अभ्यास करें')}
                </Link>
              </aside>
            )}
          </div>
        </section>
      )}

      {tab === 'graph' && (
        <section className="panel flow" aria-labelledby="graph-studio-heading">
          <h2 id="graph-studio-heading">{t('Graph Studio', 'ग्राफ़ स्टूडियो')}</h2>
          <GraphStudio />
        </section>
      )}

      {tab === 'motion' && (
        <section className="panel flow" aria-labelledby="math-motion-heading">
          <h2 id="math-motion-heading">{t('Math Motion', 'मैथ मोशन')}</h2>
          <MathMotion />
        </section>
      )}

      {tab === 'replay' && (
        <section className="panel flow" aria-labelledby="replay-heading">
          <h2 id="replay-heading">{t('Learning Replay', 'लर्निंग रीप्ले')}</h2>
          <LearningReplay />
        </section>
      )}

      {resetOpen && (
        <Dialog
          title={t('Reset Learning DNA?', 'लर्निंग DNA रीसेट करें?')}
          close={() => setResetOpen(false)}
        >
          <div className="flow">
            <p className="text-sm">
              {t(
                'This clears your derived mastery estimates, Mistake DNA profile, and learning events. Your classroom memberships, assignments, and submitted attempts will NOT be deleted.',
                'इससे केवल आपके अनुमानित मास्टरी और गलती प्रोफ़ाइल साफ होंगे। कक्षा सदस्यता और असाइनमेंट सुरक्षित रहेंगे।',
              )}
            </p>
            <Failure error={resetMutation.error} />
            <div className="row wrap-actions">
              <button
                type="button"
                className="btn primary"
                disabled={resetMutation.isPending}
                onClick={() => resetMutation.mutate()}
              >
                {t('Confirm reset', 'रीसेट की पुष्टि करें')}
              </button>
              <button
                type="button"
                className="btn secondary"
                onClick={() => setResetOpen(false)}
              >
                {t('Cancel', 'रद्द करें')}
              </button>
            </div>
          </div>
        </Dialog>
      )}
    </div>
  )
}
