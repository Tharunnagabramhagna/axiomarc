import { z } from 'zod'
import { randomUUID } from 'node:crypto'
import {
  assignment,
  type Assignment,
  type Classroom,
} from '../src/services/api/school.ts'
import type { Send } from './study.ts'

export function createSchool() {
  const rooms: Classroom[] = [
    {
      id: 'maths',
      name: 'Class 10 · Mathematics',
      code: 'ARC101',
      maxStudents: 100,
      studentCount: 0,
      remainingSeats: 100,
      enrollmentOpen: true,
      enrollmentStatus: 'open',
    },
  ]
  const joined = new Set<string>()
  const assignments: Assignment[] = [
    {
      id: 'algebra',
      classId: 'maths',
      title: 'Factoring quadratics',
      questions: ['x² − 5x + 6 = 0'],
      published: true,
      version: 1,
    },
  ]
  function question(key: string) {
    const [id, index] = key.split(':')
    const row = assignments.find(
      (a) => a.id === id && a.published && joined.has(a.classId),
    )
    return row?.questions[Number(index)]
  }
  function handle(route: string, input: unknown, teacher: boolean, send: Send) {
    if (route === 'GET /school') {
      if (teacher) {
        return send(200, {
          rooms: rooms.map((r) => {
            const count = joined.has(r.id) ? 1 : 0
            return {
              ...r,
              studentCount: count,
              remainingSeats: Math.max(0, r.maxStudents - count),
              enrollmentStatus: !r.enrollmentOpen
                ? 'paused'
                : count >= r.maxStudents
                  ? 'full'
                  : 'open',
            }
          }),
          assignments,
        })
      }
      return send(200, {
        rooms: rooms
          .filter((r) => joined.has(r.id))
          .map(({ id, name, maxStudents, enrollmentOpen }) => ({
            id,
            name,
            maxStudents,
            enrollmentOpen,
            enrollmentStatus: enrollmentOpen ? 'open' : 'paused',
          })),
        assignments: assignments.filter(
          (a) => joined.has(a.classId) && a.published,
        ),
      })
    }
    if (route === 'POST /join') {
      if (teacher) {
        return send(403, {
          error: {
            code: 'ROLE_FORBIDDEN',
            message: 'Only student accounts can join a class.',
          },
        })
      }
      const { code } = z.object({ code: z.string() }).parse(input)
      const room = rooms.find((r) => r.code === code.toUpperCase().trim())
      if (!room) {
        return send(404, {
          error: {
            code: 'CLASS_CODE_NOT_FOUND',
            message: 'Class code not found.',
          },
        })
      }
      if (joined.has(room.id)) {
        return send(409, {
          error: {
            code: 'ALREADY_ENROLLED',
            message: 'You are already enrolled in this class.',
          },
        })
      }
      if (!room.enrollmentOpen) {
        return send(403, {
          error: {
            code: 'ENROLLMENT_PAUSED',
            message: 'Enrollment is paused.',
          },
        })
      }
      joined.add(room.id)
      return send(200, room.id)
    }
    if (!teacher) return send(403)
    if (route === 'POST /create') {
      const { name, maxStudents, enrollmentOpen } = z
        .object({
          name: z.string().trim().min(1),
          maxStudents: z.number().int().min(100).max(1000).optional(),
          enrollmentOpen: z.boolean().optional(),
        })
        .parse(input)
      const id = randomUUID()
      const cap = maxStudents ?? 100
      const open = enrollmentOpen ?? true
      rooms.push({
        id,
        name,
        code: 'ARC' + id.replace(/-/g, '').slice(0, 7).toUpperCase(),
        maxStudents: cap,
        studentCount: 0,
        remainingSeats: cap,
        enrollmentOpen: open,
        enrollmentStatus: open ? 'open' : 'paused',
      })
      return send(200, id)
    }
    if (route === 'POST /updateClass') {
      const { classId, maxStudents, enrollmentOpen } = z
        .object({
          classId: z.string(),
          maxStudents: z.number().int().min(100).max(1000).optional(),
          enrollmentOpen: z.boolean().optional(),
        })
        .parse(input)
      const room = rooms.find((r) => r.id === classId)
      if (!room) return send(404)
      const count = joined.has(room.id) ? 1 : 0
      if (maxStudents !== undefined) room.maxStudents = maxStudents
      if (enrollmentOpen !== undefined) room.enrollmentOpen = enrollmentOpen
      room.studentCount = count
      room.remainingSeats = Math.max(0, room.maxStudents - count)
      room.enrollmentStatus = !room.enrollmentOpen
        ? 'paused'
        : count >= room.maxStudents
          ? 'full'
          : 'open'
      return send(200, room)
    }
    if (route === 'POST /regenerateCode') {
      const { classId } = z.object({ classId: z.string() }).parse(input)
      const room = rooms.find((r) => r.id === classId)
      if (!room) return send(404)
      room.code =
        'ARC' + randomUUID().replace(/-/g, '').slice(0, 7).toUpperCase()
      return send(200, room)
    }
    if (route === 'POST /roster') {
      const { classId, page, pageSize, q } = z
        .object({
          classId: z.string(),
          page: z.number().int().min(1),
          pageSize: z.number().int().min(1),
          q: z.string().optional(),
        })
        .parse(input)
      const room = rooms.find((r) => r.id === classId)
      if (!room) return send(404)
      const count = joined.has(room.id) ? 1 : 0
      const baseItems = count
        ? [
            {
              id: 'student-demo',
              name: 'Demo Student',
              email: 'student@example.test',
              joinedAt: null,
            },
          ]
        : []
      const cleaned = q?.trim().toLowerCase() ?? ''
      const matched = cleaned
        ? baseItems.filter(
            (item) =>
              item.name.toLowerCase().includes(cleaned) ||
              item.email.toLowerCase().includes(cleaned),
          )
        : baseItems
      return send(200, {
        classId: room.id,
        name: room.name,
        code: room.code ?? 'ARC101',
        maxStudents: room.maxStudents,
        studentCount: count,
        remainingSeats: Math.max(0, room.maxStudents - count),
        enrollmentOpen: room.enrollmentOpen,
        enrollmentStatus: room.enrollmentStatus,
        page,
        pageSize,
        total: matched.length,
        items: matched,
      })
    }
    if (route === 'POST /draft') {
      const data = assignment.parse(input)
      if (!rooms.some((r) => r.id === data.classId) || data.published)
        return send(403)
      const old = assignments.find((a) => a.id === data.id)
      if (
        old?.published ||
        (old && old.classId !== data.classId) ||
        (old?.version ?? 0) !== data.version
      )
        return send(409)
      data.version++
      if (old) Object.assign(old, data)
      else assignments.push(data)
      return send(200, data)
    }
    if (route === 'POST /publish') {
      const { id, version } = z
        .object({ id: z.string(), version: z.number() })
        .parse(input)
      const row = assignments.find((a) => a.id === id)
      if (!row || row.published || row.version !== version) return send(409)
      row.published = true
      row.version++
      return send(200, row)
    }
    if (route === 'POST /insights') {
      const { room, filter } = z
        .object({ room: z.string(), filter: z.string() })
        .parse(input)
      if (
        !rooms.some((r) => r.id === room) ||
        (filter &&
          !assignments.some(
            (a) => a.classId === room && a.id === filter && a.published,
          ))
      )
        return send(403)
      if (room !== 'maths' || (filter && filter !== 'algebra'))
        return send(200, [])
      return send(200, [
        { label: 'sign', count: 12 },
        { label: 'distribution', count: 7 },
        { label: 'units', count: null },
      ])
    }
    send(404)
  }
  return { question, handle }
}
