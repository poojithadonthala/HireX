// Shared by monitored tests and AI interviews. Monitoring records neutral, checkable context for a recruiter to review:
// which event happened, when, and for how long. It never changes a score, never ends a session, and infers nothing about
// intent, emotion, gaze or posture. The camera is analysed in this browser only: no image from these checks is sent.

const BATCH_SIZE = 20
const QUEUE_LIMIT = 100
const POINT_EVENT_GAP_MS = 10000
// Every time someone leaves or comes back is recorded, however close together.
const EVERY_TIME = new Set(['page_hidden', 'window_blur', 'page_visible'])
const PASTE_THRESHOLD = 100
const WINDOW_BLUR_MIN_MS = 2000
const VISION_INTERVAL_MS = 1000
const NO_FACE_AFTER_MS = 8000
const MULTIPLE_FACES_AFTER_MS = 4000
const SETTLE_LIMIT_MS = 3000

export const FLUSH_MS = 8000

export const MONITORING_LABELS = {
  monitoring_started: 'Monitoring started',
  page_hidden: 'Left the test tab',
  window_blur: 'Test window lost focus',
  page_visible: 'Returned to the test',
  copy_attempt: 'Copy or right-click on question text (blocked)',
  large_paste: 'Pasted a large block of text',
  fullscreen_exit: 'Left full screen',
  no_face: 'No face visible to the camera',
  multiple_faces: 'More than one face visible',
  phone_visible: 'Phone visible to the camera',
  book_visible: 'Book visible to the camera',
  laptop_visible: 'Laptop visible to the camera',
  screen_visible: 'TV or monitor visible to the camera',
  sound_activity: 'Sustained sound picked up',
  camera_stopped: 'Camera stopped',
  microphone_stopped: 'Microphone stopped',
  monitoring_unavailable: 'Camera and microphone not used (declined or unavailable)',
}

export const INTERVIEW_LABELS = {
  ...MONITORING_LABELS,
  page_hidden: 'Left the interview tab',
  page_visible: 'Returned to the interview',
  window_blur: 'Interview window lost focus',
  camera_ended: 'Camera stopped',
  checks_unavailable: 'Face and object checks could not load in this browser',
  interview_paused: 'Interview paused by the candidate',
  interview_resumed: 'Interview continued',
}

// Entries that explain the timeline but are not something to count.
const CONTEXT_ONLY = new Set(['monitoring_started', 'page_visible', 'interview_paused', 'interview_resumed'])

/** A test someone is taking right now: started, not submitted, and its time has not run out. */
export const isLiveAttempt = (row, now = Date.now()) => row.status === 'in_progress' && (!row.expires_at || new Date(row.expires_at).getTime() > now)

/** The event counts worth showing as a summary, in the order they first happened. */
export const summaryCounts = counts => Object.entries(counts || {}).filter(([type]) => !CONTEXT_ONLY.has(type))

export const formatDuration = seconds => seconds == null ? '' : seconds < 60 ? `${seconds} s` : `${Math.floor(seconds / 60)} min ${seconds % 60} s`

// Objects the camera check looks for. `seen` is the score that counts in two of the last three frames; `sure` is a score
// that counts on its own. Books and screens are easier to mistake than a phone, so they need more and must last longer;
// the model is least sure about books, so theirs is only a little higher.
export const WATCHED_OBJECTS = [
  { category: 'cell phone', type: 'phone_visible', seen: 0.25, sure: 0.6, minMs: 0 },
  { category: 'book', type: 'book_visible', seen: 0.3, sure: 0.7, minMs: 2000 },
  { category: 'laptop', type: 'laptop_visible', seen: 0.4, sure: 0.7, minMs: 2000 },
  { category: 'tv', type: 'screen_visible', seen: 0.45, sure: 0.75, minMs: 2000 },
]

/** Best score per object name in one camera frame. */
export function bestScores(detections) {
  const best = {}
  for (const item of detections || []) {
    const { categoryName, score = 0 } = item?.categories?.[0] || {}
    if (categoryName) best[categoryName] = Math.max(best[categoryName] || 0, score)
  }
  return best
}

/** Decides from recent frames whether one watched object is in view, so a single unsure frame is not enough. */
export function createObjectWatch({ seen, sure }) {
  const recent = []
  return score => {
    recent.push(score || 0)
    if (recent.length > 3) recent.shift()
    return recent.at(-1) >= sure || recent.filter(value => value >= seen).length >= 2
  }
}

