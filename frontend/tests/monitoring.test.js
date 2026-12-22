import test from 'node:test'
import assert from 'node:assert/strict'
import {
  INTERVIEW_LABELS, MONITORING_LABELS, WATCHED_OBJECTS, bestScores, createAwayWatch, createEpisode, createEventQueue, createObjectWatch,
  formatDuration, isLiveAttempt, settleWithin, summaryCounts,
} from '../src/monitoring.js'

const rule = category => WATCHED_OBJECTS.find(item => item.category === category)

test('phones, books, laptops and screens are watched, and each has a label in tests and interviews', () => {
  assert.deepEqual(WATCHED_OBJECTS.map(item => item.category), ['cell phone', 'book', 'laptop', 'tv'])
  for (const { type } of WATCHED_OBJECTS) { assert.ok(MONITORING_LABELS[type]); assert.ok(INTERVIEW_LABELS[type]) }
})

test('the best score is kept for each object in a frame', () => {
  const seen = (categoryName, score) => ({ categories: [{ categoryName, score }] })
  assert.deepEqual(bestScores([seen('book', 0.4), seen('book', 0.8), seen('cell phone', 0.3), {}]), { book: 0.8, 'cell phone': 0.3 })
  assert.deepEqual(bestScores(undefined), {})
})

test('one unsure frame is not enough, but two of three frames or one sure frame is', () => {
  const phone = createObjectWatch(rule('cell phone'))
  assert.deepEqual([0.3, 0, 0.3, 0, 0].map(score => phone(score)), [false, false, true, false, false])
  assert.equal(createObjectWatch(rule('cell phone'))(0.6), true)
  const book = createObjectWatch(rule('book'))
  assert.deepEqual([0.28, 0.28, 0.28].map(score => book(score)), [false, false, false], 'a book needs a higher score than a phone')
  assert.equal(createObjectWatch(rule('tv'))(undefined), false)
})

test('a condition is recorded once, when it ends, and only if it lasted long enough', () => {
  const saved = []
  const episode = createEpisode('book_visible', 2000, (type, detail) => saved.push([type, detail]))
  episode.update(true, 1000); episode.update(true, 2000); episode.update(false, 2500)
  assert.deepEqual(saved, [])
  episode.update(true, 5000); episode.update(true, 6000)
  assert.equal(episode.active, true)
  episode.update(false, 9000); episode.update(false, 9500)
  assert.deepEqual(saved, [['book_visible', { startedAt: 5000, durationMs: 4000 }]])
})

test('events are sent in batches with their age, and a repeated point event is recorded once', async () => {
  let time = 100000
  const sent = []
  const queue = createEventQueue(async events => { sent.push(events) }, { now: () => time })
  queue.record('copy_attempt'); queue.record('copy_attempt')
  queue.record('phone_visible', { startedAt: time - 5000, durationMs: 400 })
  time += 3000
  await queue.flush()
  assert.deepEqual(sent, [[{ type: 'copy_attempt', duration_seconds: null, seconds_ago: 3 }, { type: 'phone_visible', duration_seconds: 1, seconds_ago: 8 }]])
  time += 10000
  queue.record('copy_attempt')
  for (let index = 0; index < 24; index += 1) queue.record('no_face', { startedAt: time, durationMs: 9000 })
  await queue.flush()
  assert.deepEqual(sent.slice(1).map(batch => batch.length), [20, 5])
})

test('a failed batch is tried again, two flushes never send it twice, and a closed session drops it', async () => {
  let failing = true
  const sent = []
  const queue = createEventQueue(async events => { if (failing) throw new Error('offline'); sent.push(events.length) }, { isFinal: error => error.message === 'closed' })
  queue.record('large_paste')
  await queue.flush()
  failing = false
  await Promise.all([queue.flush(), queue.flush()])
  assert.deepEqual(sent, [1])

  let calls = 0
  const closed = createEventQueue(async () => { calls += 1; throw new Error('closed') }, { isFinal: error => error.message === 'closed' })
  closed.record('large_paste')
  await closed.flush(); await closed.flush()
  assert.equal(calls, 1)
})

test('every tab switch is recorded, however close together', async () => {
  const sent = []
  const queue = createEventQueue(async events => { sent.push(...events.map(event => event.type)) }, { now: () => 1000 })
  for (const type of ['page_hidden', 'page_visible', 'page_hidden', 'page_visible', 'page_hidden', 'window_blur']) queue.record(type)
  await queue.flush()
  assert.equal(sent.length, 6)
  assert.equal(sent.filter(type => type === 'page_hidden').length, 3)
})

test('leaving is recorded at once, and coming back records how long it was', () => {
  let time = 1000
  const saved = []
  const away = createAwayWatch((type, detail) => saved.push([type, detail]), () => time)
  away.back()
  assert.deepEqual(saved, [], 'coming back without leaving is nothing')
  assert.equal(away.leave('page_hidden'), true)
  assert.deepEqual(saved, [['page_hidden', { startedAt: 1000 }]])
  assert.equal(away.leave('page_hidden'), false)
  time = 6000
  away.back(); away.back()
  assert.deepEqual(saved.slice(1), [['page_visible', { startedAt: 6000, durationMs: 5000 }]])
})

test('going to another window and then another tab is one time away', () => {
  let time = 0
  const saved = []
  const away = createAwayWatch((type, detail) => saved.push([type, detail.durationMs]), () => time)
  assert.deepEqual([away.leave('window_blur'), away.leave('page_hidden'), away.leave('window_blur')], [true, false, false])
  time = 9000
  away.back()
  assert.deepEqual(saved, [['window_blur', undefined], ['page_hidden', undefined], ['page_visible', 9000]])
})

test('only a started test with time left counts as live', () => {
  const now = Date.parse('2026-12-22T06:00:00Z')
  assert.equal(isLiveAttempt({ status: 'in_progress', expires_at: '2026-12-22T06:10:00Z' }, now), true)
  assert.equal(isLiveAttempt({ status: 'in_progress', expires_at: '2026-12-22T05:59:00Z' }, now), false)
  assert.equal(isLiveAttempt({ status: 'submitted', expires_at: '2026-12-22T06:10:00Z' }, now), false)
})

test('nothing is recorded after monitoring stops', async () => {
  const sent = []
  const queue = createEventQueue(async events => { sent.push(...events) })
  queue.stop(); queue.record('large_paste'); await queue.flush()
  assert.deepEqual(sent, [])
  queue.start(); queue.record('large_paste'); await queue.flush()
  assert.equal(sent.length, 1)
})

test('submitting never waits long for the last events', async () => {
  const before = Date.now()
  await settleWithin(new Promise(() => {}), 30)
  assert.ok(Date.now() - before < 1000)
})

test('the summary leaves out entries that only explain the timeline', () => {
  assert.deepEqual(summaryCounts({ monitoring_started: 1, phone_visible: 2, interview_paused: 1, interview_resumed: 1, page_visible: 3 }), [['phone_visible', 2]])
  assert.deepEqual(summaryCounts(undefined), [])
  assert.deepEqual([null, 9, 75].map(formatDuration), ['', '9 s', '1 min 15 s'])
})
