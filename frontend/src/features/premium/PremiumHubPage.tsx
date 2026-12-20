import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Award,
  Bell,
  BookMarked,
  Bookmark,
  Clock,
  Download,
  MessageSquareText,
  Mic,
  Sigma,
  Star,
  Trash2,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import {
  EmptyState,
  Failure,
  Loading,
  PageHeader,
} from '../../components/shared/States'
import { useLocale } from '../../i18n/locale'
import { premiumApi } from '../../services/api/premium'
import '../learning_dna/learning_dna.css'
import { ArcVoicePanel } from './ArcVoice'

type PremiumTab =
  | 'notes'
  | 'formulas'
  | 'focus'
  | 'chats'
  | 'notifications'
  | 'achievements'
  | 'voice'

function fmtSec(secs: number): string {
  const m = Math.floor(secs / 60)
  const s = secs % 60
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
}

export default function PremiumHubPage() {
  const { t, lang } = useLocale()
  const cache = useQueryClient()
  const [tab, setTab] = useState<PremiumTab>('notes')

  // ArcNotes state
  const [noteTitle, setNoteTitle] = useState('')
  const [noteBody, setNoteBody] = useState('')
  const [noteFormula, setNoteFormula] = useState('')
  const [noteSearch, setNoteSearch] = useState('')

  // Formula Vault state
  const [formulaSearch, setFormulaSearch] = useState('')

  // Chat Studio state
  const [chatSearch, setChatSearch] = useState('')

  // Focus Studio state
  const [focusLabel, setFocusLabel] = useState('Quadratic Practice Session')
  const [focusMinutes, setFocusMinutes] = useState(25)
  const [focusRemaining, setFocusRemaining] = useState(0)

  const notesQ = useQuery({
    queryKey: ['arcnotes', noteSearch],
    queryFn: ({ signal }) => premiumApi.listNotes(noteSearch, signal),
  })
  const formulasQ = useQuery({
    queryKey: ['formulas', formulaSearch],
    queryFn: ({ signal }) => premiumApi.listFormulas(formulaSearch, signal),
  })
  const chatsQ = useQuery({
    queryKey: ['chat-studio', chatSearch],
    queryFn: ({ signal }) => premiumApi.listConversations(chatSearch, signal),
  })
  const notifQ = useQuery({
    queryKey: ['notifications'],
    queryFn: ({ signal }) => premiumApi.listNotifications(signal),
  })
  const achQ = useQuery({
    queryKey: ['achievements'],
    queryFn: ({ signal }) => premiumApi.listAchievements(signal),
  })
  const focusQ = useQuery({
    queryKey: ['focus-session'],
    queryFn: ({ signal }) => premiumApi.getFocus(signal),
  })

  useEffect(() => {
    const sess = focusQ.data
    if (!sess || sess.status !== 'running') return
    const tick = () => {
      const left = Math.max(
        0,
        Math.round((new Date(sess.endsAt).getTime() - Date.now()) / 1000),
      )
      setFocusRemaining(left)
    }
    tick()
    const id = window.setInterval(tick, 1000)
    return () => window.clearInterval(id)
  }, [focusQ.data])

  const createNote = useMutation({
    mutationFn: () =>
      premiumApi.createNote({
        notebookName: 'Personal',
        topicId: 'algebra',
        title: noteTitle.trim(),
        contentText: noteBody.trim(),
        formulaText: noteFormula.trim(),
        sourceType: 'user_note',
        provenance: 'user_authored',
      }),
    onSuccess: () => {
      setNoteTitle('')
      setNoteBody('')
      setNoteFormula('')
      void cache.invalidateQueries({ queryKey: ['arcnotes'] })
    },
  })

  const deleteNote = useMutation({
    mutationFn: (id: string) => premiumApi.deleteNote(id),
    onSuccess: () => cache.invalidateQueries({ queryKey: ['arcnotes'] }),
  })

  const bookmarkNote = useMutation({
    mutationFn: (vars: { id: string; next: boolean }) =>
      premiumApi.toggleBookmark(vars.id, vars.next),
    onSuccess: () => cache.invalidateQueries({ queryKey: ['arcnotes'] }),
  })

  const favFormula = useMutation({
    mutationFn: (id: string) => premiumApi.toggleFavorite(id),
    onSuccess: () => cache.invalidateQueries({ queryKey: ['formulas'] }),
  })

  const startFocus = useMutation({
    mutationFn: () =>
      premiumApi.startFocus({
        label: focusLabel,
        durationMinutes: focusMinutes,
        breakMinutes: 5,
      }),
    onSuccess: (s) => {
      cache.setQueryData(['focus-session'], s)
      setFocusRemaining(s.remainingSeconds)
    },
  })

  const focusAction = useMutation({
    mutationFn: (vars: {
      id: string
      action: 'pause' | 'resume' | 'complete' | 'stop'
    }) => premiumApi.transitionFocus(vars.id, vars.action),
    onSuccess: (s) => cache.setQueryData(['focus-session'], s),
  })

  const markAllRead = useMutation({
    mutationFn: () => premiumApi.markAllRead(),
    onSuccess: () => cache.invalidateQueries({ queryKey: ['notifications'] }),
  })

  const exportNotePdf = useMutation({
    mutationFn: async (n: {
      title: string
      contentText: string
      formulaText: string
      provenance: string
    }) => {
      const blob = await premiumApi.exportPdf({
        title: n.title,
        bodyLines: n.contentText.split('\n').filter(Boolean),
        formula: n.formulaText,
        provenanceLabel: n.provenance,
        language: lang,
      })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = 'axiomarc-note.pdf'
      a.click()
      URL.revokeObjectURL(url)
    },
  })

  const activeFocus = focusQ.data

  return (
    <div className="flow" style={{ maxWidth: '1080px', gap: '20px' }}>
      <PageHeader
        eyebrow={t('AxiomArc Premium Suite', 'AxiomArc प्रीमियम सुइट')}
        title={t('Notes, Formulas & Focus', 'नोट्स, सूत्र एवं फ़ोकस')}
        subtitle={t(
          'ArcNotes, Formula Vault, Focus Studio, Chat Studio, ArcConnect notifications, ArcAchievements, ArcVoice, and ArcShare PDF export.',
          'आर्कनोट्स, सूत्र कोष, फ़ोकस स्टूडियो, चैट स्टूडियो, सूचनाएँ, उपलब्धियाँ, वॉइस और PDF निर्यात।',
        )}
      />

      <div
        className="ldna-tabs"
        role="tablist"
        aria-label={t('Premium Suite sections', 'प्रीमियम अनुभाग')}
      >
        {(
          [
            ['notes', BookMarked, t('ArcNotes', 'नोटबुक')],
            ['formulas', Sigma, t('Formula Vault', 'सूत्र कोष')],
            ['focus', Clock, t('Focus Studio', 'फ़ोकस')],
            ['chats', MessageSquareText, t('Chat Studio', 'चैट स्टूडियो')],
            [
              'notifications',
              Bell,
              t(
                `Alerts${notifQ.data?.unreadCount ? ` (${notifQ.data.unreadCount})` : ''}`,
                'सूचनाएँ',
              ),
            ],
            ['achievements', Award, t('Achievements', 'उपलब्धियाँ')],
            ['voice', Mic, t('ArcVoice', 'आर्कवॉइस')],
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

      {tab === 'notes' && (
        <section className="panel flow">
          <h2>{t('ArcNotes — Smart Notebook', 'आर्कनोट्स — स्मार्ट नोटबुक')}</h2>
          <div className="flow" style={{ gap: '8px' }}>
            <input
              aria-label={t('Note title', 'नोट शीर्षक')}
              placeholder={t(
                'Note title (e.g. Sign check on quadratic)',
                'नोट शीर्षक',
              )}
              value={noteTitle}
              onChange={(e) => setNoteTitle(e.target.value)}
            />
            <input
              className="math"
              aria-label={t('Formula', 'सूत्र')}
              placeholder={t('Optional formula (e.g. Δ = b² - 4ac)', 'सूत्र')}
              value={noteFormula}
              onChange={(e) => setNoteFormula(e.target.value)}
            />
            <textarea
              rows={2}
              aria-label={t('Note content', 'नोट विवरण')}
              placeholder={t(
                'Write your explanation, formula takeaway, or mistake fix…',
                'अपनी टिप्पणी या सुधार लिखें…',
              )}
              value={noteBody}
              onChange={(e) => setNoteBody(e.target.value)}
            />
            <button
              type="button"
              className="btn primary"
              style={{ justifySelf: 'start', width: 'auto' }}
              disabled={!noteTitle.trim() || createNote.isPending}
              onClick={() => createNote.mutate()}
            >
              {t('Save note', 'नोट सहेजें')}
            </button>
          </div>
          <input
            aria-label={t('Search notes', 'नोट खोजें')}
            placeholder={t('Search your private notes…', 'निजी नोट खोजें…')}
            value={noteSearch}
            onChange={(e) => setNoteSearch(e.target.value)}
          />
          <Failure error={createNote.error} />
          {notesQ.isPending ? (
            <Loading />
          ) : (notesQ.data?.length ?? 0) === 0 ? (
            <EmptyState
              icon={<BookMarked />}
              title={t('No notes saved yet', 'अभी कोई नोट नहीं')}
              description={t(
                'Private notes stay isolated to your account and never leak locked answers.',
                'निजी नोट केवल आपके खाते तक सीमित रहते हैं।',
              )}
            />
          ) : (
            <div className="replay-list">
              {notesQ.data!.map((n) => (
                <article key={n.id} className="replay-step-card">
                  <div className="row spread wrap-actions">
                    <strong>{n.title}</strong>
                    <span className="intent-pill">{n.provenance}</span>
                  </div>
                  {n.formulaText && (
                    <div className="math text-sm">
                      <strong>{n.formulaText}</strong>
                    </div>
                  )}
                  <p className="text-sm">{n.contentText}</p>
                  <div className="row wrap-actions" style={{ gap: '8px' }}>
                    <button
                      type="button"
                      className="btn secondary composer-mini-btn"
                      onClick={() =>
                        bookmarkNote.mutate({
                          id: n.id,
                          next: !n.isBookmarked,
                        })
                      }
                    >
                      <Bookmark />
                      {n.isBookmarked
                        ? t('Bookmarked', 'सहेजा गया')
                        : t('Bookmark', 'बुकमार्क')}
                    </button>
                    <button
                      type="button"
                      className="btn secondary composer-mini-btn"
                      onClick={() => exportNotePdf.mutate(n)}
                    >
                      <Download />
                      {t('Export PDF', 'PDF निर्यात')}
                    </button>
                    <button
                      type="button"
                      className="btn ghost composer-mini-btn"
                      onClick={() => deleteNote.mutate(n.id)}
                    >
                      <Trash2 />
                      {t('Delete', 'हटाएँ')}
                    </button>
                  </div>
                </article>
              ))}
            </div>
          )}
        </section>
      )}

      {tab === 'formulas' && (
        <section className="panel flow">
          <h2>{t('AI Formula Vault', 'AI सूत्र कोष')}</h2>
          <input
            aria-label={t('Search formulas', 'सूत्र खोजें')}
            placeholder={t(
              'Search maths or physics formulas…',
              'गणित या भौतिकी सूत्र खोजें…',
            )}
            value={formulaSearch}
            onChange={(e) => setFormulaSearch(e.target.value)}
          />
          {formulasQ.isPending ? (
            <Loading />
          ) : (
            <div className="atlas-grid">
              {(formulasQ.data ?? []).map((f) => (
                <article key={f.id} className="atlas-node">
                  <div className="row spread wrap-actions">
                    <span className="intent-pill">{f.subject}</span>
                    <button
                      type="button"
                      className="btn ghost composer-mini-btn"
                      aria-label={
                        f.isFavorite
                          ? `Remove ${f.name} from favorites`
                          : `Bookmark ${f.name}`
                      }
                      onClick={() => favFormula.mutate(f.id)}
                    >
                      <Star />
                    </button>
                  </div>
                  <strong>{f.name}</strong>
                  <div className="math text-sm">
                    <strong>{f.expression}</strong>
                  </div>
                  <p className="text-sm muted">{f.explanation}</p>
                  <p className="text-sm muted">
                    {f.provenance === 'sympy_checked'
                      ? t('SymPy checked', 'SymPy जाँच')
                      : t('Curated standard', 'मानक संदर्भ')}
                  </p>
                </article>
              ))}
            </div>
          )}
        </section>
      )}

      {tab === 'focus' && (
        <section className="panel flow">
          <h2>{t('Focus Studio', 'फ़ोकस स्टूडियो')}</h2>
          <p className="text-sm muted">
            {t(
              'Distraction-free timestamp timer. Completely separate from authoritative Exam Studio timers; time alone never grants mastery.',
              'अध्ययन फ़ोकस टाइमर — परीक्षा टाइमर से पूर्णतः अलग।',
            )}
          </p>
          <div className="row wrap-actions" style={{ gap: '10px' }}>
            <input
              style={{ flex: '1 1 200px' }}
              aria-label={t('Focus session goal', 'फ़ोकस लक्ष्य')}
              value={focusLabel}
              onChange={(e) => setFocusLabel(e.target.value)}
            />
            <input
              type="number"
              min={5}
              max={120}
              style={{ width: '90px' }}
              aria-label={t('Duration minutes', 'अवधि मिनट')}
              value={focusMinutes}
              onChange={(e) => setFocusMinutes(Number(e.target.value))}
            />
            <button
              type="button"
              className="btn primary"
              onClick={() => startFocus.mutate()}
            >
              {t('Start focus', 'फ़ोकस शुरू करें')}
            </button>
          </div>
          {activeFocus && (
            <div className="replay-step-card">
              <div className="row spread wrap-actions">
                <strong>{activeFocus.label}</strong>
                <span className="status-pill saved">
                  {activeFocus.status === 'running'
                    ? fmtSec(focusRemaining)
                    : activeFocus.status}
                </span>
              </div>
              <div className="row wrap-actions" style={{ gap: '8px' }}>
                {activeFocus.status === 'running' && (
                  <button
                    type="button"
                    className="btn secondary composer-mini-btn"
                    onClick={() =>
                      focusAction.mutate({
                        id: activeFocus.id,
                        action: 'pause',
                      })
                    }
                  >
                    {t('Pause', 'रोकें')}
                  </button>
                )}
                {activeFocus.status !== 'completed' && (
                  <button
                    type="button"
                    className="btn secondary composer-mini-btn"
                    onClick={() =>
                      focusAction.mutate({
                        id: activeFocus.id,
                        action: 'complete',
                      })
                    }
                  >
                    {t('Complete', 'पूर्ण करें')}
                  </button>
                )}
              </div>
            </div>
          )}
        </section>
      )}

      {tab === 'chats' && (
        <section className="panel flow">
          <h2>{t('Chat Studio', 'चैट स्टूडियो')}</h2>
          <input
            aria-label={t('Search conversations', 'चैट खोजें')}
            placeholder={t(
              'Search your private conversations…',
              'अपनी निजी चैट खोजें…',
            )}
            value={chatSearch}
            onChange={(e) => setChatSearch(e.target.value)}
          />
          {(chatsQ.data?.length ?? 0) === 0 ? (
            <EmptyState
              icon={<MessageSquareText />}
              title={t('No conversations found', 'कोई चैट नहीं मिली')}
              description={t(
                'Conversations created in AI Tutor appear here for renaming, pinning, folders, and archiving.',
                'AI ट्यूटर में बनी चैट यहाँ व्यवस्थित की जा सकती हैं।',
              )}
            />
          ) : (
            <div className="replay-list">
              {chatsQ.data!.map((c) => (
                <article key={c.id} className="replay-step-card">
                  <div className="row spread wrap-actions">
                    <strong>{c.title}</strong>
                    <span className="intent-pill">
                      {c.isPinned ? 'Pinned · ' : ''}
                      {c.folder || 'General'} · {c.messageCount} msg
                    </span>
                  </div>
                </article>
              ))}
            </div>
          )}
        </section>
      )}

      {tab === 'notifications' && (
        <section className="panel flow">
          <div className="row spread wrap-actions">
            <h2>{t('ArcConnect Notifications', 'सूचना केंद्र')}</h2>
            <button
              type="button"
              className="btn secondary composer-mini-btn"
              onClick={() => markAllRead.mutate()}
            >
              {t('Mark all read', 'सभी पढ़ा हुआ चिह्नित करें')}
            </button>
          </div>
          {(notifQ.data?.items.length ?? 0) === 0 ? (
            <EmptyState
              icon={<Bell />}
              title={t('No notifications yet', 'अभी कोई सूचना नहीं')}
              description={t(
                'Published assignments, exams, and milestones appear here automatically.',
                'प्रकाशित असाइनमेंट, परीक्षाएँ और उपलब्धियाँ यहाँ दिखेंगी।',
              )}
            />
          ) : (
            <div className="replay-list">
              {notifQ.data!.items.map((n) => (
                <article
                  key={n.id}
                  className={'replay-step-card ' + (n.isRead ? '' : 'ok')}
                >
                  <strong>{n.title}</strong>
                  <p className="text-sm muted">{n.body}</p>
                </article>
              ))}
            </div>
          )}
        </section>
      )}

      {tab === 'achievements' && (
        <section className="panel flow">
          <h2>{t('ArcAchievements', 'उपलब्धियाँ')}</h2>
          <p className="text-sm muted">
            {t(
              'Earned strictly from distinct SymPy-verified activity — never from repeated problems, retries, or open-tab time.',
              'केवल सत्यापित अभ्यास और विविध प्रश्नों पर आधारित उपलब्धियाँ।',
            )}
          </p>
          <div className="atlas-grid">
            {(achQ.data ?? []).map((a) => (
              <article key={a.id} className="atlas-node">
                <div className="row spread wrap-actions">
                  <strong>{a.title}</strong>
                  <span className="atlas-state-pill">
                    {a.unlocked
                      ? t('Unlocked', 'अनलॉक')
                      : `${a.progressCurrent}/${a.progressTarget}`}
                  </span>
                </div>
                <p className="text-sm muted">{a.description}</p>
              </article>
            ))}
          </div>
        </section>
      )}

      {tab === 'voice' && (
        <section className="panel flow">
          <h2>{t('ArcVoice — Voice Tutor', 'आर्कवॉइस — वॉइस ट्यूटर')}</h2>
          <ArcVoicePanel />
        </section>
      )}
    </div>
  )
}