/** A condition that lasts at least `minMs` is recorded once, with how long it lasted, when it ends. */
export function createEpisode(type, minMs, record) {
  let since = null
  return {
    get active() { return since != null },
    start(at) { if (since == null) since = at },
    update(isActive, now = Date.now()) {
      if (isActive) { if (since == null) since = now; return }
      if (since != null && now - since >= minMs) record(type, { startedAt: since, durationMs: now - since })
      since = null
    },
  }
}

/**
 * Holds events until they are sent in small batches. `send(events)` should reject when a batch was not saved; it is then
 * tried again on the next flush, unless `isFinal(error)` says the session will never accept it.
 */
export function createEventQueue(send, { isFinal = () => false, now = () => Date.now() } = {}) {
  let queue = [], stopped = false, running = Promise.resolve()
  const lastPoint = {}
  const drain = async () => {
    while (queue.length) {
      const batch = queue.slice(0, BATCH_SIZE)
      const sentAt = now()
      const events = batch.map(({ type, duration_seconds, startedAt }) => ({
        type, duration_seconds, seconds_ago: Math.min(7200, Math.max(0, Math.round((sentAt - startedAt) / 1000))),
      }))
      try {
        await send(events)
        queue = queue.slice(batch.length)
      } catch (error) {
        if (isFinal(error)) queue = []
        return
      }
    }
  }
  return {
    record(type, { durationMs = null, startedAt = now() } = {}) {
      if (stopped || queue.length >= QUEUE_LIMIT) return
      if (durationMs == null && !EVERY_TIME.has(type)) {
        if (now() - (lastPoint[type] ?? -Infinity) < POINT_EVENT_GAP_MS) return
        lastPoint[type] = now()
      }
      queue.push({ type, startedAt, duration_seconds: durationMs == null ? null : Math.min(3600, Math.max(1, Math.round(durationMs / 1000))) })
    },
    // One flush at a time, so a batch is never sent twice.
    flush() { running = running.then(drain); return running },
    start() { stopped = false },
    stop() { stopped = true },
  }
}

/** Waits for the last events to be sent, but never holds up the person for more than a few seconds. */
export const settleWithin = (promise, ms = SETTLE_LIMIT_MS) => Promise.race([promise, new Promise(resolve => setTimeout(resolve, ms))])

/** Records leaving at once, so it can be seen while the person is still away, then coming back with how long they were gone. */
export function createAwayWatch(record, now = () => Date.now()) {
  let since = null, type = null
  return {
    /** Returns true when this starts a new time away. Going from another window to another tab is one time away. */
    leave(nextType, startedAt = now()) {
      if (type === nextType || type === 'page_hidden') return false
      const isNew = since == null
      if (isNew) since = startedAt
      type = nextType
      record(nextType, { startedAt })
      return isNew
    },
    back() {
      if (since == null) return
      record('page_visible', { startedAt: now(), durationMs: now() - since })
      since = null; type = null
    },
  }
}

/**
 * Records leaving the page or window, copying from `[data-monitor-area]`, and large pastes into it.
 * Nothing is recorded while `isPaused()` is true. `ignoreFocus()` is true while a browser prompt has the focus.
 * `onLeave` runs once for each time away. Returns `{ stop }`.
 */
