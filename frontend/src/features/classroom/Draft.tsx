import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Download, Eye, Info, Plus, Trash2 } from 'lucide-react'
import { Dialog, Failure } from '../../components/shared/States'
import { Unsaved } from '../../components/shared/Unsaved'
import { useLocale } from '../../i18n/locale'
import type { Assignment } from '../../services/api/school'
import { classroomApi } from '../../services/api/classroom'

export function Draft({
  initial,
  close,
}: {
  initial: Assignment
  close: () => void
}) {
  const { t } = useLocale()
  const cache = useQueryClient()
  const [draft, edit] = useState(initial)
  const [preview, show] = useState(false)
  const [discard, setDiscard] = useState(false)
  const valid = draft.title.trim() && draft.questions.every((q) => q.trim())
  const dirty = JSON.stringify(initial) !== JSON.stringify(draft)
  const save = useMutation({
    mutationFn: classroomApi.save,
    onSuccess: async () => {
      await cache.invalidateQueries({ queryKey: ['school'] })
      close()
    },
  })
  function exportText() {
    const file = new Blob(
      [
        draft.title +
          '\n\n' +
          draft.questions.map((q, i) => i + 1 + '. ' + q).join('\n\n'),
      ],
      { type: 'text/plain;charset=utf-8' },
    )
    const link = document.createElement('a')
    link.href = URL.createObjectURL(file)
    link.download = 'assignment.txt'
    link.click()
    setTimeout(() => URL.revokeObjectURL(link.href), 1000)
  }
  function cancel() {
    if (!save.isPending) {
      if (dirty) setDiscard(true)
      else close()
    }
  }
  return (
    <Dialog
      title={
        preview
          ? t('Assignment preview', 'असाइनमेंट देखें')
          : t('Assignment draft', 'असाइनमेंट मसौदा')
      }
      close={cancel}
    >
      <Unsaved active={dirty} />
      <div className="flow">
        {discard ? (
          <>
            <p>{t('Discard unsaved changes?', 'बिना सहेजे बदलाव छोड़ें?')}</p>
            <button
              type="button"
              className="btn secondary"
              onClick={() => setDiscard(false)}
            >
              {t('Keep editing', 'संपादन जारी रखें')}
            </button>
            <button type="button" className="btn primary" onClick={close}>
              {t('Discard', 'बदलाव छोड़ें')}
            </button>
          </>
        ) : (
          <>
            {preview ? (
              <>
                <h3>{draft.title}</h3>
                <ol className="flow list-decimal pl-6">
                  {draft.questions.map((q, i) => (
                    <li key={i} className="math">
                      {q}
                    </li>
                  ))}
                </ol>
              </>
            ) : (
              <fieldset className="flow" disabled={save.isPending}>
                <label>
                  {t('Title', 'शीर्षक')}
                  <input
                    value={draft.title}
                    onChange={(e) => edit({ ...draft, title: e.target.value })}
                  />
                </label>
                {draft.questions.map((q, i) => (
                  <div className="row" key={i}>
                    <label className="grow">
                      {t('Question ', 'प्रश्न ')}
                      {i + 1}
                      <textarea
                        value={q}
                        onChange={(e) =>
                          edit({
                            ...draft,
                            questions: draft.questions.map((item, n) =>
                              i === n ? e.target.value : item,
                            ),
                          })
                        }
                      />
                    </label>
                    {draft.questions.length > 1 && (
                      <button
                        type="button"
                        className="icon"
                        aria-label={
                          t('Remove question ', 'प्रश्न हटाएँ ') + (i + 1)
                        }
                        onClick={() =>
                          edit({
                            ...draft,
                            questions: draft.questions.filter(
                              (_, n) => i !== n,
                            ),
                          })
                        }
                      >
                        <Trash2 />
                      </button>
                    )}
                  </div>
                ))}
                <button
                  type="button"
                  className="btn secondary"
                  onClick={() =>
                    edit({ ...draft, questions: [...draft.questions, ''] })
                  }
                >
                  <Plus />
                  {t('Add question', 'प्रश्न जोड़ें')}
                </button>
                <div className="notice">
                  <Info />
                  <span>
                    {t(
                      'PDF and DOCX import is unavailable. Enter questions manually.',
                      'PDF और DOCX आयात उपलब्ध नहीं है। प्रश्न लिखें।',
                    )}
                  </span>
                </div>
              </fieldset>
            )}
            <Failure error={save.error} />
            <div className="row wrap-actions">
              <button
                type="button"
                className="btn secondary"
                disabled={!valid || save.isPending}
                onClick={() => show(!preview)}
              >
                <Eye />
                {preview ? t('Edit', 'संपादन') : t('Preview', 'पूर्वावलोकन')}
              </button>
              <button
                type="button"
                className="btn secondary"
                onClick={exportText}
                disabled={!valid}
              >
                <Download />
                TXT
              </button>
              <button
                type="button"
                className="btn primary grow"
                disabled={!valid || save.isPending || !dirty}
                onClick={() => save.mutate(draft)}
              >
                {save.isPending
                  ? t('Saving…', 'सहेज रहे हैं…')
                  : t('Save draft', 'मसौदा सहेजें')}
              </button>
            </div>
          </>
        )}
      </div>
    </Dialog>
  )
}
