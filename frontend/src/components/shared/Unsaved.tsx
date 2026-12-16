import { useEffect } from 'react'
import { useBlocker } from 'react-router'
import { Dialog } from './States'
import { useLocale } from '../../i18n/locale'

export function Unsaved({ active }: { active: boolean }) {
  const { t } = useLocale()
  const block = useBlocker(active)
  useEffect(() => {
    if (!active) return
    function warn(e: BeforeUnloadEvent) {
      e.preventDefault()
      e.returnValue = true
    }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [active])
  return block.state === 'blocked' ? (
    <Dialog title={t('Leave this work?', 'काम छोड़ें?')} close={block.reset}>
      <div className="flow">
        <p>{t('Unsaved changes will be lost.', 'बिना सहेजे बदलाव खो जाएँगे।')}</p>
        <button type="button" className="btn primary" onClick={block.reset}>
          {t('Keep editing', 'संपादन जारी रखें')}
        </button>
        <button type="button" className="btn secondary" onClick={block.proceed}>
          {t('Discard and leave', 'बदलाव छोड़ें')}
        </button>
      </div>
    </Dialog>
  ) : null
}