export function watchPage({ record, isPaused = () => false, ignoreFocus = () => false, onVisibility, onLeave }) {
  const away = createAwayWatch(record)
  let blurTimer = null
  const inArea = target => target instanceof Element && target.closest('[data-monitor-area]')
  const inAnswer = target => target instanceof Element && target.closest('input, textarea, select, [data-answer-area]')
  const leave = (type, startedAt) => { if (away.leave(type, startedAt)) onLeave?.() }
  const blurred = () => {
    // A tab switch is recorded as page_hidden; this is for focus staying on another window or app for a moment.
    const startedAt = Date.now()
    window.clearTimeout(blurTimer)
    blurTimer = window.setTimeout(() => {
      if (!isPaused() && !ignoreFocus() && document.visibilityState === 'visible' && !document.hasFocus()) leave('window_blur', startedAt)
    }, WINDOW_BLUR_MIN_MS)
  }
  const visibilityChanged = () => {
    if (isPaused()) return
    const hidden = document.visibilityState === 'hidden'
    window.clearTimeout(blurTimer)
    if (hidden) leave('page_hidden')
    else { away.back(); if (!document.hasFocus()) blurred() }
    onVisibility?.(hidden)
  }
  const focused = () => { window.clearTimeout(blurTimer); if (document.visibilityState === 'visible') away.back() }
  const copied = event => {
    if (isPaused() || !inArea(event.target) || inAnswer(event.target)) return
    event.preventDefault()
    record('copy_attempt')
  }
  const pasted = event => {
    if (isPaused() || !inArea(event.target)) return
    const text = event.clipboardData?.getData('text') || ''
    if (text.length >= PASTE_THRESHOLD) record('large_paste')
  }
  const copyEvents = ['copy', 'cut', 'contextmenu', 'dragstart']
  document.addEventListener('visibilitychange', visibilityChanged)
  window.addEventListener('blur', blurred)
  window.addEventListener('focus', focused)
  for (const name of copyEvents) document.addEventListener(name, copied)
  document.addEventListener('paste', pasted)
  if (!isPaused() && document.visibilityState === 'hidden') leave('page_hidden')
  return {
    stop() {
      window.clearTimeout(blurTimer)
      document.removeEventListener('visibilitychange', visibilityChanged)
      window.removeEventListener('blur', blurred)
      window.removeEventListener('focus', focused)
      for (const name of copyEvents) document.removeEventListener(name, copied)
      document.removeEventListener('paste', pasted)
    },
  }
}

/**
 * Checks a playing camera preview once a second for faces and watched objects. Rejects when the face check cannot load.
 * Returns `{ objects, end, stop }`; `objects` is false when only the face check is available.
 */
export async function watchCamera({ getVideo, record, isPaused = () => false }) {
  const { FilesetResolver, FaceDetector, ObjectDetector } = await import('@mediapipe/tasks-vision')
  const fileset = await FilesetResolver.forVisionTasks('/mediapipe/wasm')
  const faceDetector = await FaceDetector.createFromOptions(fileset, {
    baseOptions: { modelAssetPath: '/mediapipe/face_detector.tflite', delegate: 'CPU' }, runningMode: 'VIDEO', minDetectionConfidence: 0.5,
  })
  let objectDetector = null
  try {
    objectDetector = await ObjectDetector.createFromOptions(fileset, {
      baseOptions: { modelAssetPath: '/mediapipe/efficientdet_lite0_uint8.tflite', delegate: 'CPU' }, runningMode: 'VIDEO',
      scoreThreshold: Math.min(...WATCHED_OBJECTS.map(item => item.seen)), categoryAllowlist: WATCHED_OBJECTS.map(item => item.category), maxResults: 10,
    })
  } catch { /* Face checks still run without the object model. */ }

  const noFace = createEpisode('no_face', NO_FACE_AFTER_MS, record)
  const manyFaces = createEpisode('multiple_faces', MULTIPLE_FACES_AFTER_MS, record)
  const objects = objectDetector ? WATCHED_OBJECTS.map(item => ({ category: item.category, inView: createObjectWatch(item), episode: createEpisode(item.type, item.minMs, record) })) : []
  const end = () => { for (const episode of [noFace, manyFaces, ...objects.map(item => item.episode)]) episode.update(false) }
  let lastTimestamp = 0
  const timer = window.setInterval(() => {
    const video = getVideo()
    if (isPaused() || document.visibilityState === 'hidden' || !video || video.readyState < 2) return
    const now = Date.now()
    const timestamp = Math.max(performance.now(), lastTimestamp + 1)
    lastTimestamp = timestamp
    try {
      const faces = faceDetector.detectForVideo(video, timestamp).detections.length
      noFace.update(faces === 0, now)
      manyFaces.update(faces > 1, now)
      if (objectDetector) {
        const scores = bestScores(objectDetector.detectForVideo(video, timestamp).detections)
        for (const item of objects) item.episode.update(item.inView(scores[item.category]), now)
      }
    } catch { /* Skip a frame the detector could not read. */ }
  }, VISION_INTERVAL_MS)
  return {
    objects: Boolean(objectDetector),
    end,
    stop() {
      window.clearInterval(timer)
      end()
      for (const detector of [faceDetector, objectDetector]) { try { detector?.close() } catch { /* already closed */ } }
    },
  }
}
