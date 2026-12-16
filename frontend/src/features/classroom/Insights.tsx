import { useId, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ShieldCheck } from 'lucide-react'
import { useLocale } from '../../i18n/locale'
import { Failure, Loading } from '../../components/shared/States'
import { classroomApi } from '../../services/api/classroom'
import type { Assignment } from '../../services/api/school'

export function Insights({
  room,
  items,
}: {
  room: string
  items: Assignment[]
}) {
  const { t } = useLocale()
  const filterId = useId()
  const [filter, setFilter] = useState('')
  const result = useQuery({
    queryKey: ['insights', room, filter],
    queryFn: ({ signal }) => classroomApi.insights(room, filter, signal),
  })
  const rows = result.data ?? []
  const max = Math.max(1, ...rows.map((r) => r.count ?? 0))
  const labels = {
    sign: t('Sign error', 'चिह्न की गलती'),
    units: t('Unit conversion', 'इकाई परिवर्तन'),
    distribution: t('Distribution', 'वितरण नियम'),
  }
  return (
    <div className="panel flow">
      <div className="row spread wrap-actions">
        <h2>{t('Common misconceptions', 'आम गलतियाँ')}</h2>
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
        <Loading />
      ) : result.error ? (
        <Failure error={result.error} retry={result.refetch} />
      ) : !rows.length ? (
        <p>
          {t(
            'No class insights are available for this selection.',
            'इस चयन के लिए अभी कोई आँकड़े उपलब्ध नहीं हैं।',
          )}
        </p>
      ) : (
        <>
          <p>
            {t(
              'Distinct students per misconception. A student can appear in more than one category.',
              'हर गलती के लिए अलग-अलग छात्रों की संख्या। एक छात्र कई श्रेणियों में हो सकता है।',
            )}
          </p>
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
                    {labels[r.label]}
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
        {t(
          'Small groups are hidden. Private practice is excluded.',
          'छोटे समूह छिपे हैं। निजी अभ्यास शामिल नहीं है।',
        )}
      </div>
    </div>
  )
}
