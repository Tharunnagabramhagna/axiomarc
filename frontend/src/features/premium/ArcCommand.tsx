import { Search } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router'
import { Dialog } from '../../components/shared/States'
import { useLocale } from '../../i18n/locale'
import type { Account } from '../../services/api/session'

interface CmdItem {
  id: string
  label: string
  to: string
  group: string
}

export function ArcCommand({
  role,
  open,
  setOpen,
}: {
  role: Account['role']
  open: boolean
  setOpen: (next: boolean) => void
}) {
  const { t } = useLocale()
  const navigate = useNavigate()
  const [query, setQuery] = useState('')
  const inputRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        setOpen(!open)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, setOpen])

  useEffect(() => {
    if (open) {
      window.setTimeout(() => inputRef.current?.focus(), 20)
    }
  }, [open])

  const commands = useMemo<CmdItem[]>(() => {
    const common: CmdItem[] = [
      {
        id: 'dna',
        label: t('Open Learning DNA', 'लर्निंग DNA खोलें'),
        to: '/learning-dna',
        group: t('Intelligence', 'बुद्धिमत्ता'),
      },
      {
        id: 'edu',
        label: t('Open Education & Exams', 'शिक्षा एवं परीक्षा खोलें'),
        to: '/education',
        group: t('Education', 'शिक्षा'),
      },
      {
        id: 'prem',
        label: t(
          'Open Premium Suite (Notes, Formulas, Focus)',
          'प्रीमियम सुइट खोलें (नोट्स, सूत्र, फ़ोकस)',
        ),
        to: '/premium',
        group: t('Premium', 'प्रीमियम'),
      },
      {
        id: 'settings',
        label: t('Open Account Settings', 'खाता सेटिंग्स खोलें'),
        to: '/profile',
        group: t('Account', 'खाता'),
      },
    ]
    if (role === 'teacher') {
      return [
        {
          id: 'tutor-t',
          label: t('Open Personal AI Tutor', 'व्यक्तिगत AI ट्यूटर खोलें'),
          to: '/tutor',
          group: t('Personal', 'व्यक्तिगत'),
        },
        {
          id: 'analytics-t',
          label: t('Open My Analytics', 'मेरा विश्लेषण खोलें'),
          to: '/teacher/analytics',
          group: t('Personal', 'व्यक्तिगत'),
        },
        {
          id: 'classes-t',
          label: t('Manage Classes', 'कक्षाएँ प्रबंधित करें'),
          to: '/classes',
          group: t('Teaching', 'शिक्षण'),
        },
        {
          id: 'insights-t',
          label: t('Open Class Insights', 'कक्षा इनसाइट्स खोलें'),
          to: '/insights',
          group: t('Teaching', 'शिक्षण'),
        },
        ...common,
      ]
    }
    return [
      {
        id: 'practice-s',
        label: t('Open AI Tutor & Practice', 'AI ट्यूटर और अभ्यास खोलें'),
        to: '/practice',
        group: t('Study', 'अध्ययन'),
      },
      {
        id: 'classes-s',
        label: t('My Classes & Join Code', 'मेरी कक्षाएँ'),
        to: '/classes',
        group: t('Study', 'अध्ययन'),
      },
      {
        id: 'history-s',
        label: t('Open History', 'इतिहास खोलें'),
        to: '/history',
        group: t('Study', 'अध्ययन'),
      },
      ...common,
    ]
  }, [role, t])

  if (!open) return null

  const needle = query.trim().toLowerCase()
  const filtered = commands.filter(
    (c) =>
      !needle ||
      c.label.toLowerCase().includes(needle) ||
      c.group.toLowerCase().includes(needle),
  )

  return (
    <Dialog
      title={t('ArcCommand (Ctrl+K)', 'आर्क कमांड (Ctrl+K)')}
      close={() => {
        setQuery('')
        setOpen(false)
      }}
    >
      <div className="flow" style={{ gap: '10px' }}>
        <div className="row" style={{ gap: '8px' }}>
          <Search aria-hidden="true" />
          <input
            ref={inputRef}
            aria-label={t('Search commands', 'कमांड खोजें')}
            placeholder={t(
              'Jump to Learning DNA, Notes, Formulas, Exams…',
              'लर्निंग DNA, नोट्स, सूत्र, परीक्षा पर जाएँ…',
            )}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>
        <div className="replay-list" role="listbox">
          {filtered.length === 0 ? (
            <p className="text-sm muted">
              {t('No matching commands.', 'कोई कमांड नहीं मिला।')}
            </p>
          ) : (
            filtered.map((cmd) => (
              <button
                key={cmd.id}
                type="button"
                className="atlas-node"
                onClick={() => {
                  setQuery('')
                  setOpen(false)
                  void navigate(cmd.to)
                }}
              >
                <span className="text-sm muted">{cmd.group}</span>
                <strong>{cmd.label}</strong>
              </button>
            ))
          )}
        </div>
      </div>
    </Dialog>
  )
}
