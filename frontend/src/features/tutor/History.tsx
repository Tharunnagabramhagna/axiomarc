import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ArrowRight, NotebookPen } from 'lucide-react'
import { Link, useSearchParams } from 'react-router'
import { useLocale } from '../../i18n/locale'
import {
  EmptyState,
  Failure,
  PageHeader,
  Skeleton,
} from '../../components/shared/States'
import { study } from '../../services/api/study'
import './tutor.css'

export default function History() {
  const { t } = useLocale()
  const [params, set] = useSearchParams()
  const [query, setQuery] = useState('')
  const assigned = params.get('mode') === 'class'
  const result = useQuery({
    queryKey: ['history', assigned],
    queryFn: ({ signal }) => study.history(assigned, signal),
  })
  const rows = (result.data ?? []).filter((row) =>
    query.trim()
      ? row.problem.toLowerCase().includes(query.trim().toLowerCase())
      : true,
  )

  return (
    <div className="flow">
      <PageHeader
        eyebrow={
          assigned
            ? t('Classroom work', 'कक्षा कार्य')
            : t('Private learning', 'निजी अभ्यास')
        }
        title={t('History', 'इतिहास')}
        subtitle={
          assigned
            ? t(
                'Saved and submitted classwork attempts.',
                'सहेजे और जमा किए गए कक्षा असाइनमेंट प्रयास।',
              )
            : t(
                'Your private practice attempts stay separate from classwork.',
                'आपका निजी अभ्यास कक्षा के काम से पूरी तरह अलग रहता है।',
              )
        }
        actions={
          <div className="segments">
            {[
              t('Private practice', 'निजी अभ्यास'),
              t('Assignments', 'असाइनमेंट'),
            ].map((label, i) => (
              <button
                type="button"
                key={i}
                aria-pressed={assigned === (i === 1)}
                onClick={() => set({ mode: i ? 'class' : 'private' })}
              >
                {label}
              </button>
            ))}
          </div>
        }
      />

      {result.isPending ? (
        <div className="panel">
          <Skeleton rows={3} height={52} />
        </div>
      ) : result.error ? (
        <Failure error={result.error} retry={result.refetch} />
      ) : (
        <section className="panel flow">
          {(result.data ?? []).length > 0 && (
            <div className="history-toolbar">
              <span className="text-sm muted">
                {rows.length} {t('items', 'परिणाम')}
              </span>
              <input
                type="search"
                className="history-search"
                aria-label={t('Filter saved work', 'सहेजा काम खोजें')}
                placeholder={t('Filter by problem…', 'प्रश्न से खोजें…')}
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
            </div>
          )}

          {result.data.length === 0 ? (
            <EmptyState
              icon={<NotebookPen />}
              title={t('No saved work yet', 'अभी कोई काम सहेजा नहीं है')}
              description={
                assigned
                  ? t(
                      'Open an assignment from your classes to save and submit your steps.',
                      'अपने चरण सहेजने और जमा करने के लिए कक्षा से असाइनमेंट खोलें।',
                    )
                  : t(
                      'Start a private practice session to save your working here.',
                      'यहाँ अपना काम सहेजने के लिए निजी अभ्यास शुरू करें।',
                    )
              }
              action={
                <Link
                  className="btn primary"
                  to={assigned ? '/classes' : '/practice'}
                >
                  {assigned
                    ? t('Open classes', 'कक्षाएँ खोलें')
                    : t('Start practice', 'अभ्यास शुरू करें')}
                </Link>
              }
            />
          ) : rows.length === 0 ? (
            <p className="muted">
              {t('No matching saved work.', 'कोई मिलता-जुलता काम नहीं मिला।')}
            </p>
          ) : (
            rows.map((row) => (
              <Link
                key={row.id}
                className="row spread list-item"
                to={'/practice?resume=' + encodeURIComponent(row.id)}
              >
                <span className="math">{row.problem}</span>
                <span className="row">
                  <span className="badge">
                    {row.submitted
                      ? t('Submitted', 'जमा किया')
                      : t('Resume', 'जारी रखें')}
                  </span>
                  <ArrowRight />
                </span>
              </Link>
            ))
          )}
        </section>
      )}
    </div>
  )
}
