import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  CalendarClock,
  CheckCircle2,
  ClipboardCheck,
  FileUp,
  Gauge,
  Layers,
  LockKeyhole,
  RefreshCw,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { EmptyState, Failure, Loading } from '../../components/shared/States'
import { useLocale } from '../../i18n/locale'
import { educationApi, type ExamSession } from '../../services/api/education'

type StudentTab =
  'planner' | 'exams' | 'readiness' | 'answersheet' | 'assignments'

function formatTimer(secs: number): string {
  const m = Math.floor(secs / 60)
  const s = secs % 60
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
}

export function StudentEducationView() {
  const { t, lang } = useLocale()
  const cache = useQueryClient()
  const [tab, setTab] = useState<StudentTab>('planner')

  // Study Planner state
  const [planTitle, setPlanTitle] = useState('Class 10 Maths Exam Plan')
  const [examDate, setExamDate] = useState(() =>
    new Date(Date.now() + 14 * 86400000).toISOString().slice(0, 10),
  )
  const [dailyMinutes, setDailyMinutes] = useState(60)

  // Exam Studio state
  const [examTitle, setExamTitle] = useState('Quadratic Timed Mock')
  const [activeSession, setActiveSession] = useState<ExamSession | null>(null)
  const [draftAnswers, setDraftAnswers] = useState<Record<number, string>>({})
  const [countdown, setCountdown] = useState(0)

  // AnswerSheet state
  const [sheetTitle, setSheetTitle] = useState('Practice Answer Sheet')
  const [selectedFiles, setSelectedFiles] = useState<File[]>([])

  const plansQ = useQuery({
    queryKey: ['study-plans'],
    queryFn: ({ signal }) => educationApi.listStudyPlans(signal),
  })
  const examsQ = useQuery({
    queryKey: ['exams-list'],
    queryFn: ({ signal }) => educationApi.listExams(signal),
  })
  const readinessQ = useQuery({
    queryKey: ['exam-readiness', lang],
    queryFn: ({ signal }) => educationApi.getReadiness(lang, signal),
  })
  const sheetsQ = useQuery({
    queryKey: ['answer-sheets'],
    queryFn: ({ signal }) => educationApi.listAnswerSheets(signal),
  })
  const variantsQ = useQuery({
    queryKey: ['student-adaptive'],
    queryFn: ({ signal }) => educationApi.listStudentVariants(signal),
  })

  // Server-authoritative countdown display
  useEffect(() => {
    if (!activeSession || activeSession.status !== 'in_progress') return
    const id = window.setInterval(() => {
      setCountdown((prev) => Math.max(0, prev - 1))
    }, 1000)
    return () => window.clearInterval(id)
  }, [activeSession])

  const createPlan = useMutation({
    mutationFn: () =>
      educationApi.createStudyPlan({
        title: planTitle,
        examDate,
        dailyMinutes,
        sessionMinutes: 30,
        topics: ['foundations', 'linear', 'quadratic'],
        language: lang,
      }),
    onSuccess: () => cache.invalidateQueries({ queryKey: ['study-plans'] }),
  })

  const completeTask = useMutation({
    mutationFn: (vars: { planId: string; taskId: number }) =>
      educationApi.updateStudyTask(vars.planId, vars.taskId, {
        status: 'completed',
      }),
    onSuccess: () => cache.invalidateQueries({ queryKey: ['study-plans'] }),
  })

  const regenPlan = useMutation({
    mutationFn: (planId: string) => educationApi.regenerateStudyPlan(planId),
    onSuccess: () => cache.invalidateQueries({ queryKey: ['study-plans'] }),
  })

  const createExam = useMutation({
    mutationFn: () =>
      educationApi.createExam({
        title: examTitle,
        topics: ['quadratic'],
        difficulty: 'standard',
        mode: 'timed_mock',
        durationMinutes: 20,
        questionCount: 2,
      }),
    onSuccess: () => cache.invalidateQueries({ queryKey: ['exams-list'] }),
  })

  const startExam = useMutation({
    mutationFn: (examId: string) => educationApi.startExam(examId),
    onSuccess: (sess) => {
      setActiveSession(sess)
      setCountdown(sess.remainingSeconds)
      const initial: Record<number, string> = {}
      for (const r of sess.responses) initial[r.snapshotId] = r.answerText
      setDraftAnswers(initial)
    },
  })

  const saveAnswer = useMutation({
    mutationFn: (vars: {
      sessionId: string
      snapshotId: number
      answerText: string
    }) =>
      educationApi.saveExamResponse(vars.sessionId, {
        snapshotId: vars.snapshotId,
        answerText: vars.answerText,
        workingLines: vars.answerText
          .split('\n')
          .map((s) => s.trim())
          .filter(Boolean),
      }),
    onSuccess: (sess) => {
      setActiveSession(sess)
      setCountdown(sess.remainingSeconds)
    },
  })

  const submitExam = useMutation({
    mutationFn: (sessionId: string) =>
      educationApi.submitExam(sessionId, `submit-${sessionId}`),
    onSuccess: (sess) => {
      setActiveSession(sess)
      setCountdown(0)
      void cache.invalidateQueries({ queryKey: ['exam-readiness', lang] })
      void cache.invalidateQueries({ queryKey: ['learning-dna', lang] })
    },
  })

  const uploadSheet = useMutation({
    mutationFn: () => educationApi.uploadAnswerSheet(sheetTitle, selectedFiles),
    onSuccess: () => {
      setSelectedFiles([])
      void cache.invalidateQueries({ queryKey: ['answer-sheets'] })
    },
  })

  const activePlan = plansQ.data?.[0]

  return (
    <div className="flow" style={{ gap: '18px' }}>
      <div
        className="ldna-tabs"
        role="tablist"
        aria-label={t('Education sections', 'शिक्षा अनुभाग')}
      >
        {(
          [
            ['planner', CalendarClock, t('Study Navigator', 'अध्ययन योजना')],
            ['exams', ClipboardCheck, t('Exam Studio', 'मॉक परीक्षा')],
            ['readiness', Gauge, t('Exam Readiness', 'परीक्षा तैयारी')],
            ['answersheet', FileUp, t('AnswerSheet AI', 'उत्तर पुस्तिका AI')],
            ['assignments', Layers, t('Adaptive Tasks', 'अनुकूलित कार्य')],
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

      {tab === 'planner' && (
        <section className="panel flow">
          <h2>{t('Study Navigator', 'अध्ययन योजनाकार')}</h2>
          <div className="row wrap-actions" style={{ gap: '10px' }}>
            <label style={{ flex: '1 1 200px' }}>
              {t('Plan title', 'योजना शीर्षक')}
              <input
                value={planTitle}
                onChange={(e) => setPlanTitle(e.target.value)}
              />
            </label>
            <label style={{ flex: '0 1 170px' }}>
              {t('Exam date', 'परीक्षा तिथि')}
              <input
                type="date"
                value={examDate}
                onChange={(e) => setExamDate(e.target.value)}
              />
            </label>
            <label style={{ flex: '0 1 130px' }}>
              {t('Daily min', 'दैनिक मिनट')}
              <input
                type="number"
                min={15}
                max={480}
                value={dailyMinutes}
                onChange={(e) => setDailyMinutes(Number(e.target.value))}
              />
            </label>
            <button
              type="button"
              className="btn primary"
              disabled={createPlan.isPending}
              onClick={() => createPlan.mutate()}
            >
              {t('Generate plan', 'योजना बनाएँ')}
            </button>
          </div>
          <Failure error={createPlan.error} />
          {plansQ.isPending ? (
            <Loading />
          ) : !activePlan ? (
            <EmptyState
              icon={<CalendarClock />}
              title={t('No study plan yet', 'अभी कोई अध्ययन योजना नहीं')}
              description={t(
                'Set your exam date and daily study budget to generate a realistic schedule.',
                'व्यावहारिक समय-सारणी बनाने के लिए परीक्षा तिथि और दैनिक समय चुनें।',
              )}
            />
          ) : (
            <div className="flow" style={{ gap: '10px' }}>
              <div className="row spread wrap-actions">
                <div>
                  <strong>{activePlan.title}</strong>
                  <p className="text-sm muted">{activePlan.summaryNote}</p>
                </div>
                <div className="row wrap-actions" style={{ gap: '8px' }}>
                  <span className="status-pill saved">
                    {activePlan.completedTasks} / {activePlan.totalTasks}{' '}
                    {t('completed', 'पूर्ण')}
                  </span>
                  <button
                    type="button"
                    className="btn secondary composer-mini-btn"
                    disabled={regenPlan.isPending}
                    onClick={() => regenPlan.mutate(activePlan.id)}
                  >
                    <RefreshCw />
                    {t('Regenerate', 'पुनः बनाएँ')}
                  </button>
                </div>
              </div>
              <div className="replay-list">
                {activePlan.tasks.slice(0, 8).map((task) => (
                  <article
                    key={task.id}
                    className={
                      'replay-step-card ' +
                      (task.status === 'completed' ? 'ok' : '')
                    }
                  >
                    <div className="row spread wrap-actions">
                      <strong>
                        {task.scheduledDate} · {task.title}
                      </strong>
                      <span className="intent-pill">
                        {task.durationMinutes} min
                      </span>
                    </div>
                    <p className="text-sm muted">{task.reason}</p>
                    <div className="row spread wrap-actions">
                      <span className="math text-sm">
                        {task.practicePrompt}
                      </span>
                      {task.status === 'completed' ? (
                        <span className="status-pill saved">
                          <CheckCircle2 /> {t('Done', 'पूर्ण')}
                        </span>
                      ) : (
                        <button
                          type="button"
                          className="btn secondary composer-mini-btn"
                          onClick={() =>
                            completeTask.mutate({
                              planId: activePlan.id,
                              taskId: task.id,
                            })
                          }
                        >
                          {t('Mark done', 'पूर्ण चिह्नित करें')}
                        </button>
                      )}
                    </div>
                  </article>
                ))}
              </div>
            </div>
          )}
        </section>
      )}

      {tab === 'exams' && (
        <section className="panel flow">
          <div className="row spread wrap-actions">
            <h2>{t('Exam Studio', 'मॉक परीक्षा स्टूडियो')}</h2>
            {activeSession && activeSession.status === 'in_progress' && (
              <span className="verified-badge lock">
                <LockKeyhole />
                <span>
                  {formatTimer(countdown)} · {t('Answer Locked', 'उत्तर लॉक है')}
                </span>
              </span>
            )}
          </div>

          {!activeSession ? (
            <>
              <div className="row wrap-actions" style={{ gap: '10px' }}>
                <label style={{ flex: '1 1 220px' }}>
                  {t('Mock exam title', 'परीक्षा शीर्षक')}
                  <input
                    value={examTitle}
                    onChange={(e) => setExamTitle(e.target.value)}
                  />
                </label>
                <button
                  type="button"
                  className="btn primary"
                  disabled={createExam.isPending}
                  onClick={() => createExam.mutate()}
                >
                  {t('Create timed mock', 'समयबद्ध मॉक बनाएँ')}
                </button>
              </div>
              <Failure error={createExam.error} />
              {examsQ.isPending ? (
                <Loading />
              ) : (examsQ.data?.length ?? 0) === 0 ? (
                <EmptyState
                  icon={<ClipboardCheck />}
                  title={t('No mock exams yet', 'अभी कोई मॉक परीक्षा नहीं')}
                  description={t(
                    'Create a timed practice mock or take a teacher-published class assessment.',
                    'समयबद्ध मॉक परीक्षा बनाएँ या शिक्षक द्वारा प्रकाशित परीक्षा दें।',
                  )}
                />
              ) : (
                <div className="atlas-grid">
                  {examsQ.data!.map((ex) => (
                    <article key={ex.id} className="atlas-node">
                      <strong>{ex.title}</strong>
                      <span className="text-sm muted">
                        {ex.questionCount} Q · {ex.totalMarks} marks ·{' '}
                        {ex.durationMinutes} min
                      </span>
                      <span className="intent-pill">{ex.mode}</span>
                      <button
                        type="button"
                        className="btn primary composer-mini-btn"
                        disabled={startExam.isPending}
                        onClick={() => startExam.mutate(ex.id)}
                      >
                        {t('Start / Resume', 'शुरू / जारी रखें')}
                      </button>
                    </article>
                  ))}
                </div>
              )}
            </>
          ) : (
            <div className="flow" style={{ gap: '12px' }}>
              <div className="row spread wrap-actions">
                <strong>
                  {activeSession.examTitle} · {activeSession.status}
                </strong>
                {activeSession.totalScore !== null &&
                  activeSession.totalScore !== undefined && (
                    <span className="status-pill saved">
                      {activeSession.totalScore} / {activeSession.maxScore}{' '}
                      marks
                    </span>
                  )}
              </div>
              {activeSession.questions.map((q) => {
                const resp = activeSession.responses.find(
                  (r) => r.snapshotId === q.snapshotId,
                )
                return (
                  <article key={q.snapshotId} className="replay-step-card">
                    <div className="row spread wrap-actions">
                      <strong>
                        Q{q.orderIndex}. {q.promptText}
                      </strong>
                      <span className="intent-pill">{q.maxMarks} marks</span>
                    </div>
                    {activeSession.status === 'in_progress' ? (
                      <div className="flow" style={{ gap: '6px' }}>
                        <textarea
                          rows={2}
                          className="math"
                          aria-label={`Answer for question ${q.orderIndex}`}
                          placeholder="e.g. (x - 2)(x - 3) = 0&#10;x = 2 or x = 3"
                          value={draftAnswers[q.snapshotId] ?? ''}
                          onChange={(e) =>
                            setDraftAnswers((prev) => ({
                              ...prev,
                              [q.snapshotId]: e.target.value,
                            }))
                          }
                        />
                        <button
                          type="button"
                          className="btn secondary composer-mini-btn"
                          onClick={() =>
                            saveAnswer.mutate({
                              sessionId: activeSession.id,
                              snapshotId: q.snapshotId,
                              answerText: draftAnswers[q.snapshotId] ?? '',
                            })
                          }
                        >
                          {t('Save draft', 'ड्राफ्ट सहेजें')}
                        </button>
                      </div>
                    ) : (
                      <div className="flow" style={{ gap: '4px' }}>
                        <p className="math text-sm">
                          {resp?.answerText || '(blank)'}
                        </p>
                        <p className="text-sm muted">{resp?.feedbackText}</p>
                        {resp?.suggestedScore !== null &&
                          resp?.suggestedScore !== undefined && (
                            <span className="status-pill saved">
                              {resp.suggestedScore} / {resp.maxScore}
                            </span>
                          )}
                      </div>
                    )}
                  </article>
                )
              })}
              <div className="row wrap-actions" style={{ gap: '8px' }}>
                {activeSession.status === 'in_progress' && (
                  <button
                    type="button"
                    className="btn primary"
                    disabled={submitExam.isPending}
                    onClick={() => submitExam.mutate(activeSession.id)}
                  >
                    {t('Submit exam', 'परीक्षा जमा करें')}
                  </button>
                )}
                <button
                  type="button"
                  className="btn secondary"
                  onClick={() => setActiveSession(null)}
                >
                  {t('Back to exams', 'परीक्षाओं पर वापस')}
                </button>
              </div>
              <Failure error={submitExam.error || saveAnswer.error} />
            </div>
          )}
        </section>
      )}

      {tab === 'readiness' && (
        <section className="panel flow">
          <h2>{t('Exam Readiness', 'परीक्षा तैयारी')}</h2>
          {readinessQ.isPending ? (
            <Loading />
          ) : readinessQ.error ? (
            <Failure error={readinessQ.error} retry={readinessQ.refetch} />
          ) : (
            readinessQ.data && (
              <div className="flow" style={{ gap: '12px' }}>
                <div className="notice">
                  <span>
                    <strong>{readinessQ.data.overallLabel}</strong>
                    {readinessQ.data.overallReadinessPercent !== null
                      ? ` · ${readinessQ.data.overallReadinessPercent}%`
                      : ''}{' '}
                    — {readinessQ.data.disclaimer}
                  </span>
                </div>
                <div className="atlas-grid">
                  {readinessQ.data.topics.map((tp) => (
                    <article key={tp.topicId} className="atlas-node">
                      <strong>{tp.topicLabel}</strong>
                      <span className={`atlas-state-pill ${tp.status}`}>
                        {tp.status.replace('_', ' ')}
                        {tp.scorePercent !== null
                          ? ` · ${tp.scorePercent}%`
                          : ''}
                      </span>
                      <span className="text-sm muted">
                        {tp.distinctProblems} distinct ·{' '}
                        {tp.independentExamCount} exam
                      </span>
                      <p className="text-sm muted">{tp.recommendedAction}</p>
                    </article>
                  ))}
                </div>
              </div>
            )
          )}
        </section>
      )}

      {tab === 'answersheet' && (
        <section className="panel flow">
          <h2>{t('AnswerSheet AI', 'उत्तर पुस्तिका मूल्यांकन AI')}</h2>
          <p className="text-sm muted">
            {t(
              'Direct Gemini multimodal page understanding followed by SymPy Smart Marking. Upload PNG, JPEG, or WebP page images (up to 10 pages, 5 MB each).',
              'सीधे Gemini मल्टीमॉडल विश्लेषण और SymPy स्मार्ट मार्किंग। PNG, JPEG या WebP पृष्ठ चित्र अपलोड करें।',
            )}
          </p>
          <div className="row wrap-actions" style={{ gap: '10px' }}>
            <label style={{ flex: '1 1 200px' }}>
              {t('Submission title', 'शीर्षक')}
              <input
                value={sheetTitle}
                onChange={(e) => setSheetTitle(e.target.value)}
              />
            </label>
            <label style={{ flex: '1 1 200px' }}>
              {t('Page images', 'पृष्ठ चित्र')}
              <input
                type="file"
                accept="image/png,image/jpeg,image/webp"
                multiple
                onChange={(e) =>
                  setSelectedFiles(Array.from(e.target.files ?? []))
                }
              />
            </label>
            <button
              type="button"
              className="btn primary"
              disabled={selectedFiles.length === 0 || uploadSheet.isPending}
              onClick={() => uploadSheet.mutate()}
            >
              {t('Upload & review', 'अपलोड करें')}
            </button>
          </div>
          <Failure error={uploadSheet.error} />
          {(sheetsQ.data?.length ?? 0) === 0 ? (
            <EmptyState
              icon={<FileUp />}
              title={t(
                'No answer sheets uploaded yet',
                'अभी कोई उत्तर पुस्तिका अपलोड नहीं की गई',
              )}
              description={t(
                'Upload handwritten page images to review extracted steps and rubric marks.',
                'हस्तलिखित पृष्ठ अपलोड कर चरण और अंक समीक्षा करें।',
              )}
            />
          ) : (
            <div className="replay-list">
              {sheetsQ.data!.map((sh) => (
                <article key={sh.id} className="replay-step-card">
                  <div className="row spread wrap-actions">
                    <strong>{sh.title}</strong>
                    <span className="intent-pill">
                      {sh.status} · {sh.pages.length} page(s)
                    </span>
                  </div>
                  <p className="text-sm muted">
                    Source: {sh.extractionSource}
                    {sh.flags.length > 0
                      ? ` · Flags: ${sh.flags.join(', ')}`
                      : ''}
                  </p>
                </article>
              ))}
            </div>
          )}
        </section>
      )}

      {tab === 'assignments' && (
        <section className="panel flow">
          <h2>{t('Adaptive Assignments', 'अनुकूलित असाइनमेंट')}</h2>
          {(variantsQ.data?.length ?? 0) === 0 ? (
            <EmptyState
              icon={<Layers />}
              title={t(
                'No adaptive assignments yet',
                'अभी कोई अनुकूलित असाइनमेंट नहीं',
              )}
              description={t(
                'Personalized variants published by your teachers will appear here with protected answer keys.',
                'शिक्षकों द्वारा प्रकाशित अनुकूलित कार्य यहाँ दिखाई देंगे।',
              )}
            />
          ) : (
            <div className="replay-list">
              {variantsQ.data!.map((v) => (
                <article key={v.assignmentId} className="replay-step-card">
                  <div className="row spread wrap-actions">
                    <strong>{v.title}</strong>
                    <span className="intent-pill">{v.variantTier}</span>
                  </div>
                  <p className="text-sm muted">{v.allocationReason}</p>
                </article>
              ))}
            </div>
          )}
        </section>
      )}
    </div>
  )
}
