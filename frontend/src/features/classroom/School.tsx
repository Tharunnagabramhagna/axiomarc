import { useState } from 'react'
import { Link, useSearchParams, useLocation } from 'react-router'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  ArrowRight,
  Check,
  Copy,
  GraduationCap,
  PenLine,
  Plus,
  Users,
} from 'lucide-react'
import { useLocale } from '../../i18n/locale'
import { Dialog, Failure, Loading } from '../../components/shared/States'
import { classroomApi } from '../../services/api/classroom'
import type { Account } from '../../services/api/session'
import type { Classroom, School as SchoolData } from '../../services/api/school'
import { Assignments } from './Assignments'
import { Insights } from './Insights'
import './school.css'

export default function School({ account }: { account: Account }) {
  const teacher = account.role === 'teacher'
  const { t } = useLocale()
  const [params, set] = useSearchParams()
  const { pathname } = useLocation()
  const [form, open] = useState(false)
  const result = useQuery({
    queryKey: ['school', account.role],
    queryFn: ({ signal }) => classroomApi.list(signal),
    staleTime: 0,
  })
  if (result.isPending) return <Loading />
  if (result.error)
    return <Failure error={result.error} retry={result.refetch} />
  const { rooms, assignments } = result.data
  const room = rooms.find((r) => r.id === params.get('room')) ?? rooms[0]
  const action = teacher
    ? t('Create class', 'कक्षा बनाएँ')
    : t('Join class', 'कक्षा से जुड़ें')
  const overview = pathname === '/teacher' || pathname === '/student'
  const insights = pathname === '/insights'
  const classes = pathname === '/classes'
  const title = insights
    ? t('Class insights', 'कक्षा विश्लेषण')
    : classes
      ? t('My classes', 'मेरी कक्षाएँ')
      : t('Assignments', 'असाइनमेंट')
  const items = assignments.filter((a) => a.classId === room?.id)
  return (
    <div className="flow">
      {overview ? (
        <Overview account={account} data={result.data} />
      ) : (
        <div className="row spread wrap-actions">
          <h1>{title}</h1>
          {(classes || !room) && (
            <button
              type="button"
              className="btn primary"
              onClick={() => open(true)}
            >
              <Plus />
              {action}
            </button>
          )}
        </div>
      )}
      {!room ? (
        <div className="panel flow">
          <Users />
          <h2>{t('No classes yet', 'अभी कोई कक्षा नहीं है')}</h2>
          <p>
            {teacher
              ? t(
                  'Create your first class to share questions.',
                  'प्रश्न साझा करने के लिए पहली कक्षा बनाएँ।',
                )
              : t(
                  'Enter the code from your teacher to see class assignments.',
                  'असाइनमेंट देखने के लिए शिक्षक का दिया कोड लिखें।',
                )}
          </p>
          {overview && (
            <button
              type="button"
              className="btn secondary self-start"
              onClick={() => open(true)}
            >
              {action}
            </button>
          )}
        </div>
      ) : (
        <div className="room-grid">
          <aside className="panel flow">
            <h2>{t('Classes', 'कक्षाएँ')}</h2>
            <div className="room-options">
              {rooms.map((r) => (
                <button
                  type="button"
                  key={r.id}
                  aria-pressed={r.id === room.id}
                  onClick={() => set({ room: r.id })}
                >
                  <GraduationCap />
                  {r.name}
                </button>
              ))}
            </div>
            {teacher && room.code && (
              <ClassCode key={room.id} code={room.code} />
            )}
            {!classes && (
              <Link className="link" to="/classes">
                {t('Manage classes', 'कक्षाएँ प्रबंधित करें')}
              </Link>
            )}
          </aside>
          {insights ? (
            <Insights key={room.id} room={room.id} items={items} />
          ) : (
            <Assignments
              key={room.id}
              teacher={teacher}
              room={room.id}
              items={items}
            />
          )}
        </div>
      )}
      {form && (
        <ClassForm
          teacher={teacher}
          title={action}
          close={() => open(false)}
          selected={(id) => set({ room: id })}
        />
      )}
    </div>
  )
}

