import { useQuery } from '@tanstack/react-query'
import { ArrowRight, NotebookPen } from 'lucide-react'
import { Link, useSearchParams } from 'react-router'
import { useLocale } from '../../i18n/locale'
import { Failure, Loading } from '../../components/shared/States'
import { study } from '../../services/api/study'

export default function History() {
  const { t } = useLocale()
  const [params, set] = useSearchParams()
  const assigned = params.get('mode') === 'class'
  const result = useQuery({
    queryKey: ['history', assigned],
    queryFn: ({ signal }) => study.history(assigned, signal),
  })
  return (
    <div className="flow">
      <div className="row spread wrap-actions">
        <h1>{t('History', 'इतिहास')}</h1>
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
      </div>
      {result.isPending ? (
        <Loading />
      ) : result.error ? (
        <Failure error={result.error} retry={result.refetch} />
      ) : (
        <section className="panel flow">
          {result.data.length === 0 ? (
            <>
              <NotebookPen />
              <h2>{t('No saved work yet', 'अभी कोई काम सहेजा नहीं है')}</h2>
              <Link className="link" to={assigned ? '/classes' : '/practice'}>
                {assigned
                  ? t('Open classes', 'कक्षाएँ खोलें')
                  : t('Start practice', 'अभ्यास शुरू करें')}
              </Link>
            </>
          ) : (
            result.data.map((row) => (
              <Link
                key={row.id}
                className="row spread list-item"
                to={'/practice?resume=' + encodeURIComponent(row.id)}
              >
                <span className="math">{row.problem}</span>
                <span className="row">
                  {row.submitted
                    ? t('Submitted', 'जमा किया')
                    : t('Resume', 'जारी रखें')}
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
