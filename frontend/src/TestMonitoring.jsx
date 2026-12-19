import React, { useCallback, useEffect, useRef, useState } from 'react'
import { Camera, Maximize2, ShieldCheck } from 'lucide-react'

// Test monitoring records neutral, checkable context for a recruiter to review: which event happened,
// when, and for how long. It never changes a score, never ends a test, and infers nothing about intent,
// emotion, gaze or posture. Camera and microphone are analysed in this browser only: no video, audio or
// image ever leaves the device.

const FLUSH_MS = 8000
const BATCH_SIZE = 20
const QUEUE_LIMIT = 100
const POINT_EVENT_GAP_MS = 10000
const PASTE_THRESHOLD = 100
const VISION_INTERVAL_MS = 1000
const AUDIO_INTERVAL_MS = 500
const NO_FACE_AFTER_MS = 8000
const MULTIPLE_FACES_AFTER_MS = 4000

export const MONITORING_LABELS = {
  monitoring_started: 'Monitoring started',
  page_hidden: 'Left the test tab',
  window_blur: 'Test window lost focus',
  copy_attempt: 'Copy or right-click on question text (blocked)',
  large_paste: 'Pasted a large block of text',
  fullscreen_exit: 'Left full screen',
  no_face: 'No face visible to the camera',
  multiple_faces: 'More than one face visible',
  phone_visible: 'Phone visible to the camera',
  sound_activity: 'Sustained sound picked up',
  camera_stopped: 'Camera stopped',
  microphone_stopped: 'Microphone stopped',
  monitoring_unavailable: 'Camera and microphone not used (declined or unavailable)',
}

const formatDuration = seconds => seconds == null ? '' : seconds < 60 ? `${seconds} s` : `${Math.floor(seconds / 60)} min ${seconds % 60} s`

/** The recorded events of one attempt, for the candidate's result page and the recruiter's review. */
export function MonitoringTimeline({ monitoring }) {
  if (!monitoring || monitoring.mode === 'off' || !Array.isArray(monitoring.events)) return null
  const counts = Object.entries(monitoring.counts || {}).filter(([type]) => type !== 'monitoring_started')
  return <div className="hx-monitoring-timeline">
    <p className="eyebrow">TEST SESSION CONTEXT · {monitoring.mode === 'camera' ? 'BROWSER, CAMERA AND MICROPHONE' : 'BROWSER'}</p>
    <p className="assessment-caveat">{monitoring.note}</p>
    {counts.length ? <div className="hx-monitoring-counts">{counts.map(([type, count]) => <span key={type} className="hx-monitoring-chip">{MONITORING_LABELS[type] || type} · {count}</span>)}</div> : <p className="muted">Nothing was recorded besides the start of monitoring.</p>}
    {monitoring.events.length > 0 && <ol className="hx-monitoring-events">{monitoring.events.map((event, index) => <li key={index}>
      <time dateTime={event.occurred_at}>{new Date(event.occurred_at).toLocaleTimeString()}</time>
      <span>{MONITORING_LABELS[event.type] || event.type}</span>
      {event.duration_seconds != null && <small>{formatDuration(event.duration_seconds)}</small>}
    </li>)}</ol>}
  </div>
}

/**
 * Runs during a monitored test. Browser mode listens for page and clipboard events; camera mode also asks for the
 * camera and microphone. Declining or a failure is recorded once and the test carries on unchanged.
 */