function Overview({ account, data }: { account: Account; data: SchoolData }) {
  const { t } = useLocale()
  const teacher = account.role === 'teacher'
  const published = data.assignments.filter((a) => a.published).length
  const drafts = data.assignments.length - published
  return (
    <section className="overview panel flow">
      <div className="row spread wrap-actions">
        <div className="overview-head">
          <p className="eyebrow">
            {teacher
              ? t('Teacher workspace', 'शिक्षक कार्यक्षेत्र')
              : t('Student workspace', 'छात्र कार्यक्षेत्र')}
          </p>
          <h1>
            {t('Welcome, ', 'नमस्ते, ')}
            {account.name}
          </h1>
        </div>
        {teacher ? (
          <Link className="btn primary" to="/insights">
            {t('View insights', 'विश्लेषण देखें')}
            <ArrowRight />
          </Link>
        ) : (
          <Link className="btn primary" to="/practice">
            <PenLine />
            {t('Private practice', 'निजी अभ्यास')}
          </Link>
        )}
      </div>
      <div className="stat-row">
        <div className="stat-chip">
          <span>{t('Classes', 'कक्षाएँ')}</span>
          <strong>{data.rooms.length}</strong>
        </div>
        <div className="stat-chip">
          <span>{t('Published assignments', 'प्रकाशित असाइनमेंट')}</span>
          <strong>{published}</strong>
        </div>
        {teacher && (
          <div className="stat-chip">
            <span>{t('Drafts', 'मसौदे')}</span>
            <strong>{drafts}</strong>
          </div>
        )}
      </div>
    </section>
  )
}

function ClassCode({ code }: { code: NonNullable<Classroom['code']> }) {
  const { t } = useLocale()
  const copy = useMutation({
    mutationFn: async () => {
      await navigator.clipboard.writeText(code)
    },
  })
  return (
    <div>
      <p>{t('Class code', 'कक्षा कोड')}</p>
      <div className="row">
        <strong className="font-mono tracking-widest">{code}</strong>
        <button
          type="button"
          className="icon"
          aria-label={t('Copy code', 'कोड कॉपी करें')}
          onClick={() => copy.mutate()}
        >
          {copy.isSuccess ? <Check /> : <Copy />}
        </button>
      </div>
      <span role="status">
        {copy.error
          ? t('Select the code to copy manually.', 'कोड चुनकर कॉपी करें।')
          : copy.isSuccess
            ? t('Copied', 'कॉपी हो गया')
            : ''}
      </span>
    </div>
  )
}
function ClassForm({
  teacher,
  title,
  close,
  selected,
}: {
  teacher: boolean
  title: string
  close: () => void
  selected: (id: string) => void
}) {
  const { t } = useLocale()
  const cache = useQueryClient()
  const [value, set] = useState('')
  const submit = useMutation({
    mutationFn: teacher ? classroomApi.create : classroomApi.join,
    onSuccess: async (id) => {
      await cache.invalidateQueries({ queryKey: ['school'] })
      selected(id)
      close()
    },
  })
  return (
    <Dialog
      title={title}
      close={() => {
        if (!submit.isPending) close()
      }}
    >
      <form
        className="flow"
        onSubmit={(e) => {
          e.preventDefault()
          if (value.trim() && !submit.isPending) submit.mutate(value.trim())
        }}
      >
        <label>
          {teacher
            ? t('Class name', 'कक्षा का नाम')
            : t('Class code', 'कक्षा कोड')}
          <input
            required
            maxLength={100}
            value={value}
            onChange={(e) => set(e.target.value)}
          />
        </label>
        <Failure error={submit.error} />
        <button
          disabled={!value.trim() || submit.isPending}
          className="btn primary"
        >
          {submit.isPending ? t('Please wait…', 'प्रतीक्षा करें…') : title}
        </button>
      </form>
    </Dialog>
  )
}
