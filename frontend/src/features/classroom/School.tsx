import { useRef, useState } from 'react'
import { Link, useSearchParams, useLocation } from 'react-router'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Check,
  Copy,
  GraduationCap,
  Pause,
  Play,
  Plus,
  RefreshCw,
  Users,
} from 'lucide-react'
import { useLocale } from '../../i18n/locale'
import {
  EmptyState,
  Dialog,
  Failure,
  PageHeader,
  Skeleton,
} from '../../components/shared/States'
import { classroomApi } from '../../services/api/classroom'
import { randomId } from '../../services/api/http'
import type { Account } from '../../services/api/session'
import { CLASS_CAPACITIES, type Classroom } from '../../services/api/school'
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
  if (result.isPending)
    return (
      <div className="panel">
        <Skeleton rows={4} height={42} />
      </div>
    )
  if (result.error)
    return <Failure error={result.error} retry={result.refetch} />
  const { rooms, assignments } = result.data
  const room = rooms.find((r) => r.id === params.get('room')) ?? rooms[0]
  const action = teacher
    ? t('Create class', 'कक्षा बनाएँ')
    : t('Join class', 'कक्षा से जुड़ें')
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
      <PageHeader
        eyebrow={
          teacher ? t('Teacher studio', 'शिक्षक स्टूडियो') : t('Classroom', 'कक्षा')
        }
        title={title}
        actions={
          (classes || !room) && (
            <button
              type="button"
              className="btn primary"
              onClick={() => open(true)}
            >
              <Plus />
              {action}
            </button>
          )
        }
      />
      {!room ? (
        <EmptyState
          icon={<Users />}
          title={t('No classes yet', 'अभी कोई कक्षा नहीं है')}
          description={
            teacher
              ? t(
                  'Create your first class to share questions.',
                  'प्रश्न साझा करने के लिए पहली कक्षा बनाएँ।',
                )
              : t(
                  'Enter the code from your teacher to see class assignments.',
                  'असाइनमेंट देखने के लिए शिक्षक का दिया कोड लिखें।',
                )
          }
        />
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
              <ClassCode key={room.id} room={room} code={room.code} />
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

function ClassCode({
  room,
  code,
}: {
  room: Classroom
  code: NonNullable<Classroom['code']>
}) {
  const { t } = useLocale()
  const cache = useQueryClient()
  const maxStudents = room.maxStudents ?? 100
  const studentCount = room.studentCount ?? 0
  const remainingSeats =
    room.remainingSeats ?? Math.max(0, maxStudents - studentCount)
  const enrollmentOpen = room.enrollmentOpen ?? true
  const status = !enrollmentOpen
    ? 'paused'
    : studentCount >= maxStudents
      ? 'full'
      : 'open'
  const [selectedCap, setSelectedCap] = useState(maxStudents)
  const [confirmRegen, setConfirmRegen] = useState(false)
  const [rosterOpen, setRosterOpen] = useState(false)

  const copy = useMutation({
    mutationFn: async () => {
      await navigator.clipboard.writeText(code)
    },
  })
  const updateRoom = useMutation({
    mutationFn: (payload: { maxStudents?: number; enrollmentOpen?: boolean }) =>
      classroomApi.update(room.id, payload),
    onSuccess: async (updated) => {
      setSelectedCap(updated.maxStudents)
      await cache.invalidateQueries({ queryKey: ['school'] })
    },
  })
  const regen = useMutation({
    mutationFn: () => classroomApi.regenerateCode(room.id),
    onSuccess: async () => {
      setConfirmRegen(false)
      await cache.invalidateQueries({ queryKey: ['school'] })
    },
  })

  const pct = Math.min(100, Math.round((studentCount / maxStudents) * 100))
  const statusLabel =
    status === 'full'
      ? t('Full', 'पूर्ण')
      : status === 'paused'
        ? t('Paused', 'रुका हुआ')
        : t('Open', 'खुला')

  return (
    <div className="flow" style={{ gap: '12px' }}>
      <div>
        <div className="row spread">
          <p>{t('Class code', 'कक्षा कोड')}</p>
          <span className={`status-pill ${status}`}>{statusLabel}</span>
        </div>
        <div className="row">
          {/* Keep code as the sole <strong> inside aside for stable e2e selector */}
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
        <span role="status" className="text-sm">
          {copy.error
            ? t('Select the code to copy manually.', 'कोड चुनकर कॉपी करें।')
            : copy.isSuccess
              ? t('Copied', 'कॉपी हो गया')
              : ''}
        </span>
      </div>

      <div className="capacity-summary">
        <p className="text-sm">
          {t('Enrolled students', 'जुड़े छात्र')}:{' '}
          <span className="font-semibold">
            {studentCount} / {maxStudents}
          </span>{' '}
          <span className="muted">
            ({remainingSeats} {t('seats left', 'सीटें शेष')})
          </span>
        </p>
        <div
          className="meter"
          role="progressbar"
          aria-label={t('Classroom enrollment progress', 'कक्षा प्रवेश प्रगति')}
          aria-valuemin={0}
          aria-valuemax={maxStudents}
          aria-valuenow={studentCount}
        >
          <span style={{ width: `${pct}%` }} />
        </div>
      </div>

      <div className="flow" style={{ gap: '8px' }}>
        <label className="text-sm">
          {t('Classroom capacity', 'कक्षा की क्षमता')}
          <div className="row wrap-actions">
            <select
              aria-label={t('Update capacity', 'क्षमता बदलें')}
              value={selectedCap}
              onChange={(e) => setSelectedCap(Number(e.target.value))}
            >
              {CLASS_CAPACITIES.map((cap) => (
                <option key={cap} value={cap}>
                  {cap} {t('students', 'छात्र')}
                </option>
              ))}
            </select>
            <button
              type="button"
              className="btn secondary"
              disabled={selectedCap === maxStudents || updateRoom.isPending}
              onClick={() => updateRoom.mutate({ maxStudents: selectedCap })}
            >
              {t('Save capacity', 'क्षमता सहेजें')}
            </button>
          </div>
        </label>

        <div className="row wrap-actions">
          <button
            type="button"
            className="btn secondary"
            disabled={updateRoom.isPending}
            onClick={() =>
              updateRoom.mutate({ enrollmentOpen: !enrollmentOpen })
            }
          >
            {enrollmentOpen ? <Pause /> : <Play />}
            {enrollmentOpen
              ? t('Pause enrollment', 'प्रवेश रोकें')
              : t('Reopen enrollment', 'प्रवेश खोलें')}
          </button>
          <button
            type="button"
            className="btn secondary"
            onClick={() => setConfirmRegen(true)}
          >
            <RefreshCw />
            {t('Regenerate code', 'नया कोड बनाएँ')}
          </button>
        </div>

        <button
          type="button"
          className="btn secondary"
          onClick={() => setRosterOpen(true)}
        >
          <Users />
          {t('Student roster', 'छात्र सूची')} ({studentCount})
        </button>

        <Failure error={updateRoom.error ?? regen.error} />
      </div>

      <p className="text-sm muted">
        {t(
          'Share this code with students. Join codes never grant teacher access.',
          'यह कोड छात्रों से साझा करें। कोड से शिक्षक अनुमति नहीं मिलती।',
        )}
      </p>

      {confirmRegen && (
        <Dialog
          title={t('Regenerate class code?', 'क्या नया कक्षा कोड बनाएँ?')}
          close={() => {
            if (!regen.isPending) setConfirmRegen(false)
          }}
        >
          <div className="flow">
            <p className="muted">
              {t(
                'Generating a new code immediately invalidates the old code for future enrollments. Existing students and assignments remain unaffected.',
                'नया कोड बनाने पर पुराना कोड नए प्रवेश के लिए तुरंत अमान्य हो जाएगा। पहले से जुड़े छात्र और असाइनमेंट सुरक्षित रहेंगे।',
              )}
            </p>
            <Failure error={regen.error} />
            <div className="row wrap-actions">
              <button
                type="button"
                className="btn primary"
                disabled={regen.isPending}
                onClick={() => regen.mutate()}
              >
                {regen.isPending
                  ? t('Updating…', 'अपडेट हो रहा है…')
                  : t('Confirm regeneration', 'नया कोड पक्का करें')}
              </button>
              <button
                type="button"
                className="btn secondary"
                disabled={regen.isPending}
                onClick={() => setConfirmRegen(false)}
              >
                {t('Cancel', 'रद्द करें')}
              </button>
            </div>
          </div>
        </Dialog>
      )}

      {rosterOpen && (
        <RosterDialog
          roomId={room.id}
          roomName={room.name}
          close={() => setRosterOpen(false)}
        />
      )}
    </div>
  )
}

function RosterDialog({
  roomId,
  roomName,
  close,
}: {
  roomId: string
  roomName: string
  close: () => void
}) {
  const { t } = useLocale()
  const [page, setPage] = useState(1)
  const [search, setSearch] = useState('')
  const trimmedSearch = search.trim()
  const pageSize = 20
  const roster = useQuery({
    queryKey: ['roster', roomId, page, trimmedSearch],
    queryFn: ({ signal }) =>
      classroomApi.roster(roomId, page, pageSize, signal, trimmedSearch),
    staleTime: 0,
  })
  const totalPages = roster.data
    ? Math.max(1, Math.ceil(roster.data.total / roster.data.pageSize))
    : 1
  return (
    <Dialog title={`${roomName} · ${t('Roster', 'छात्र सूची')}`} close={close}>
      <div className="flow">
        <div className="row">
          <input
            type="search"
            className="input"
            value={search}
            aria-label={t(
              'Search students by name or email',
              'नाम या ईमेल से छात्र खोजें',
            )}
            placeholder={t(
              'Search students by name or email…',
              'नाम या ईमेल से खोजें…',
            )}
            onChange={(e) => {
              setSearch(e.target.value)
              setPage(1)
            }}
          />
          {search && (
            <button
              type="button"
              className="btn secondary"
              onClick={() => {
                setSearch('')
                setPage(1)
              }}
            >
              {t('Clear', 'साफ़ करें')}
            </button>
          )}
        </div>
        {roster.isPending ? (
          <Skeleton rows={4} height={28} />
        ) : roster.error ? (
          <Failure error={roster.error} retry={roster.refetch} />
        ) : (
          <>
            <p className="text-sm muted">
              {roster.data.studentCount} / {roster.data.maxStudents}{' '}
              {t('enrolled', 'जुड़े छात्र')} · {roster.data.remainingSeats}{' '}
              {t('remaining', 'शेष')}
              {trimmedSearch
                ? ` · ${roster.data.total} ${t('matching', 'मिलते छात्र')}`
                : ''}
            </p>
            {roster.data.items.length === 0 ? (
              <p className="muted">
                {trimmedSearch
                  ? t('No matching students found.', 'कोई मिलता छात्र नहीं मिला।')
                  : t('No students enrolled yet.', 'अभी कोई छात्र नहीं जुड़ा है।')}
              </p>
            ) : (
              <table className="roster-table">
                <thead>
                  <tr>
                    <th>{t('Name', 'नाम')}</th>
                    <th>{t('Email', 'ईमेल')}</th>
                  </tr>
                </thead>
                <tbody>
                  {roster.data.items.map((stu) => (
                    <tr key={stu.id}>
                      <td>{stu.name}</td>
                      <td className="muted">{stu.email}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            <div className="row spread">
              <button
                type="button"
                className="btn secondary"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
              >
                {t('Previous', 'पिछला')}
              </button>
              <span className="text-sm muted">
                {page} / {totalPages}
              </span>
              <button
                type="button"
                className="btn secondary"
                disabled={page >= totalPages}
                onClick={() => setPage((p) => p + 1)}
              >
                {t('Next', 'अगला')}
              </button>
            </div>
          </>
        )}
      </div>
    </Dialog>
  )
}

export function ClassForm({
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
  const [capacity, setCapacity] = useState<number>(100)
  const [enrollmentOpen, setEnrollmentOpen] = useState(true)
  const requestRef = useRef<{ sig: string; id: string }>({
    sig: '',
    id: randomId(),
  })

  function nextRequestId(name: string, cap: number, open: boolean): string {
    const sig = `${name}|${cap}|${open}`
    if (requestRef.current.sig !== sig) {
      requestRef.current = { sig, id: randomId() }
    }
    return requestRef.current.id
  }

  const submit = useMutation({
    mutationFn: (name: string) =>
      teacher
        ? classroomApi.create({
            name,
            maxStudents: capacity,
            enrollmentOpen,
            requestId: nextRequestId(name, capacity, enrollmentOpen),
          })
        : classroomApi.join(name),
    onSuccess: async (id) => {
      await cache.invalidateQueries({ queryKey: ['school'] })
      selected(id)
      close()
    },
  })

  function handleCapacityKeyDown(
    e: React.KeyboardEvent<HTMLButtonElement>,
    idx: number,
  ) {
    let nextIdx: number | null = null
    if (e.key === 'ArrowRight' || e.key === 'ArrowDown') {
      nextIdx = (idx + 1) % CLASS_CAPACITIES.length
    } else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') {
      nextIdx = (idx - 1 + CLASS_CAPACITIES.length) % CLASS_CAPACITIES.length
    }
    if (nextIdx !== null) {
      e.preventDefault()
      setCapacity(CLASS_CAPACITIES[nextIdx]!)
      const parent = e.currentTarget.parentElement
      const buttons =
        parent?.querySelectorAll<HTMLButtonElement>('[role="radio"]')
      buttons?.[nextIdx]?.focus()
    }
  }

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
            maxLength={150}
            value={value}
            onChange={(e) => set(e.target.value)}
          />
        </label>
        {teacher && (
          <>
            <div className="flow" style={{ gap: '8px' }}>
              <span id="class-cap-label" className="text-sm font-semibold">
                {t('Classroom capacity', 'कक्षा की क्षमता')}
              </span>
              <div
                className="capacity-grid"
                role="radiogroup"
                aria-labelledby="class-cap-label"
              >
                {CLASS_CAPACITIES.map((cap, idx) => {
                  const active = capacity === cap
                  return (
                    <button
                      key={cap}
                      type="button"
                      role="radio"
                      aria-checked={active}
                      tabIndex={active ? 0 : -1}
                      className="capacity-card"
                      onClick={() => setCapacity(cap)}
                      onKeyDown={(e) => handleCapacityKeyDown(e, idx)}
                    >
                      <span>{cap}</span>
                      <span className="capacity-check" aria-hidden="true">
                        {active && <Check />}
                      </span>
                    </button>
                  )
                })}
              </div>
            </div>
            <label className="row text-sm">
              <input
                type="checkbox"
                checked={enrollmentOpen}
                onChange={(e) => setEnrollmentOpen(e.target.checked)}
              />
              <span>
                {t(
                  'Enrollment open for students immediately',
                  'छात्रों के लिए प्रवेश तुरंत खुला रखें',
                )}
              </span>
            </label>
          </>
        )}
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
