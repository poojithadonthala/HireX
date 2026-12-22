import React, { useCallback, useEffect, useRef, useState } from 'react'
import { Camera, Maximize2, ShieldCheck } from 'lucide-react'
import { describeMediaError } from './apiClient'
import { FLUSH_MS, MONITORING_LABELS, createEpisode, createEventQueue, formatDuration, settleWithin, summaryCounts, watchCamera, watchPage } from './monitoring'

// The monitoring notices, camera preview and review timeline. What is recorded, and the rules behind it, are in monitoring.js.

const AUDIO_INTERVAL_MS = 500

/** The recorded events of one test attempt or interview. */
export function MonitoringTimeline({ monitoring, title, labels = MONITORING_LABELS, emptyText = 'Nothing was recorded besides the start of monitoring.' }) {
  if (!monitoring || monitoring.mode === 'off' || !Array.isArray(monitoring.events)) return null
  const counts = summaryCounts(monitoring.counts)
  return <div className="hx-monitoring-timeline">
    <p className="eyebrow">{title || `TEST SESSION CONTEXT · ${monitoring.mode === 'camera' ? 'BROWSER, CAMERA AND MICROPHONE' : 'BROWSER'}`}</p>
    <p className="assessment-caveat">{monitoring.note}</p>
    {counts.length ? <div className="hx-monitoring-counts">{counts.map(([type, count]) => <span key={type} className="hx-monitoring-chip">{labels[type] || type} · {count}</span>)}</div> : <p className="muted">{emptyText}</p>}
    {monitoring.events.length > 0 && <ol className="hx-monitoring-events">{monitoring.events.map((event, index) => <li key={index}>
      <time dateTime={event.occurred_at}>{new Date(event.occurred_at).toLocaleTimeString()}</time>
      <span>{labels[event.type] || event.type}</span>
      {event.duration_seconds != null && <small>{formatDuration(event.duration_seconds)}</small>}
    </li>)}</ol>}
  </div>
}

/** One event queue per session. The latest `send` is always used, so a token refresh never restarts monitoring. */
function useEventQueue(send, isFinal) {
  const latest = useRef({ send, isFinal })
  useEffect(() => { latest.current = { send, isFinal } }, [send, isFinal])
  const queue = useRef(null)
  if (!queue.current) queue.current = createEventQueue(events => latest.current.send(events), { isFinal: error => latest.current.isFinal(error) })
  return queue.current
}

const attemptIsClosed = error => /submitted|not monitored|not found/i.test(error.message)

/**
 * Runs during a monitored test. Browser mode listens for page and clipboard events; camera mode also asks for the
 * camera and microphone. Declining or a failure is recorded once and the test carries on unchanged.
 * `controlRef.current.settle()` records what is still going on and sends it, for use right before submitting.
 */
