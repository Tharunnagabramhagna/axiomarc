import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  BarChart3,
  BookOpen,
  ClipboardCheck,
  Layers,
  Sparkles,
} from 'lucide-react'
import { useState } from 'react'
import { EmptyState, Failure, Loading } from '../../components/shared/States'
import { useLocale } from '../../i18n/locale'
import { classroomApi } from '../../services/api/classroom'
import { educationApi } from '../../services/api/education'

type TeacherTab = 'vault' | 'copilot' | 'exams' | 'heatmap' | 'adaptive'

export function TeacherEducationView() {
  const { t, lang } = useLocale()
  const cache = useQueryClient()
  const [tab, setTab] = useState<TeacherTab>('vault')

  // Question Vault state
  const [genTopic, setGenTopic] = useState('quadratic')
  const [genDiff, setGenDiff] = useState<
    'foundational' | 'standard' | 'challenge'
  >('standard')
  const [genCount, setGenCount] = useState(4)

  // Copilot state
  const [copilotPrompt, setCopilotPrompt] = useState(
    'Create a 40-minute Class 10 lesson on quadratic equations.',
  )
  const [copilotType, setCopilotType] = useState<'lesson_plan' | 'rubric'>(
    'lesson_plan',
  )

  // Exam Studio state
  const [examTitle, setExamTitle] = useState('Class 10 Quadratic Assessment')
  const [selectedClassId, setSelectedClassId] = useState('')

  // Adaptive Assignments state
  const [adaptTitle, setAdaptTitle] = useState('Quadratic Adaptive Set')

  const questionsQ = useQuery({
    queryKey: ['question-vault'],
    queryFn: ({ signal }) => educationApi.listQuestions(signal),
  })
  const draftsQ = useQuery({
    queryKey: ['copilot-drafts'],
    queryFn: ({ signal }) => educationApi.listCopilotDrafts(signal),
  })
  const examsQ = useQuery({
    queryKey: ['exams-list'],
    queryFn: ({ signal }) => educationApi.listExams(signal),
  })
  const classesQ = useQuery({
    queryKey: ['school', 'teacher'],
    queryFn: ({ signal }) => classroomApi.list(signal),
  })
  const adaptiveQ = useQuery({
    queryKey: ['adaptive-assignments'],
    queryFn: ({ signal }) => educationApi.listAdaptiveAssignments(signal),
  })

  const classes = classesQ.data?.rooms ?? []
  const activeClassId = selectedClassId || classes[0]?.id || ''

  const intelQ = useQuery({
    queryKey: ['classroom-intelligence', activeClassId],
    queryFn: ({ signal }) =>
      educationApi.getClassroomIntelligence(activeClassId, signal),
    enabled: !!activeClassId && tab === 'heatmap',
  })

  const generateQs = useMutation({
    mutationFn: () =>
      educationApi.generateQuestions({
        topicId: genTopic,
        difficulty: genDiff,
        count: genCount,
        maxMarks: 2,
      }),
    onSuccess: () => cache.invalidateQueries({ queryKey: ['question-vault'] }),
  })

  const approveQ = useMutation({
    mutationFn: (id: string) => educationApi.approveQuestion(id),
    onSuccess: () => cache.invalidateQueries({ queryKey: ['question-vault'] }),
  })

  const generateDraft = useMutation({
    mutationFn: () =>
      educationApi.generateCopilotDraft({
        draftType: copilotType,
        prompt: copilotPrompt,
        topicId: genTopic,
        gradeLevel: 'Class 10',
        durationMinutes: 40,
        language: lang,
      }),
    onSuccess: () => cache.invalidateQueries({ queryKey: ['copilot-drafts'] }),
  })

  const approveDraft = useMutation({
    mutationFn: (id: string) => educationApi.approveCopilotDraft(id),
    onSuccess: () => cache.invalidateQueries({ queryKey: ['copilot-drafts'] }),
  })

  const createExam = useMutation({
    mutationFn: () => {
      const approvedIds = (questionsQ.data ?? [])
        .filter((q) => q.status === 'approved')
        .slice(0, 4)
        .map((q) => q.id)
      return educationApi.createExam({
        title: examTitle,
        topics: [genTopic],
        difficulty: genDiff,
        mode: activeClassId ? 'published_assessment' : 'timed_mock',
        durationMinutes: 25,
        questionCount: Math.max(2, approvedIds.length || 2),
        ...(approvedIds.length > 0 ? { questionIds: approvedIds } : {}),
        ...(activeClassId ? { classId: activeClassId } : {}),
      })
    },
    onSuccess: () => cache.invalidateQueries({ queryKey: ['exams-list'] }),
  })

  const publishExam = useMutation({
    mutationFn: (id: string) => educationApi.publishExam(id),
    onSuccess: () => cache.invalidateQueries({ queryKey: ['exams-list'] }),
  })

  const createAdaptive = useMutation({
    mutationFn: () => {
      const approvedIds = (questionsQ.data ?? [])
        .filter((q) => q.status === 'approved')
        .slice(0, 3)
        .map((q) => q.id)
      return educationApi.createAdaptiveAssignment({
        classId: activeClassId,
        title: adaptTitle,
        topicId: genTopic,
        questionIds: approvedIds,
      })
    },
    onSuccess: () =>
      cache.invalidateQueries({ queryKey: ['adaptive-assignments'] }),
  })

  const publishAdaptive = useMutation({
    mutationFn: (id: string) =>
      educationApi.publishAdaptiveAssignment(id, `pub-${id}`),
    onSuccess: () =>
      cache.invalidateQueries({ queryKey: ['adaptive-assignments'] }),
  })

  const approvedCount = (questionsQ.data ?? []).filter(
    (q) => q.status === 'approved',
  ).length

  return (
    <div className="flow" style={{ gap: '18px' }}>
      <div
        className="ldna-tabs"
        role="tablist"
        aria-label={t('Teacher education tools', 'शिक्षक शिक्षा उपकरण')}
      >
        {(
          [
            ['vault', BookOpen, t('Question Vault', 'प्रश्न बैंक')],
            ['copilot', Sparkles, t('Teacher Copilot', 'शिक्षक कोपायलट')],
            ['exams', ClipboardCheck, t('Exam Studio', 'परीक्षा स्टूडियो')],
            ['heatmap', BarChart3, t('Classroom Heatmap', 'कक्षा हीटमैप')],
            ['adaptive', Layers, t('Adaptive Assign', 'अनुकूलित कार्य')],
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

      {tab === 'vault' && (
        <section className="panel flow">
          <div className="row spread wrap-actions">
            <h2>{t('Question Vault', 'प्रश्न बैंक')}</h2>
            <span className="status-pill saved">
              {approvedCount} {t('approved', 'स्वीकृत')}
            </span>
          </div>
          <div className="row wrap-actions" style={{ gap: '10px' }}>
            <select
              className="teaching-mode-select"
              aria-label={t('Topic', 'विषय')}
              value={genTopic}
              onChange={(e) => setGenTopic(e.target.value)}
            >
              <option value="quadratic">Quadratic</option>
              <option value="linear">Linear</option>
            </select>
            <select
              className="teaching-mode-select"
              aria-label={t('Difficulty', 'कठिनाई')}
              value={genDiff}
              onChange={(e) =>
                setGenDiff(
                  e.target.value as 'foundational' | 'standard' | 'challenge',
                )
              }
            >
              <option value="foundational">Foundational</option>
              <option value="standard">Standard</option>
              <option value="challenge">Challenge</option>
            </select>
            <input
              type="number"
              min={1}
              max={20}
              style={{ width: '80px' }}
              aria-label={t('Question count', 'प्रश्न संख्या')}
              value={genCount}
              onChange={(e) => setGenCount(Number(e.target.value))}
            />
            <button
              type="button"
              className="btn primary"
              disabled={generateQs.isPending}
              onClick={() => generateQs.mutate()}
            >
              {t('Generate drafts', 'ड्राफ्ट बनाएँ')}
            </button>
          </div>
          <Failure error={generateQs.error || approveQ.error} />
          {questionsQ.isPending ? (
            <Loading />
          ) : (questionsQ.data?.length ?? 0) === 0 ? (
            <EmptyState
              icon={<BookOpen />}
              title={t('Question Vault is empty', 'प्रश्न बैंक खाली है')}
              description={t(
                'Generate SymPy-verified candidate drafts above; nothing is published until you approve it.',
                'ऊपर से सत्यापित प्रश्न ड्राफ्ट बनाएँ; स्वीकृति से पहले कुछ प्रकाशित नहीं होता।',
              )}
            />
          ) : (
            <div className="replay-list">
              {questionsQ.data!.map((q) => (
                <article key={q.id} className="replay-step-card">
                  <div className="row spread wrap-actions">
                    <strong>
                      v{q.version} · {q.promptText}
                    </strong>
                    <span className="intent-pill">
                      {q.verificationStatus} · {q.status}
                    </span>
                  </div>
                  <p className="text-sm muted">
                    {q.topicId} · {q.difficulty} · {q.maxMarks} marks
                    {q.expectedAnswer ? ` · Key: ${q.expectedAnswer}` : ''}
                  </p>
                  {q.status === 'draft' &&
                    q.verificationStatus !== 'rejected' && (
                      <button
                        type="button"
                        className="btn secondary composer-mini-btn"
                        onClick={() => approveQ.mutate(q.id)}
                      >
                        {t('Approve question', 'प्रश्न स्वीकृत करें')}
                      </button>
                    )}
                </article>
              ))}
            </div>
          )}
        </section>
      )}

      {tab === 'copilot' && (
        <section className="panel flow">
          <h2>{t('AI Teacher Copilot', 'AI शिक्षक कोपायलट')}</h2>
          <p className="text-sm muted">
            {t(
              'Generates editable drafts only — Copilot never autonomously publishes assignments or exams.',
              'केवल संपादन योग्य ड्राफ्ट बनाता है — स्वयं कभी प्रकाशित नहीं करता।',
            )}
          </p>
          <div className="row wrap-actions" style={{ gap: '10px' }}>
            <select
              className="teaching-mode-select"
              aria-label={t('Draft type', 'ड्राफ्ट प्रकार')}
              value={copilotType}
              onChange={(e) =>
                setCopilotType(e.target.value as 'lesson_plan' | 'rubric')
              }
            >
              <option value="lesson_plan">Lesson Plan</option>
              <option value="rubric">5-Mark Rubric</option>
            </select>
            <input
              style={{ flex: '1 1 260px' }}
              aria-label={t('Copilot prompt', 'कोपायलट प्रॉम्प्ट')}
              value={copilotPrompt}
              onChange={(e) => setCopilotPrompt(e.target.value)}
            />
            <button
              type="button"
              className="btn primary"
              disabled={generateDraft.isPending}
              onClick={() => generateDraft.mutate()}
            >
              {t('Generate draft', 'ड्राफ्ट बनाएँ')}
            </button>
          </div>
          <Failure error={generateDraft.error} />
          <div className="replay-list">
            {(draftsQ.data ?? []).map((d) => (
              <article key={d.id} className="replay-step-card">
                <div className="row spread wrap-actions">
                  <strong>{d.title}</strong>
                  <span className="intent-pill">
                    {d.status} · {d.provenance}
                  </span>
                </div>
                {d.status === 'draft' && (
                  <button
                    type="button"
                    className="btn secondary composer-mini-btn"
                    onClick={() => approveDraft.mutate(d.id)}
                  >
                    {t('Approve draft', 'ड्राफ्ट स्वीकृत करें')}
                  </button>
                )}
              </article>
            ))}
          </div>
        </section>
      )}

      {tab === 'exams' && (
        <section className="panel flow">
          <h2>{t('Exam Studio & Publishing', 'परीक्षा स्टूडियो')}</h2>
          <div className="row wrap-actions" style={{ gap: '10px' }}>
            <input
              style={{ flex: '1 1 220px' }}
              aria-label={t('Exam title', 'परीक्षा शीर्षक')}
              value={examTitle}
              onChange={(e) => setExamTitle(e.target.value)}
            />
            {classes.length > 0 && (
              <select
                className="teaching-mode-select"
                aria-label={t('Target class', 'लक्षित कक्षा')}
                value={activeClassId}
                onChange={(e) => setSelectedClassId(e.target.value)}
              >
                {classes.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            )}
            <button
              type="button"
              className="btn primary"
              disabled={createExam.isPending}
              onClick={() => createExam.mutate()}
            >
              {t('Create exam', 'परीक्षा बनाएँ')}
            </button>
          </div>
          <Failure error={createExam.error || publishExam.error} />
          <div className="replay-list">
            {(examsQ.data ?? []).map((ex) => (
              <article key={ex.id} className="replay-step-card">
                <div className="row spread wrap-actions">
                  <strong>{ex.title}</strong>
                  <span className="intent-pill">
                    {ex.status} · {ex.totalMarks} marks
                  </span>
                </div>
                {ex.status === 'draft' && (
                  <button
                    type="button"
                    className="btn secondary composer-mini-btn"
                    onClick={() => publishExam.mutate(ex.id)}
                  >
                    {t('Publish assessment', 'परीक्षा प्रकाशित करें')}
                  </button>
                )}
              </article>
            ))}
          </div>
        </section>
      )}

      {tab === 'heatmap' && (
        <section className="panel flow">
          <div className="row spread wrap-actions">
            <h2>{t('Classroom Intelligence', 'कक्षा हीटमैप विश्लेषण')}</h2>
            {classes.length > 0 && (
              <select
                className="teaching-mode-select"
                aria-label={t('Select class', 'कक्षा चुनें')}
                value={activeClassId}
                onChange={(e) => setSelectedClassId(e.target.value)}
              >
                {classes.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            )}
          </div>
          {!activeClassId ? (
            <EmptyState
              icon={<BarChart3 />}
              title={t('No classrooms yet', 'अभी कोई कक्षा नहीं')}
              description={t(
                'Create a classroom first to inspect aggregate heatmap intelligence.',
                'हीटमैप देखने के लिए पहले एक कक्षा बनाएँ।',
              )}
            />
          ) : intelQ.isPending ? (
            <Loading />
          ) : intelQ.data ? (
            <div className="flow" style={{ gap: '12px' }}>
              <p className="text-sm muted">{intelQ.data.disclaimer}</p>
              <div style={{ overflowX: 'auto' }}>
                <table className="motion-table">
                  <thead>
                    <tr>
                      <th>{t('Topic', 'विषय')}</th>
                      <th>{t('Status', 'स्थिति')}</th>
                      <th>{t('Students', 'छात्र')}</th>
                      <th>{t('Checks', 'जाँच')}</th>
                      <th>{t('Accuracy', 'सटीकता')}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {intelQ.data.cells.map((cell) => (
                      <tr key={cell.topicId}>
                        <td>{cell.topicLabel}</td>
                        <td>{cell.status.replace('_', ' ')}</td>
                        <td>{cell.distinctStudents}</td>
                        <td>{cell.observationCount}</td>
                        <td>
                          {cell.suppressed
                            ? t('Suppressed (<3)', 'गोपनीय (<3)')
                            : cell.accuracyPercent !== null
                              ? `${cell.accuracyPercent}%`
                              : '—'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ) : null}
        </section>
      )}

      {tab === 'adaptive' && (
        <section className="panel flow">
          <h2>{t('Adaptive Assignments', 'अनुकूलित असाइनमेंट')}</h2>
          <p className="text-sm muted">
            {t(
              'Pool-backed deterministic allocation across up to 1,000 enrolled students. Neutral baseline when evidence is missing.',
              '1,000 छात्रों तक सुरक्षित, संतुलित प्रश्न आवंटन।',
            )}
          </p>
          <div className="row wrap-actions" style={{ gap: '10px' }}>
            <input
              style={{ flex: '1 1 220px' }}
              aria-label={t(
                'Adaptive assignment title',
                'अनुकूलित असाइनमेंट शीर्षक',
              )}
              value={adaptTitle}
              onChange={(e) => setAdaptTitle(e.target.value)}
            />
            <button
              type="button"
              className="btn primary"
              disabled={
                !activeClassId ||
                approvedCount === 0 ||
                createAdaptive.isPending
              }
              onClick={() => createAdaptive.mutate()}
            >
              {t('Create adaptive draft', 'ड्राफ्ट बनाएँ')}
            </button>
          </div>
          <Failure error={createAdaptive.error || publishAdaptive.error} />
          <div className="replay-list">
            {(adaptiveQ.data ?? []).map((aa) => (
              <article key={aa.id} className="replay-step-card">
                <div className="row spread wrap-actions">
                  <strong>{aa.title}</strong>
                  <span className="intent-pill">
                    {aa.status} · {aa.allocatedStudentCount} allocated
                  </span>
                </div>
                {aa.status === 'draft' && (
                  <button
                    type="button"
                    className="btn secondary composer-mini-btn"
                    onClick={() => publishAdaptive.mutate(aa.id)}
                  >
                    {t('Publish & allocate', 'प्रकाशित और आवंटित करें')}
                  </button>
                )}
              </article>
            ))}
          </div>
        </section>
      )}
    </div>
  )
}