export function TestMonitor({ attemptId, mode, request }) {
  const queue = useRef([])
  // Kept in a ref so a new request function (for example after a token refresh) never restarts monitoring.
  const requestRef = useRef(request)
  useEffect(() => { requestRef.current = request }, [request])
  const lastPoint = useRef({})
  const stopped = useRef(false)
  const [cameraState, setCameraState] = useState(mode === 'camera' ? 'asking' : 'off')
  const [cameraMessage, setCameraMessage] = useState('')
  const [fullscreen, setFullscreen] = useState(Boolean(document.fullscreenElement))
  const [leftFullscreen, setLeftFullscreen] = useState(false)
  const videoRef = useRef(null)
  const media = useRef({ stream: null, audioContext: null, timers: [], detectors: [], finish: null })

  const record = useCallback((type, { durationMs = null, startedAt = Date.now() } = {}) => {
    if (stopped.current) return
    if (durationMs == null) {
      const last = lastPoint.current[type] || 0
      if (Date.now() - last < POINT_EVENT_GAP_MS) return
      lastPoint.current[type] = Date.now()
    }
    if (queue.current.length >= QUEUE_LIMIT) return
    queue.current.push({ type, startedAt, duration_seconds: durationMs == null ? null : Math.min(3600, Math.max(1, Math.round(durationMs / 1000))) })
  }, [])

  const flush = useCallback(async () => {
    while (queue.current.length) {
      const batch = queue.current.slice(0, BATCH_SIZE)
      const now = Date.now()
      const events = batch.map(({ type, duration_seconds, startedAt }) => ({ type, duration_seconds, seconds_ago: Math.min(7200, Math.max(0, Math.round((now - startedAt) / 1000))) }))
      try {
        await requestRef.current(`/api/assessments/attempts/${attemptId}/events`, { method: 'POST', body: JSON.stringify({ events }) })
        queue.current = queue.current.slice(batch.length)
      } catch (error) {
        // A closed or unmonitored attempt will never accept these; anything else is retried on the next flush.
        if (/submitted|not monitored|not found/i.test(error.message)) queue.current = []
        return
      }
    }
  }, [attemptId])

  // Browser events, for both monitoring modes.
  useEffect(() => {
    stopped.current = false
    record('monitoring_started')
    let hiddenAt = document.visibilityState === 'hidden' ? Date.now() : null
    let blurAt = null
    const inArea = target => target instanceof Element && target.closest('[data-monitor-area]')
    const inAnswer = target => target instanceof Element && target.closest('input, textarea, select, [data-answer-area]')
    const onVisibility = () => {
      if (document.visibilityState === 'hidden') { hiddenAt = Date.now(); blurAt = null; return }
      if (hiddenAt) record('page_hidden', { startedAt: hiddenAt, durationMs: Date.now() - hiddenAt })
      hiddenAt = null
    }
    const onBlur = () => {
      // A tab switch is already recorded as page_hidden; only note focus moving to another window or app.
      window.setTimeout(() => { if (document.visibilityState === 'visible' && !document.hasFocus()) blurAt = Date.now() }, 0)
    }
    const onFocus = () => {
      if (blurAt && Date.now() - blurAt >= 2000) record('window_blur', { startedAt: blurAt, durationMs: Date.now() - blurAt })
      blurAt = null
    }
    const onCopy = event => {
      if (!inArea(event.target) || inAnswer(event.target)) return
      event.preventDefault()
      record('copy_attempt')
    }
    const onPaste = event => {
      if (!inArea(event.target)) return
      const text = event.clipboardData?.getData('text') || ''
      if (text.length >= PASTE_THRESHOLD) record('large_paste')
    }
    const onFullscreen = () => {
      const active = Boolean(document.fullscreenElement)
      setFullscreen(active)
      if (!active) { record('fullscreen_exit'); setLeftFullscreen(true) } else setLeftFullscreen(false)
    }
    document.addEventListener('visibilitychange', onVisibility)
    window.addEventListener('blur', onBlur)
    window.addEventListener('focus', onFocus)
    for (const name of ['copy', 'cut', 'contextmenu', 'dragstart']) document.addEventListener(name, onCopy)
    document.addEventListener('paste', onPaste)
    document.addEventListener('fullscreenchange', onFullscreen)
    const timer = window.setInterval(flush, FLUSH_MS)
    return () => {
      if (hiddenAt) record('page_hidden', { startedAt: hiddenAt, durationMs: Date.now() - hiddenAt })
      if (blurAt && Date.now() - blurAt >= 2000) record('window_blur', { startedAt: blurAt, durationMs: Date.now() - blurAt })
      media.current.finish?.()
      stopped.current = true
      document.removeEventListener('visibilitychange', onVisibility)
      window.removeEventListener('blur', onBlur)
      window.removeEventListener('focus', onFocus)
      for (const name of ['copy', 'cut', 'contextmenu', 'dragstart']) document.removeEventListener(name, onCopy)
      document.removeEventListener('paste', onPaste)
      document.removeEventListener('fullscreenchange', onFullscreen)
      window.clearInterval(timer)
      flush()
      if (document.fullscreenElement) document.exitFullscreen?.().catch(() => {})
    }
  }, [flush, record])

  const stopMedia = useCallback(() => {
    const current = media.current
    current.timers.forEach(timer => window.clearInterval(timer))
    current.timers = []
    current.stream?.getTracks().forEach(track => { track.onended = null; track.stop() })
    current.stream = null
    current.audioContext?.close().catch(() => {})
    current.audioContext = null
    current.detectors.forEach(detector => { try { detector.close() } catch { /* already closed */ } })
    current.detectors = []
  }, [])
  useEffect(() => stopMedia, [stopMedia])

  const declineCamera = () => {
    record('monitoring_unavailable')
    setCameraState('declined')
  }

  const startCamera = async () => {
    setCameraState('starting'); setCameraMessage('')
    let stream
    try {
      if (!navigator.mediaDevices?.getUserMedia) throw new Error('This browser cannot share a camera here. Camera access needs HTTPS or localhost.')
      stream = await navigator.mediaDevices.getUserMedia({ video: { width: 640, height: 480, facingMode: 'user' }, audio: true })
    } catch (error) {
      record('monitoring_unavailable')
      setCameraState('failed')
      setCameraMessage(error?.name === 'NotAllowedError' ? 'Camera or microphone permission was not given.' : error?.message || 'The camera or microphone could not start.')
      return
    }
    if (stopped.current) { stream.getTracks().forEach(track => track.stop()); return }
    media.current.stream = stream
    const video = videoRef.current
    if (video) { video.srcObject = stream; await video.play().catch(() => {}) }
    for (const track of stream.getVideoTracks()) track.onended = () => record('camera_stopped')
    for (const track of stream.getAudioTracks()) track.onended = () => record('microphone_stopped')

    // Episodes: a condition that lasts at least `minMs` is recorded once, with how long it lasted, when it ends.
    const makeEpisode = (type, minMs) => ({ type, minMs, since: null })
    const updateEpisode = (episode, active, now) => {
      if (active) { if (episode.since == null) episode.since = now; return }
      if (episode.since != null && now - episode.since >= episode.minMs) record(episode.type, { startedAt: episode.since, durationMs: now - episode.since })
      episode.since = null
    }
    const noFace = makeEpisode('no_face', NO_FACE_AFTER_MS)
    const manyFaces = makeEpisode('multiple_faces', MULTIPLE_FACES_AFTER_MS)
    const phone = makeEpisode('phone_visible', 0)
    const sound = makeEpisode('sound_activity', 0)
    media.current.finish = () => {
      const now = Date.now()
      for (const episode of [noFace, manyFaces, phone, sound]) updateEpisode(episode, false, now)
      stopMedia()
    }

    // Microphone level only: the audio is measured as a number and never stored or sent.
    try {
      const AudioContextClass = window.AudioContext || window.webkitAudioContext
      const context = new AudioContextClass()
      const analyser = context.createAnalyser()
      analyser.fftSize = 1024
      context.createMediaStreamSource(stream).connect(analyser)
      media.current.audioContext = context
      const samples = new Float32Array(analyser.fftSize)
      let noiseFloor = 0.006, loudRun = 0, quietSince = null
      media.current.timers.push(window.setInterval(() => {
        analyser.getFloatTimeDomainData(samples)
        let sum = 0
        for (const value of samples) sum += value * value
        const rms = Math.sqrt(sum / samples.length)
        const now = Date.now()
        if (rms > Math.max(0.018, noiseFloor * 2.5)) {
          loudRun += 1; quietSince = null
          if (loudRun >= 3 && sound.since == null) sound.since = now - 2 * AUDIO_INTERVAL_MS
        } else {
          noiseFloor = noiseFloor * 0.95 + rms * 0.05
          loudRun = 0
          if (quietSince == null) quietSince = now
          if (sound.since != null && now - quietSince >= 2000) updateEpisode(sound, false, quietSince)
        }
      }, AUDIO_INTERVAL_MS))
    } catch { /* No audio analysis available; the camera checks still run. */ }

    let phoneStatus = 'Phone check unavailable'
    try {
      const { FilesetResolver, FaceDetector, ObjectDetector } = await import('@mediapipe/tasks-vision')
      const fileset = await FilesetResolver.forVisionTasks('/mediapipe/wasm')
      const faceDetector = await FaceDetector.createFromOptions(fileset, {
        baseOptions: { modelAssetPath: '/mediapipe/face_detector.tflite', delegate: 'CPU' }, runningMode: 'VIDEO', minDetectionConfidence: 0.5,
      })
      media.current.detectors.push(faceDetector)
      let phoneDetector = null
      try {
        phoneDetector = await ObjectDetector.createFromOptions(fileset, {
          baseOptions: { modelAssetPath: '/mediapipe/efficientdet_lite0_uint8.tflite', delegate: 'CPU' }, runningMode: 'VIDEO', scoreThreshold: 0.25, categoryAllowlist: ['cell phone'], maxResults: 5,
        })
        media.current.detectors.push(phoneDetector)
        phoneStatus = 'Phone check on'
      } catch { /* Face checks still run without the phone model. */ }
      if (stopped.current) { stopMedia(); return }
      const recentPhone = []
      let lastTimestamp = 0
      media.current.timers.push(window.setInterval(() => {
        if (document.visibilityState === 'hidden' || !video || video.readyState < 2) return
        const now = Date.now()
        const timestamp = Math.max(performance.now(), lastTimestamp + 1)
        lastTimestamp = timestamp
        try {
          const faces = faceDetector.detectForVideo(video, timestamp).detections.length
          updateEpisode(noFace, faces === 0, now)
          updateEpisode(manyFaces, faces > 1, now)
          if (phoneDetector) {
            const best = Math.max(0, ...phoneDetector.detectForVideo(video, timestamp).detections.map(item => item.categories?.[0]?.score || 0))
            recentPhone.push(best); if (recentPhone.length > 3) recentPhone.shift()
            updateEpisode(phone, best >= 0.6 || recentPhone.filter(score => score >= 0.25).length >= 2, now)
          }
        } catch { /* Skip a frame the detector could not read. */ }
      }, VISION_INTERVAL_MS))
      setCameraState('on')
      setCameraMessage(phoneStatus)
    } catch {
      setCameraState('on')
      setCameraMessage('Face and phone checks could not load in this browser; the microphone check still runs.')
    }
  }

  const enterFullscreen = () => document.documentElement.requestFullscreen?.().catch(() => {})

  return <aside className="hx-monitor" aria-label="Test monitoring">
    <div className="hx-monitor-text">
      <ShieldCheck size={16}/>
      <p>{mode === 'camera'
        ? 'This test notes, for a recruiter to review: leaving the test tab or window, copying question text, large pastes, leaving full screen, and, with your camera and microphone, when no face or more than one face is visible, a phone is in view, or sound lasts a while.'
        : 'This test notes, for a recruiter to review: leaving the test tab or window, copying question text, large pastes and leaving full screen.'}
        {' '}Only the event, its time and how long it lasted are stored. Nothing here changes your score or ends your test.</p>
    </div>
    <div className="hx-monitor-actions">
      {!fullscreen && <button type="button" className="assessment-button secondary" onClick={enterFullscreen}><Maximize2 size={14}/>{leftFullscreen ? 'Return to full screen' : 'Use full screen'}</button>}
      {mode === 'camera' && cameraState === 'asking' && <>
        <button type="button" className="assessment-button primary" onClick={startCamera}><Camera size={14}/>Turn on camera and microphone</button>
        <button type="button" className="assessment-button secondary" onClick={declineCamera}>Continue without them</button>
      </>}
      {cameraState === 'starting' && <span className="muted" role="status">Starting camera…</span>}
      {['failed', 'declined'].includes(cameraState) && <span className="muted" role="status">{cameraMessage || 'Camera and microphone are off.'} The recruiter will see that they weren't used. Your test continues normally.</span>}
    </div>
    {mode === 'camera' && <figure className={`hx-monitor-preview ${['starting', 'on'].includes(cameraState) ? '' : 'is-hidden'}`}>
      <video ref={videoRef} muted playsInline aria-label="Your camera preview"/>
      <figcaption>Analysed on this device only · {cameraMessage || 'Loading checks…'}</figcaption>
    </figure>}
  </aside>
}