export function TestMonitor({ attemptId, mode, request, controlRef }) {
  const send = useCallback(events => request(`/api/assessments/attempts/${attemptId}/events`, { method: 'POST', body: JSON.stringify({ events }) }), [request, attemptId])
  const queue = useEventQueue(send, attemptIsClosed)
  const stopped = useRef(false)
  const [cameraState, setCameraState] = useState(mode === 'camera' ? 'asking' : 'off')
  const [cameraMessage, setCameraMessage] = useState('')
  const [fullscreen, setFullscreen] = useState(Boolean(document.fullscreenElement))
  const [leftFullscreen, setLeftFullscreen] = useState(false)
  const videoRef = useRef(null)
  const media = useRef({ stream: null, audioContext: null, audioTimer: null, sound: null, camera: null })

  const stopMedia = useCallback(() => {
    const current = media.current
    window.clearInterval(current.audioTimer)
    current.sound?.update(false)
    current.camera?.stop()
    current.stream?.getTracks().forEach(track => { track.onended = null; track.stop() })
    current.audioContext?.close().catch(() => {})
    media.current = { stream: null, audioContext: null, audioTimer: null, sound: null, camera: null }
  }, [])

  useEffect(() => {
    stopped.current = false
    queue.start()
    queue.record('monitoring_started')
    const page = watchPage({ record: queue.record })
    const onFullscreen = () => {
      const active = Boolean(document.fullscreenElement)
      setFullscreen(active)
      if (!active) { queue.record('fullscreen_exit'); setLeftFullscreen(true) } else setLeftFullscreen(false)
    }
    document.addEventListener('fullscreenchange', onFullscreen)
    const timer = window.setInterval(queue.flush, FLUSH_MS)
    if (controlRef) controlRef.current = {
      settle: () => { page.end(); media.current.sound?.update(false); media.current.camera?.end(); return settleWithin(queue.flush()) },
    }
    return () => {
      if (controlRef) controlRef.current = null
      page.stop()
      stopMedia()
      stopped.current = true
      queue.stop()
      document.removeEventListener('fullscreenchange', onFullscreen)
      window.clearInterval(timer)
      queue.flush()
      if (document.fullscreenElement) document.exitFullscreen?.().catch(() => {})
    }
  }, [queue, stopMedia, controlRef])

  const declineCamera = () => {
    queue.record('monitoring_unavailable')
    setCameraState('declined')
  }

  const startCamera = async () => {
    setCameraState('starting'); setCameraMessage('')
    let stream
    try {
      if (!navigator.mediaDevices?.getUserMedia) throw new Error('This browser cannot share a camera here. Camera access needs HTTPS or localhost.')
      stream = await navigator.mediaDevices.getUserMedia({ video: { width: 640, height: 480, facingMode: 'user' }, audio: true })
    } catch (error) {
      queue.record('monitoring_unavailable')
      setCameraState('failed')
      setCameraMessage(describeMediaError(error))
      return
    }
    if (stopped.current) { stream.getTracks().forEach(track => track.stop()); return }
    media.current.stream = stream
    const video = videoRef.current
    if (video) { video.srcObject = stream; await video.play().catch(() => {}) }
    for (const track of stream.getVideoTracks()) track.onended = () => queue.record('camera_stopped')
    for (const track of stream.getAudioTracks()) track.onended = () => queue.record('microphone_stopped')

    // Microphone level only: the audio is measured as a number and never stored or sent.
    try {
      const AudioContextClass = window.AudioContext || window.webkitAudioContext
      const context = new AudioContextClass()
      const analyser = context.createAnalyser()
      analyser.fftSize = 1024
      context.createMediaStreamSource(stream).connect(analyser)
      const sound = createEpisode('sound_activity', 0, queue.record)
      media.current.audioContext = context
      media.current.sound = sound
      const samples = new Float32Array(analyser.fftSize)
      let noiseFloor = 0.006, loudRun = 0, quietSince = null
      media.current.audioTimer = window.setInterval(() => {
        analyser.getFloatTimeDomainData(samples)
        let sum = 0
        for (const value of samples) sum += value * value
        const rms = Math.sqrt(sum / samples.length)
        const now = Date.now()
        if (rms > Math.max(0.018, noiseFloor * 2.5)) {
          loudRun += 1; quietSince = null
          if (loudRun >= 3) sound.start(now - 2 * AUDIO_INTERVAL_MS)
        } else {
          noiseFloor = noiseFloor * 0.95 + rms * 0.05
          loudRun = 0
          if (quietSince == null) quietSince = now
          if (sound.active && now - quietSince >= 2000) sound.update(false, quietSince)
        }
      }, AUDIO_INTERVAL_MS)
    } catch { /* No audio analysis available; the camera checks still run. */ }

    try {
      const camera = await watchCamera({ getVideo: () => videoRef.current, record: queue.record })
      if (stopped.current) { camera.stop(); return }
      media.current.camera = camera
      setCameraMessage(camera.objects ? 'Phone and object check on' : 'Phone and object check unavailable')
    } catch {
      if (stopped.current) return
      setCameraMessage('Face, phone and object checks could not load in this browser; the microphone check still runs.')
    }
    setCameraState('on')
  }

  const enterFullscreen = () => document.documentElement.requestFullscreen?.().catch(() => {})

  return <aside className="hx-monitor" aria-label="Test monitoring">
    <div className="hx-monitor-text">
      <ShieldCheck size={16}/>
      <p>{mode === 'camera'
        ? 'This test notes, for a recruiter to review: leaving the test tab or window, copying question text, large pastes, leaving full screen, and, with your camera and microphone, when no face or more than one face is visible, when a phone, book, laptop, TV or monitor is in view, or when sound lasts a while.'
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

const interviewIsClosed = error => /not in progress|not found/i.test(error.message)

/**
 * Runs during an AI interview, on the camera the interview already uses. Nothing is recorded during a break.
 * Sound is not checked, because candidates are expected to speak. `controlRef.current.settle()` works as in TestMonitor.
 */
export function InterviewMonitor({ sessionId, send, videoRef, paused, onVisibility, controlRef }) {
  const sendEvents = useCallback(events => send(sessionId, events), [send, sessionId])
  const queue = useEventQueue(sendEvents, interviewIsClosed)
  const [status, setStatus] = useState('Loading face and object checks…')
  const latest = useRef({ paused, onVisibility })
  useEffect(() => { latest.current = { paused, onVisibility } }, [paused, onVisibility])

  useEffect(() => {
    let stopped = false, camera = null
    const isPaused = () => latest.current.paused
    queue.start()
    queue.record('monitoring_started')
    const page = watchPage({ record: queue.record, isPaused, onVisibility: hidden => latest.current.onVisibility?.(hidden) })
    watchCamera({ getVideo: () => videoRef.current, record: queue.record, isPaused }).then(started => {
      if (stopped) { started.stop(); return }
      camera = started
      setStatus(started.objects ? 'Face, phone and object checks are on.' : 'The face check is on. Phone and object checks are unavailable in this browser.')
    }).catch(() => {
      if (stopped) return
      queue.record('checks_unavailable')
      setStatus('Face and object checks could not load in this browser. Your interview continues normally.')
    })
    const timer = window.setInterval(queue.flush, FLUSH_MS)
    if (controlRef) controlRef.current = { settle: () => { page.end(); camera?.end(); return settleWithin(queue.flush()) } }
    return () => {
      stopped = true
      if (controlRef) controlRef.current = null
      page.stop()
      camera?.stop()
      queue.stop()
      window.clearInterval(timer)
      queue.flush()
    }
  }, [queue, videoRef, controlRef])

  return <aside className="hx-monitor" aria-label="Interview monitoring">
    <div className="hx-monitor-text">
      <ShieldCheck size={16}/>
      <p>For the recruiter to review, this interview notes leaving the tab or window, copying question text, large pastes, and when no face, more than one face, a phone, book, laptop, TV or monitor is in view. Nothing here changes your score or ends your interview. <span role="status">{paused ? 'Nothing is noted during your break.' : status}</span></p>
    </div>
  </aside>
}
