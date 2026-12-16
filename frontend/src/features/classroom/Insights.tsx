import { useId, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ChartColumn, ShieldCheck } from 'lucide-react'
import { useLocale } from '../../i18n/locale'
import { EmptyState, Failure, Skeleton } from '../../components/shared/States'
import { classroomApi } from '../../services/api/classroom'
import type { Assignment } from '../../services/api/school'

export function Insights({
  room,
  items,
}: {
  room: string
  items: Assignment[]
}) {
  const { t, lang } = useLocale()
  const filterId = useId()
  const [filter, setFilter] = useState('')
  const result = useQuery({
    queryKey: ['insights', room, filter, lang],
    queryFn: ({ signal }) => classroomApi.insights(room, filter, signal, lang),
    staleTime: 0,
  })
  const rows = result.data ?? []
  const max = Math.max(1, ...rows.map((r) => r.count ?? 0))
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
  const formatLabel = (row: (typeof rows)[number]) =>
    row.categoryLabel ??
    labels[row.label] ??
    row.label
      .toLowerCase()
      .replaceAll('_', ' ')
      .replace(/\b\w/g, (c) => c.toUpperCase())
  const visibleCount = rows.filter((r) => r.count !== null).length
  const suppressedCount = rows.length - visibleCount

  return (
    <div className="panel flow">
      <div className="row spread wrap-actions">
        <div className="flow" style={{ gap: '4px' }}>
          <h2>{t('Common misconceptions', 'आम गलतियाँ')}</h2>
          <p className="text-sm muted">
            {t(
              'Distinct students per misconception. A student can appear in more than one category.',
              'हर गलती के लिए अलग-अलग छात्रों की संख्या। एक छात्र कई श्रेणियों में हो सकता है।',
            )}
          </p>
        </div>
        <div className="field">
          <label htmlFor={filterId}>{t('Assignment', 'असाइनमेंट')}</label>
          <select
            id={filterId}
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
          >
            <option value="">
              {t('All published assignments', 'सभी प्रकाशित असाइनमेंट')}
            </option>
            {items
              .filter((a) => a.published)
              .map((a) => (
                <option value={a.id} key={a.id}>
                  {a.title}
                </option>
              ))}
          </select>
        </div>
      </div>

      {result.isPending ? (
        <Skeleton rows={3} height={36} />
      ) : result.error ? (
        <Failure error={result.error} retry={result.refetch} />
      ) : !rows.length ? (
        <EmptyState
          icon={<ChartColumn />}
          title={t(
            'No class insights are available for this selection.',
            'इस चयन के लिए अभी कोई आँकड़े उपलब्ध नहीं हैं।',
          )}
          description={t(
            'Insights appear once enough distinct students attempt published classwork.',
            'प्रकाशित कक्षा कार्य हल करने वाले पर्याप्त छात्रों के बाद आँकड़े दिखेंगे।',
          )}
        />
      ) : (
        <>
          <div className="insights-summary">
            <div className="stat-chip">
              <span>{t('Categories shown', 'दिखाई गई श्रेणियाँ')}</span>
              <strong>{visibleCount}</strong>
            </div>
            <div className="stat-chip">
              <span>{t('Suppressed groups', 'गोपनीय समूह')}</span>
              <strong>{suppressedCount}</strong>
            </div>
          </div>
          <table>
            <caption className="sr-only">
              {t('Counts by misconception', 'गलती के अनुसार संख्या')}
            </caption>
            <thead>
              <tr>
                <th scope="col">{t('Misconception', 'गलती')}</th>
                <th scope="col">{t('Students', 'छात्र')}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.label}>
                  <th scope="row">
                    {formatLabel(r)}
                    {r.count !== null && (
                      <span className="meter" aria-hidden="true">
                        <span style={{ width: (100 * r.count) / max + '%' }} />
                      </span>
                    )}
                  </th>
                  <td>
                    {r.count !== null ? (
                      r.count
                    ) : (
                      <span className="suppressed">
                        {t('Suppressed', 'गोपनीय')}
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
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
    </div>
  )
}
