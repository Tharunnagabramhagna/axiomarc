import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router'
import { ArrowRight, BookOpen, Plus } from 'lucide-react'
import { useLocale } from '../../i18n/locale'
import { classroomApi } from '../../services/api/classroom'
import { randomId } from '../../services/api/http'
import type { Assignment } from '../../services/api/school'
import { Dialog, EmptyState, Failure } from '../../components/shared/States'
import { Draft } from './Draft'

type Props = { room: string; items: Assignment[]; teacher: boolean }
export function Assignments({ room, items, teacher }: Props) {
  const { t } = useLocale()
  const cache = useQueryClient()
  const [draft, setDraft] = useState<Assignment>()
  const [detail, setDetail] = useState<Assignment>()
  const [confirm, setConfirm] = useState<Assignment>()
  const publish = useMutation({
    mutationFn: classroomApi.publish,
    onSuccess: async () => {
      await cache.invalidateQueries({ queryKey: ['school'] })
      setConfirm(undefined)
    },
  })
  function create() {
    setDraft({
      classId: room,
      id: randomId(),
      title: '',
      questions: [''],
      version: 0,
      published: false,
    })
  }
  const visible = items.filter((a) => teacher || a.published)
  return (
    <section className="panel flow">
      <div className="row spread wrap-actions">
        <h2>{t('Class assignments', 'कक्षा के असाइनमेंट')}</h2>
        {teacher && (
          <button type="button" className="btn primary" onClick={create}>
            <Plus />
            {t('New assignment', 'नया असाइनमेंट')}
          </button>
        )}
      </div>
      {!visible.length && (
        <EmptyState
          icon={<BookOpen />}
          title={t('No assignments here yet.', 'अभी कोई असाइनमेंट नहीं है।')}
          description={
            teacher
              ? t(
                  'Create a manual assignment draft and preview it before publishing.',
                  'प्रकाशित करने से पहले असाइनमेंट का मसौदा बनाएँ और देखें।',
                )
              : t(
                  'Published assignments from your teacher will appear here.',
                  'शिक्षक द्वारा प्रकाशित असाइनमेंट यहाँ दिखाई देंगे।',
                )
          }
        />
      )}
      {visible.map((a) => (
        <article key={a.id} className="row spread wrap-actions list-item">
          <div className="row">
            <span className="tile">
              <BookOpen />
            </span>
            <div>
              <h3>{a.title}</h3>
              <p>
                {a.published ? t('Published', 'प्रकाशित') : t('Draft', 'मसौदा')}{' '}
                · {t('Questions', 'प्रश्न')} {a.questions.length}
              </p>
            </div>
          </div>
          <div className="row wrap-actions">
            {teacher && !a.published ? (
              <>
                <button
                  type="button"
                  className="btn secondary"
                  onClick={() => setDraft(a)}
                >
                  {t('Edit draft', 'मसौदा बदलें')}
                </button>
                <button
                  type="button"
                  className="btn primary"
                  onClick={() => {
                    publish.reset()
                    setConfirm(a)
                  }}
                >
                  {t('Publish', 'प्रकाशित करें')}
                </button>
              </>
            ) : (
              <button
                type="button"
                className="btn secondary"
                onClick={() => setDetail(a)}
              >
                {t('View questions', 'प्रश्न देखें')}
                <ArrowRight />
              </button>
            )}
          </div>
        </article>
      ))}
      {draft && <Draft initial={draft} close={() => setDraft(undefined)} />}
      {confirm && (
        <Dialog
          title={t('Publish assignment?', 'असाइनमेंट प्रकाशित करें?')}
          close={() => {
            if (!publish.isPending) setConfirm(undefined)
          }}
        >
          <div className="flow">
            <h3>{confirm.title}</h3>
            <p>
              {t(
                'Students in this class will see these questions. Published work cannot be edited.',
                'कक्षा के छात्रों को प्रश्न दिखाई देंगे। प्रकाशन के बाद बदलाव नहीं कर सकते।',
              )}
            </p>
            <ol className="list-decimal pl-5">
              {confirm.questions.map((q, i) => (
                <li className="math" key={i}>
                  {q}
                </li>
              ))}
            </ol>
            <Failure error={publish.error} />
            <button
              type="button"
              className="btn primary"
              disabled={publish.isPending}
              onClick={() => publish.mutate(confirm)}
            >
              {publish.isPending
                ? t('Publishing…', 'प्रकाशित हो रहा है…')
                : t('Confirm publication', 'प्रकाशन की पुष्टि करें')}
            </button>
          </div>
        </Dialog>
      )}
      {detail && (
        <Dialog title={detail.title} close={() => setDetail(undefined)}>
          <ol className="flow list-decimal pl-6">
            {detail.questions.map((q, i) => (
              <li key={i}>
                <p className="math">{q}</p>
                {!teacher && (
                  <Link
                    className="link"
                    to={
                      '/practice?task=' +
                      encodeURIComponent(detail.id + ':' + i)
                    }
                  >
                    {t('Open question ', 'प्रश्न खोलें ')}
                    {i + 1}
                  </Link>
                )}
              </li>
            ))}
          </ol>
        </Dialog>
      )}
    </section>
  )
}
