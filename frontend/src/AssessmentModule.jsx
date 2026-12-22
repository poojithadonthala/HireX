import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { apiError, apiFetch, isAnswered, submitConfirmText, shownError } from './apiClient'
import { AlertCircle, ArrowLeft, Check, CheckCircle2, ChevronLeft, ChevronRight, Clock3, Download, FileCheck2, Flag, Plus, RefreshCw, Save, ShieldCheck, Sparkles, Trash2 } from 'lucide-react'
import ListGate from './ListGate'
import useRetryWhenBack from './useRetryWhenBack'
import { CodingAnswer, CodingQuestionFields, CodingReview, LANGUAGE_LABELS } from './CodingQuestion'
import { AttemptMonitoring, LiveTests, MonitoringTimeline, TestMonitor, useLiveRefresh } from './TestMonitoring'

const blankQuestion = { prompt: '', category: 'Technical', subject_id: '', topic_id: '', difficulty: 'medium', question_type: 'single_choice', options: '', correct_answer: '', explanation: '', concept: '', rubric: '', marks: 1, negative_marks: 0, tolerance: 0, coding: { languages: ['python'], starter_code: {}, time_limit_seconds: 2 }, test_cases: [{ input: '', expected_output: '', hidden: false }] }
const blankExam = { title: '', description: '', duration_minutes: 30, passing_marks: 0, attempt_limit: 1, answer_release: 'immediate', audience: 'all', starts_at: '', ends_at: '', job_id: '', student_ids: [], shuffle_questions: false, shuffle_options: false, adaptive: false, adaptive_question_count: '', monitoring: 'camera' }
const defaultGenerator = { subject_id: '', topic_id: '', topic: '', category: 'Technical', difficulty: 'medium', question_type: 'single_choice', count: 5, marks: 1 }

function optionRows(options = []) { return (options || []).map((item, index) => typeof item === 'string' ? { id: String.fromCharCode(65 + index), text: item } : item) }
function answerLabel(question, value) {
  if (value == null || value === '') return 'No answer'
  if (typeof value === 'object' && !Array.isArray(value)) {
    if (Array.isArray(value.test_cases)) { const total = value.test_cases.length + (Number(value.hidden_count) || 0); return `Marked against ${total} test case${total === 1 ? '' : 's'}` }
    if ('source' in value) return String(value.source || '').trim() ? `${LANGUAGE_LABELS[value.language] || value.language} code` : 'No answer'
    return 'Answer recorded'
  }
  const values = Array.isArray(value) ? value : [value]
  const labels = values.map(item => optionRows(question.options).find(option => String(option.id) === String(item))?.text || String(item))
  return labels.join(', ')
}
function dateTimeInput(value) { return value ? new Date(value).toLocaleString() : 'No schedule set' }
function localDateTimeInput(value) { if (!value) return ''; const date = new Date(value); return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16) }
function formatTime(seconds) { const safe = Math.max(0, seconds); return `${String(Math.floor(safe / 60)).padStart(2, '0')}:${String(safe % 60).padStart(2, '0')}` }

export default function AssessmentModule({ token, user, apiBase = '', onUnauthorized, initialSection = '' }) {
  const [section, setSection] = useState(initialSection || (user?.role === 'admin' ? 'Examinations' : 'Available tests'))
  const [subjects, setSubjects] = useState([])
  const [exams, setExams] = useState([])
  const [questions, setQuestions] = useState([])
  const [students, setStudents] = useState([])
  const [jobs, setJobs] = useState([])
  const [mine, setMine] = useState({ available: [], attempts: [] })
  const [activeExam, setActiveExam] = useState(null)
  const [analytics, setAnalytics] = useState(null)
  const [selectedAttempt, setSelectedAttempt] = useState(null)
  const [activeAttempt, setActiveAttempt] = useState(null)
  const [currentQuestion, setCurrentQuestion] = useState(0)
  const [secondsRemaining, setSecondsRemaining] = useState(0)
  const [saving, setSaving] = useState(false)
  const saveQueue = useRef(Promise.resolve())
  const submitLock = useRef(false)
  const monitorRef = useRef(null)
  const questionClock = useRef({ id: null, started: Date.now() })
  const currentQuestionRef = useRef(null)
  const [questionForm, setQuestionForm] = useState(blankQuestion)
  const [editingQuestion, setEditingQuestion] = useState(null)
  const [examForm, setExamForm] = useState(blankExam)
  const [editingExam, setEditingExam] = useState(null)
  const [selectedQuestionIds, setSelectedQuestionIds] = useState([])
  const [variantGroups, setVariantGroups] = useState([])
  const [variantDelivery, setVariantDelivery] = useState('same')
  const [importFile, setImportFile] = useState(null)
  const [extractedQuestions, setExtractedQuestions] = useState([])
  const [importSelection, setImportSelection] = useState([])
  const [importMetadata, setImportMetadata] = useState({ category: 'Aptitude', subject_id: '', topic_id: '' })
  const [questionFilters, setQuestionFilters] = useState({ search: '', subject_id: '', category: '', difficulty: '' })
  const [subjectForm, setSubjectForm] = useState({ name: '', category: 'Technical', description: '' })
  const [topicForm, setTopicForm] = useState({ name: '', subject_id: '', parent_id: '' })
  const [generatorForm, setGeneratorForm] = useState(defaultGenerator)
  const [generatedQuestions, setGeneratedQuestions] = useState([])
  const [practiceForm, setPracticeForm] = useState({ category: 'Mixed', subject_ids: [], topic_ids: [], difficulty: 'mixed', question_count: 5, duration_minutes: 15 })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  // Show one message at a time: a new error replaces an old success notice and vice versa.
  useEffect(() => { if (error) setNotice('') }, [error])
  useEffect(() => { if (notice) setError('') }, [notice])
  const [capabilities, setCapabilities] = useState({ coding_available: false, languages: [] })
  const codeSaveTimer = useRef(null)

  useEffect(() => {
    const allowedSections = user?.role === 'admin' ? ['Examinations', 'Question bank', 'Subjects & topics', 'Results & analytics'] : ['Available tests', 'Independent practice', 'Completed tests']
    if (allowedSections.includes(initialSection)) setSection(initialSection)
  }, [initialSection, user?.role])

  const request = useCallback(async (path, options = {}) => {
    const response = await apiFetch({ base: apiBase, path, token, options, onUnauthorized })
    if (!response.ok) throw await apiError(response, { signedIn: true })
    if (response.headers.get('content-type')?.includes('application/json')) return response.json()
    return response
  }, [apiBase, token, onUnauthorized])

  const loadCatalog = useCallback(async () => setSubjects(await request('/api/assessments/subjects')), [request])
  const loadAdmin = useCallback(async () => {
    const [testRows, questionRows, studentRows, jobRows] = await Promise.all([
      request('/api/assessments/exams'), request('/api/assessments/questions'), request('/api/assessments/students'), request('/api/assessments/jobs'),
    ])
    setExams(testRows); setQuestions(questionRows); setStudents(studentRows); setJobs(jobRows)
  }, [request])
  const loadMine = useCallback(async () => setMine(await request('/api/assessments/mine')), [request])

  // 'loading', 'ready' or 'failed' for the lists below, so an empty list is only called empty once it has loaded.
  const [listState, setListState] = useState('loading')
  const loadLists = useCallback(async () => {
    setListState(state => (state === 'failed' ? 'loading' : state)); setError('')
    try {
      await Promise.all([loadCatalog(), user?.role === 'admin' ? loadAdmin() : loadMine()])
      setListState('ready')
    } catch (e) { setListState('failed'); setError(e.message) }
  }, [loadAdmin, loadCatalog, loadMine, user?.role])
  useRetryWhenBack(listState === 'failed', loadLists)

  useEffect(() => {
    let mounted = true
    loadLists()
    request('/api/assessments/capabilities').then(result => { if (mounted && result) setCapabilities(result) }).catch(() => {})
    return () => { mounted = false }
  }, [loadLists, request])

  useEffect(() => {
    if (!activeAttempt || activeAttempt.status !== 'in_progress') return undefined
    const expires = new Date(activeAttempt.expires_at).getTime()
    const tick = () => setSecondsRemaining(Math.max(0, Math.ceil((expires - Date.now()) / 1000)))
    tick()
    const timer = window.setInterval(tick, 1000)
    return () => window.clearInterval(timer)
  }, [activeAttempt])

  const startAttempt = async (attemptIdOrExamId, isExisting = false) => {
    setError(''); setNotice(''); setBusy(true)
    try {
      const attempt = await request(isExisting ? `/api/assessments/attempts/${attemptIdOrExamId}` : `/api/assessments/exams/${attemptIdOrExamId}/start`, { method: isExisting ? 'GET' : 'POST' })
      setActiveAttempt(attempt); setCurrentQuestion(attempt.adaptive ? Math.max(0, attempt.questions.length - 1) : 0); setSelectedAttempt(null); setSection('Taking test')
      if (attempt.status !== 'in_progress') setSection('Result')
    } catch (e) { setError(e.message) } finally { setBusy(false) }
  }

  const practiceBody = useMemo(() => {
    const { category, ...values } = practiceForm
    return JSON.stringify({ ...values, category: category === 'Mixed' ? null : category, assessment_type: category.toLowerCase() })
  }, [practiceForm])

  // Live count of questions matching the current choices, so the form can warn before Start.
  const [practicePool, setPracticePool] = useState(null)
  const [practiceError, setPracticeError] = useState('')
  useEffect(() => {
    if (user?.role === 'admin' || section !== 'Independent practice') return undefined
    let cancelled = false
    const timer = window.setTimeout(async () => {
      try {
        const result = await request('/api/assessments/practice/preview', { method: 'POST', body: practiceBody })
        if (!cancelled) setPracticePool(typeof result?.available === 'number' ? result.available : null)
      } catch { if (!cancelled) setPracticePool(null) }
    }, 250)
    return () => { cancelled = true; window.clearTimeout(timer) }
  }, [practiceBody, section, user?.role, request])
  useEffect(() => { setPracticeError('') }, [practiceBody])

  const launchPractice = async event => {
    event.preventDefault(); setError(''); setPracticeError(''); setBusy(true)
    try {
      const attempt = await request('/api/assessments/practice', { method: 'POST', body: practiceBody })
      setActiveAttempt(attempt); setCurrentQuestion(0); setSection('Taking test'); await loadMine()
    } catch (e) { setPracticeError(e.message) } finally { setBusy(false) }
  }

  const saveAnswer = (question, answer, marked = question.marked_for_review, seconds = question.seconds_spent || 0) => {
    const updated = { ...question, answer, marked_for_review: marked, seconds_spent: seconds }
    setActiveAttempt(current => current ? { ...current, questions: current.questions.map(item => item.exam_question_id === question.exam_question_id ? updated : item) } : current)
    saveQueue.current = saveQueue.current.then(async () => {
      setSaving(true)
      try {
        await request(`/api/assessments/attempts/${activeAttempt.id}/questions/${question.exam_question_id}`, { method: 'PUT', body: JSON.stringify({ answer, marked_for_review: marked, seconds_spent: seconds }) })
      } catch (e) { setError(e.message) } finally { setSaving(false) }
    })
  }

  const submitAttempt = async automatic => {
    if (!activeAttempt || activeAttempt.status !== 'in_progress' || submitLock.current) return
    if (!automatic && !window.confirm(submitConfirmText(activeAttempt))) return
    submitLock.current = true; setError(''); setBusy(true)
    try {
      flushCodeSave(); recordAnswer(current)
      await saveQueue.current
      await monitorRef.current?.settle()
      const attempt = await request(`/api/assessments/attempts/${activeAttempt.id}/submit`, { method: 'POST' })
      setActiveAttempt(attempt); setSection('Result'); setNotice('Assessment submitted. Your score is based on the saved answers.')
      await loadMine()
    } catch (e) { setError(e.message) } finally { submitLock.current = false; setBusy(false) }
  }

  useEffect(() => {
    if (activeAttempt?.status === 'in_progress' && secondsRemaining === 0 && activeAttempt.expires_at && Date.now() >= new Date(activeAttempt.expires_at).getTime()) submitAttempt(true)
    // submitAttempt is intentionally triggered only by attempt state and the countdown.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [secondsRemaining, activeAttempt?.status, activeAttempt?.expires_at])

  const openResult = async attemptId => {
    setError(''); setBusy(true)
    try { const result = await request(`/api/assessments/attempts/${attemptId}`); setActiveAttempt(result); setSelectedAttempt(null); setSection('Result') }
    catch (e) { setError(e.message) } finally { setBusy(false) }
  }

  const refreshQuestions = async () => {
    const params = new URLSearchParams()
    Object.entries(questionFilters).forEach(([key, value]) => value && params.set(key, value))
    setQuestions(await request(`/api/assessments/questions?${params.toString()}`))
  }

  const parseQuestionForm = () => {
    const { test_cases: testCases, coding, ...form } = questionForm
    const base = { ...form, subject_id: form.subject_id ? Number(form.subject_id) : null, topic_id: form.topic_id ? Number(form.topic_id) : null, marks: Number(form.marks), negative_marks: Number(form.negative_marks), tolerance: Number(form.tolerance), rubric: form.rubric.split('\n').map(item => item.trim()).filter(Boolean) }
    if (form.question_type === 'coding') {
      return { ...base, options: [], negative_marks: 0, tolerance: 0, correct_answer: { test_cases: testCases.map(test => ({ input: test.input, expected_output: test.expected_output, hidden: Boolean(test.hidden) })) }, coding: { ...coding, time_limit_seconds: Number(coding.time_limit_seconds) } }
    }
    const options = questionForm.options.split('\n').map(text => text.trim()).filter(Boolean).map((text, index) => ({ id: String.fromCharCode(65 + index), text }))
    let correct = String(questionForm.correct_answer ?? '').trim()
    if (questionForm.question_type === 'multiple_select') correct = correct.split(',').map(item => item.trim()).filter(Boolean)
    if (questionForm.question_type === 'numeric') correct = Number(correct)
    return { ...base, options, correct_answer: correct }
  }

  const saveQuestion = async event => {
    event.preventDefault(); setError(''); setNotice(''); setBusy(true)
    try {
      const payload = parseQuestionForm()
      await request(editingQuestion ? `/api/assessments/questions/${editingQuestion}` : '/api/assessments/questions', { method: editingQuestion ? 'PUT' : 'POST', body: JSON.stringify(payload) })
      setQuestionForm(blankQuestion); setEditingQuestion(null); setNotice(editingQuestion ? 'Question updated. Published examination snapshots remain unchanged.' : 'Question added to the question bank.')
      await loadAdmin()
    } catch (e) { setError(e.message) } finally { setBusy(false) }
  }

  const editQuestion = question => {
    setEditingQuestion(question.id)
    const isCoding = question.question_type === 'coding'
    const coding = isCoding ? { languages: question.coding?.languages || ['python'], starter_code: question.coding?.starter_code || {}, time_limit_seconds: question.coding?.time_limit_seconds || 2 } : blankQuestion.coding
    const testCases = isCoding && Array.isArray(question.correct_answer?.test_cases) ? question.correct_answer.test_cases.map(test => ({ input: test.input || '', expected_output: test.expected_output || '', hidden: Boolean(test.hidden) })) : blankQuestion.test_cases
    setQuestionForm({ ...blankQuestion, ...question, subject_id: question.subject_id || '', topic_id: question.topic_id || '', options: optionRows(question.options).map(row => row.text).join('\n'), correct_answer: isCoding ? '' : Array.isArray(question.correct_answer) ? question.correct_answer.join(', ') : question.correct_answer, rubric: (question.rubric || []).join('\n'), coding, test_cases: testCases })
    setSection('Question bank')
  }

  const deactivateQuestion = async id => {
    if (!window.confirm('Deactivate this question? Existing examination snapshots will remain available.')) return
    try { await request(`/api/assessments/questions/${id}`, { method: 'DELETE' }); setNotice('Question deactivated.'); await loadAdmin() } catch (e) { setError(e.message) }
  }

  const createExam = async event => {
    event.preventDefault(); setError(''); setBusy(true)
    try {
      const payload = { ...examForm, shuffle_questions: examForm.adaptive ? false : examForm.shuffle_questions, adaptive_question_count: examForm.adaptive ? Number(examForm.adaptive_question_count) || null : null, question_delivery: variantDelivery, starts_at: examForm.starts_at || null, ends_at: examForm.ends_at || null, job_id: examForm.job_id ? Number(examForm.job_id) : null, audience_data: { student_ids: examForm.student_ids.map(Number) }, question_ids: selectedQuestionIds, variant_groups: variantDelivery === 'variants' ? variantGroups : [], sections: [] }
      const exam = await request(editingExam ? `/api/assessments/exams/${editingExam}` : '/api/assessments/exams', { method: editingExam ? 'PUT' : 'POST', body: JSON.stringify(payload) })
      setNotice(`Draft “${exam.title}” saved with ${exam.question_count} questions.`); setExamForm(blankExam); setSelectedQuestionIds([]); setVariantGroups([]); setVariantDelivery('same'); setEditingExam(null); await loadAdmin()
    } catch (e) { setError(e.message) } finally { setBusy(false) }
  }

  const editDraft = exam => {
    setEditingExam(exam.id)
    const groups = (exam.questions || []).map(question => (question.variant_snapshots || []).map(item => item.question_id).filter(Boolean)).filter(group => group.length > 1)
    setExamForm({ ...blankExam, ...exam, adaptive: Boolean(exam.adaptive), adaptive_question_count: exam.adaptive_question_count || '', monitoring: exam.monitoring || 'off', starts_at: localDateTimeInput(exam.starts_at), ends_at: localDateTimeInput(exam.ends_at), job_id: exam.job_id || '', student_ids: exam.audience_data?.student_ids || [] })
    setVariantGroups(groups); setVariantDelivery(exam.question_delivery || (groups.length ? 'variants' : 'same'))
    setSelectedQuestionIds([...new Set((exam.questions || []).flatMap(question => question.variant_snapshots?.map(item => item.question_id) || [question.question_id]).filter(Boolean))])
    setSection('Examinations')
  }

  const publishExam = async exam => {
    setError('')
    try { await request(`/api/assessments/exams/${exam.id}/publish`, { method: 'POST' }); setNotice(`“${exam.title}” is published.`); await loadAdmin() }
    catch (e) { setError(e.message) }
  }

  const deactivateExam = async exam => {
    if (!window.confirm(`Delete or deactivate “${exam.title}”? Submitted attempt history is preserved.`)) return
    try { await request(`/api/assessments/exams/${exam.id}`, { method: 'DELETE' }); setNotice('Assessment removed from the active list.'); await loadAdmin() }
    catch (e) { setError(e.message) }
  }

  const showAnalytics = async exam => {
    setError(''); setActiveExam(exam); setSection('Results & analytics'); setBusy(true)
    try { const [stats, rows] = await Promise.all([request(`/api/assessments/admin/exams/${exam.id}/analytics`), request(`/api/assessments/admin/attempts?exam_id=${exam.id}`)]); setAnalytics(stats); setSelectedAttempt(rows) }
    catch (e) { setError(e.message) } finally { setBusy(false) }
  }

  const aiGenerate = async (event, countOverride = null, replaceIndex = null) => {
    event?.preventDefault(); setError(''); setBusy(true)
    try {
      const subject = subjects.find(item => String(item.id) === String(generatorForm.subject_id))
      const topic = subject?.topics?.find(item => String(item.id) === String(generatorForm.topic_id))
      const output = await request('/api/assessments/questions/ai-generate', { method: 'POST', body: JSON.stringify({ ...generatorForm, subject: subject?.name || 'General assessment', subject_id: subject?.id || null, topic: topic?.name || generatorForm.topic, topic_id: topic?.id || null, count: countOverride || Number(generatorForm.count) }) })
      if (replaceIndex == null) setGeneratedQuestions(output.questions)
      else setGeneratedQuestions(current => current.map((item, index) => index === replaceIndex ? output.questions[0] : item))
      setNotice('AI questions are preview-only. Review each question and answer before adding it to the bank.')
    } catch (e) { setError(e.message) } finally { setBusy(false) }
  }

  const saveGenerated = async index => {
    const item = generatedQuestions[index]
    if (!item?.ready_for_review || item.validation_issues?.length) return
    try {
      const subject = subjects.find(value => String(value.id) === String(generatorForm.subject_id))
      await request('/api/assessments/questions', { method: 'POST', body: JSON.stringify({ ...item, subject_id: subject?.id || null, topic_id: generatorForm.topic_id ? Number(generatorForm.topic_id) : null, source: 'ai' }) })
      setGeneratedQuestions(current => current.filter((_, i) => i !== index)); setNotice('Reviewed AI question saved in the question bank.'); await loadAdmin()
    } catch (e) { setError(e.message) }
  }

  const validatePreview = async index => {
    try {
      const result = await request('/api/assessments/questions/validate-preview', { method: 'POST', body: JSON.stringify({ question: generatedQuestions[index] }) })
      setGeneratedQuestions(current => current.map((item, i) => i === index ? { ...item, ...result } : item))
    } catch (e) { setError(e.message) }
  }

  const extractQuestionDocument = async event => {
    event.preventDefault(); if (!importFile) return
    setBusy(true); setError(''); setExtractedQuestions([])
    try {
      const body = new FormData(); body.append('file', importFile); body.append('category', importMetadata.category)
      if (importMetadata.subject_id) body.append('subject_id', importMetadata.subject_id)
      if (importMetadata.topic_id) body.append('topic_id', importMetadata.topic_id)
      const result = await request('/api/assessments/questions/extract-document', { method: 'POST', body })
      setExtractedQuestions(result.questions); setImportSelection(result.questions.map((_, index) => index))
      setNotice(`${result.count} question(s) extracted. Review and select what to import.`)
      if (!result.count) setError('No questions were detected. The document should number questions and label multiple-choice options (A., B., C.).')
    } catch (e) { setError(e.message) } finally { setBusy(false) }
  }

  const importSelectedQuestions = async () => {
    const selected = extractedQuestions.filter((_, index) => importSelection.includes(index))
    if (!selected.length) return
    setBusy(true); setError('')
    try {
      const result = await request('/api/assessments/questions/import-extracted', { method: 'POST', body: JSON.stringify({ questions: selected }) })
      setNotice(`${result.count} reviewed question(s) added to the bank.`); setExtractedQuestions([]); setImportSelection([]); setImportFile(null); await loadAdmin()
    } catch (e) { setError(e.message) } finally { setBusy(false) }
  }

  const groupSelectedVariants = () => {
    const rows = questions.filter(question => selectedQuestionIds.includes(question.id))
    if (rows.length < 2 || rows.some(question => !question.topic_id || question.topic_id !== rows[0].topic_id || question.subject_id !== rows[0].subject_id || question.difficulty !== rows[0].difficulty || question.question_type !== rows[0].question_type || question.marks !== rows[0].marks)) {
      setError('Select at least two questions with the same topic, difficulty, type, and marks to make a variant slot.'); return
    }
    setVariantGroups(current => [...current.filter(group => !group.some(id => selectedQuestionIds.includes(id))), selectedQuestionIds])
    setVariantDelivery('variants'); setError('')
  }

  const saveSubject = async event => {
    event.preventDefault(); setError('')
    try { const subject = await request('/api/assessments/subjects', { method: 'POST', body: JSON.stringify(subjectForm) }); setSubjectForm({ name: '', category: 'Technical', description: '' }); setNotice(`Subject “${subject.name}” added.`); await loadCatalog() }
    catch (e) { setError(e.message) }
  }
  const saveTopic = async event => {
    event.preventDefault(); setError('')
    try { await request('/api/assessments/topics', { method: 'POST', body: JSON.stringify({ ...topicForm, subject_id: Number(topicForm.subject_id), parent_id: topicForm.parent_id ? Number(topicForm.parent_id) : null }) }); setTopicForm(current => ({ ...current, name: '' })); setNotice('Topic added.'); await loadCatalog() }
    catch (e) { setError(e.message) }
  }

  const downloadReport = async (url, filename) => {
    try { const response = await request(url); const blob = await response.blob(); const objectUrl = URL.createObjectURL(blob); const anchor = document.createElement('a'); anchor.href = objectUrl; anchor.download = filename; document.body.appendChild(anchor); anchor.click(); anchor.remove(); window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000) }
    catch (e) { setError(e.message) }
  }

  const startAdminAttemptReview = async attemptId => {
    setError('')
    try { setSelectedAttempt(await request(`/api/assessments/attempts/${attemptId}`)) } catch (e) { setError(e.message) }
  }

  const attemptsCard = useRef(null)
  const openLiveAttempt = async row => {
    const exam = exams.find(item => item.id === row.exam_id)
    if (exam) await showAnalytics(exam)
    await startAdminAttemptReview(row.attempt_id)
    attemptsCard.current?.scrollIntoView({ block: 'start' })
  }
  const backToAttempts = () => activeExam ? showAnalytics(activeExam) : setSelectedAttempt(null)

  // While results are open, keep what monitoring recorded up to date for tests that are still running.
  const showingResults = user?.role === 'admin' && section === 'Results & analytics'
  const listedExamId = showingResults && Array.isArray(selectedAttempt) ? activeExam?.id : null
  const openRunningId = showingResults && selectedAttempt?.status === 'in_progress' ? selectedAttempt.id : null
  useLiveRefresh(async isCurrent => {
    const rows = await request(`/api/assessments/admin/attempts?exam_id=${listedExamId}`)
    if (isCurrent()) setSelectedAttempt(current => Array.isArray(current) && current[0]?.exam_id === listedExamId ? rows : current)
  }, Boolean(listedExamId) && selectedAttempt.some(row => row.status === 'in_progress'))
  useLiveRefresh(async isCurrent => {
    const fresh = await request(`/api/assessments/attempts/${openRunningId}`)
    if (isCurrent()) setSelectedAttempt(current => current?.id === fresh.id ? fresh : current)
  }, Boolean(openRunningId))

  const gradeDescriptive = async (question, marks, feedback) => {
    try { const updated = await request(`/api/assessments/attempts/${selectedAttempt.id}/questions/${question.exam_question_id}/grade`, { method: 'POST', body: JSON.stringify({ marks_awarded: Number(marks), feedback }) }); setSelectedAttempt(updated); setNotice('Manual score saved.') }
    catch (e) { setError(e.message) }
  }

  const recheckCode = async question => {
    try { const updated = await request(`/api/assessments/attempts/${selectedAttempt.id}/questions/${question.exam_question_id}/check-code`, { method: 'POST' }); setSelectedAttempt(updated); setNotice('Code checked again against all its test cases.') }
    catch (e) { setError(e.message) }
  }

  const filteredQuestions = useMemo(() => questions.filter(question => {
    return (!questionFilters.search || question.prompt.toLowerCase().includes(questionFilters.search.toLowerCase()))
      && (!questionFilters.subject_id || String(question.subject_id) === questionFilters.subject_id)
      && (!questionFilters.category || question.category === questionFilters.category)
      && (!questionFilters.difficulty || question.difficulty === questionFilters.difficulty)
  }), [questions, questionFilters])

  const current = activeAttempt?.questions?.[currentQuestion]
  useEffect(() => { currentQuestionRef.current = current || null }, [current])
  useEffect(() => {
    if (current?.exam_question_id) questionClock.current = { id: current.exam_question_id, started: Date.now() }
  }, [activeAttempt?.id, current?.exam_question_id])
  const recordAnswer = (question, answer = question?.answer, marked = question?.marked_for_review) => {
    if (!question) return
    const now = Date.now()
    const elapsed = questionClock.current.id === question.exam_question_id ? Math.floor((now - questionClock.current.started) / 1000) : 0
    questionClock.current = { id: question.exam_question_id, started: now }
    if (elapsed || answer !== question.answer || marked !== question.marked_for_review) saveAnswer(question, answer, marked, (Number(question.seconds_spent) || 0) + elapsed)
  }
  // Code answers save after a short pause in typing rather than on every keystroke.
  const updateCodeAnswer = (question, answer) => {
    const updated = { ...question, answer }
    setActiveAttempt(attempt => attempt ? { ...attempt, questions: attempt.questions.map(item => item.exam_question_id === question.exam_question_id ? { ...item, answer } : item) } : attempt)
    window.clearTimeout(codeSaveTimer.current)
    codeSaveTimer.current = window.setTimeout(() => {
      codeSaveTimer.current = null
      const latest = currentQuestionRef.current?.exam_question_id === question.exam_question_id ? currentQuestionRef.current : updated
      saveAnswer(latest, latest.answer)
    }, 1000)
  }
  function flushCodeSave() {
    if (!codeSaveTimer.current) return
    window.clearTimeout(codeSaveTimer.current); codeSaveTimer.current = null
    const latest = currentQuestionRef.current
    if (latest) saveAnswer(latest, latest.answer)
  }
  useEffect(() => () => window.clearTimeout(codeSaveTimer.current), [])
  const runSampleTests = (question, language, source) => request(`/api/assessments/attempts/${activeAttempt.id}/questions/${question.exam_question_id}/run-code`, { method: 'POST', body: JSON.stringify({ language, source }) })
  const nextAdaptive = async () => {
    if (!activeAttempt || busy) return
    setError(''); setBusy(true)
    try {
      flushCodeSave(); recordAnswer(current)
      await saveQueue.current
      const attempt = await request(`/api/assessments/attempts/${activeAttempt.id}/next`, { method: 'POST' })
      setActiveAttempt(attempt); setCurrentQuestion(Math.max(0, attempt.questions.length - 1))
    } catch (e) {
      setError(e.message)
      if (/time is up/i.test(e.message)) { const result = await request(`/api/assessments/attempts/${activeAttempt.id}`).catch(() => null); if (result) { setActiveAttempt(result); setSection('Result'); await loadMine().catch(() => {}) } }
    } finally { setBusy(false) }
  }
  const goToQuestion = index => {
    flushCodeSave()
    recordAnswer(current)
    setCurrentQuestion(index)
  }
  useEffect(() => {
    if (!activeAttempt || activeAttempt.status !== 'in_progress' || !current) return undefined
    const interval = window.setInterval(() => recordAnswer(currentQuestionRef.current), 15000)
    return () => window.clearInterval(interval)
    // Timer persistence is scoped to the current question; recordAnswer uses the latest rendered answer.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeAttempt?.id, activeAttempt?.status, currentQuestion, current?.exam_question_id])
  const chosenSubjects = subjects.filter(subject => practiceForm.subject_ids.includes(subject.id))
  const topicsForPractice = chosenSubjects.flatMap(subject => subject.topics || []).filter(topic => practiceForm.subject_ids.length === 0 || chosenSubjects.some(subject => subject.topics?.some(row => row.id === topic.id)))
  const topicsForQuestion = subjects.find(subject => String(subject.id) === String(questionForm.subject_id))?.topics || []
  const topicsForAi = subjects.find(subject => String(subject.id) === String(generatorForm.subject_id))?.topics || []

  const adminSections = ['Examinations', 'Question bank', 'Subjects & topics', 'Results & analytics']
  const studentSections = ['Available tests', 'Independent practice', 'Completed tests']
  const sections = user?.role === 'admin' ? adminSections : studentSections
  // Lettered options exactly as parseQuestionForm will save them, so the answer is picked from what is shown.
  const formChoices = String(questionForm.options || '').split('\n').map(text => text.trim()).filter(Boolean).map((text, index) => ({ id: String.fromCharCode(65 + index), text }))
  const pickedChoices = String(questionForm.correct_answer ?? '').split(',').map(item => item.trim()).filter(Boolean)
  const toggleChoice = (id, checked) => setQuestionForm(current => {
    const picked = String(current.correct_answer ?? '').split(',').map(item => item.trim()).filter(Boolean)
    const next = checked ? [...new Set([...picked, id])] : picked.filter(item => item !== id)
    return { ...current, correct_answer: next.sort().join(', ') }
  })

  return <section className="assessment-module">
    <header className="assessment-page-head"><div><p className="eyebrow">HIREX ASSESSMENT WORKSPACE</p><h1>{user?.role === 'admin' ? 'Assessments & question bank' : 'Assessments'}</h1><p className="muted">{user?.role === 'admin' ? 'Build, publish, and evaluate assessments.' : 'Take assigned assessments or practise independently. Practice results do not affect hiring decisions.'}</p></div>{section === 'Taking test' && <button className="assessment-button secondary" type="button" onClick={() => { flushCodeSave(); setSection('Available tests'); setNotice('Your answers are saved. Resume this test from Completed tests before its time runs out.'); loadMine().catch(e => setError(e.message)) }}><ArrowLeft size={15}/> Exit test</button>}</header>
    {shownError(error) && <div className="assessment-alert error"><AlertCircle size={16}/>{error}<button type="button" aria-label="Dismiss message" onClick={() => setError('')}>×</button></div>}
    {notice && <div className="assessment-alert success"><CheckCircle2 size={16}/>{notice}<button type="button" onClick={() => setNotice('')}>×</button></div>}
    {section !== 'Taking test' && section !== 'Result' && <nav className="assessment-tabs">{sections.map(item => <button key={item} className={section === item ? 'active' : ''} onClick={() => { setSection(item); setError(''); setNotice('') }}>{item}</button>)}</nav>}

    {user?.role === 'admin' && section === 'Examinations' && <>
      <div className="assessment-two-col">
        <form className="assessment-card" onSubmit={createExam}>
          <div className="assessment-card-head"><div><p className="eyebrow">{editingExam ? `DRAFT BUILDER · EDITING #${editingExam}` : 'DRAFT BUILDER'}</p><h2>{editingExam ? 'Edit examination' : 'Create examination'}</h2></div><FileCheck2 size={19}/></div>
          <label>Title<input required minLength="3" value={examForm.title} onChange={e => setExamForm({ ...examForm, title: e.target.value })}/></label>
          <label>Description<textarea rows="2" value={examForm.description} onChange={e => setExamForm({ ...examForm, description: e.target.value })}/></label>
          <div className="assessment-form-grid"><label>Duration (minutes)<input type="number" min="1" max="600" value={examForm.duration_minutes} onChange={e => setExamForm({ ...examForm, duration_minutes: Number(e.target.value) })}/></label><label>Passing marks<input type="number" min="0" step="0.5" value={examForm.passing_marks} onChange={e => setExamForm({ ...examForm, passing_marks: Number(e.target.value) })}/><small>0 means no passing mark</small></label><label>Attempt limit<input type="number" min="1" max="20" value={examForm.attempt_limit} onChange={e => setExamForm({ ...examForm, attempt_limit: Number(e.target.value) })}/></label><label>Test type<select value={examForm.assessment_type} onChange={e => setExamForm({ ...examForm, assessment_type: e.target.value })}><option value="technical">Technical</option><option value="aptitude">Aptitude</option><option value="communication">Communication</option><option value="mixed">Mixed assessment</option><option value="recruitment">Recruitment-specific</option><option value="practice">General assessment</option></select></label></div>
          <div className="assessment-form-grid"><label>Starts at<input type="datetime-local" value={examForm.starts_at} onChange={e => setExamForm({ ...examForm, starts_at: e.target.value })}/></label><label>Ends at<input type="datetime-local" value={examForm.ends_at} onChange={e => setExamForm({ ...examForm, ends_at: e.target.value })}/></label></div>
          <div className="assessment-form-grid"><label>Available to<select value={examForm.audience} onChange={e => setExamForm({ ...examForm, audience: e.target.value })}><option value="all">All students</option><option value="selected">Selected students</option><option value="job">Applicants to a job</option></select></label><label>Release solutions<select value={examForm.answer_release} onChange={e => setExamForm({ ...examForm, answer_release: e.target.value })}><option value="immediate">After each submission</option><option value="after_close">After scheduled close</option><option value="manual">After admin releases</option></select></label></div>
          {examForm.audience === 'selected' && <fieldset className="assessment-chip-field"><legend>Assign students{examForm.student_ids.length ? ` · ${examForm.student_ids.length} selected` : ""}</legend><div className="assessment-checkbox-grid assessment-chip-scroll">{students.map(student => <label key={student.id}><input type="checkbox" checked={examForm.student_ids.includes(student.id)} onChange={e => setExamForm({ ...examForm, student_ids: e.target.checked ? [...examForm.student_ids, student.id] : examForm.student_ids.filter(id => id !== student.id) })}/>{student.name} · {student.register_number || student.email}</label>)}</div><small>Tap students to add or remove them.</small></fieldset>}
          {examForm.audience === 'job' && <label>Job role<select required value={examForm.job_id} onChange={e => setExamForm({ ...examForm, job_id: e.target.value })}><option value="">Select a role</option>{jobs.map(job => <option key={job.id} value={job.id}>{job.title}</option>)}</select></label>}
          <label>Question delivery<select value={variantDelivery} onChange={e => { setVariantDelivery(e.target.value); if (e.target.value === 'variants') setExamForm(form => ({ ...form, adaptive: false })) }}><option value="same">Same questions for every student</option><option value="variants">Assign topic variants per student</option></select><small>Variant slots use one equivalent question from the selected pool for each student.</small></label>
          <label className="assessment-inline-check"><input type="checkbox" disabled={examForm.adaptive} checked={examForm.shuffle_questions && !examForm.adaptive} onChange={e => setExamForm({ ...examForm, shuffle_questions: e.target.checked })}/>Shuffle question order for each attempt{examForm.adaptive ? ' (adaptive tests pick their own order)' : ''}</label>
          <label className="assessment-inline-check"><input type="checkbox" checked={examForm.shuffle_options} onChange={e => setExamForm({ ...examForm, shuffle_options: e.target.checked })}/>Shuffle answer option order for each attempt</label>
          <fieldset className="assessment-chip-field hx-exam-extras"><legend>Adaptive difficulty and monitoring</legend>
            <label className="assessment-inline-check"><input type="checkbox" disabled={variantDelivery === 'variants'} checked={examForm.adaptive} onChange={e => setExamForm({ ...examForm, adaptive: e.target.checked })}/>Adaptive difficulty: a correct answer makes the next question harder; a wrong or skipped one makes it easier{variantDelivery === 'variants' ? ' (not available with topic variants)' : ''}</label>
            {examForm.adaptive && <label>Questions each student answers<input type="number" required min="1" max={Math.min(100, selectedQuestionIds.length || 100)} value={examForm.adaptive_question_count} onChange={e => setExamForm({ ...examForm, adaptive_question_count: e.target.value })}/><small>Choose a larger pool of easy, medium and hard questions below. Each student starts at medium and can't go back. Scores are out of the marks of the questions that student received.</small></label>}
            <label>Monitoring<select value={examForm.monitoring} onChange={e => setExamForm({ ...examForm, monitoring: e.target.value })}><option value="off">Off</option><option value="browser">Browser events</option><option value="camera">Browser events, camera and microphone</option></select><small>Notes events for you to review: leaving the test tab or window, copying question text, large pastes, leaving full screen{examForm.monitoring === 'camera' ? ', and, if the student turns on the camera and microphone, no face or more than one face in view, a phone, book, laptop, TV or monitor in view, and sustained sound' : ''}. Camera and microphone are analysed on the student's device; no video or audio is uploaded. Monitoring never changes scores or ends a test, and practice tests are never monitored.</small></label>
          </fieldset>
          <div className="assessment-bank-picker"><div className="assessment-bank-picker-head"><b>Choose questions</b><span>{selectedQuestionIds.length} selected · {variantDelivery === 'variants' ? `${variantGroups.length} variant slot(s)` : 'shared set'}</span></div><div className="assessment-filter-row"><input placeholder="Search question bank" value={questionFilters.search} onChange={e => setQuestionFilters({ ...questionFilters, search: e.target.value })}/><select value={questionFilters.subject_id} onChange={e => setQuestionFilters({ ...questionFilters, subject_id: e.target.value })}><option value="">All subjects</option>{subjects.map(subject => <option value={subject.id} key={subject.id}>{subject.name}</option>)}</select></div><div className="assessment-question-picker">{filteredQuestions.slice(0, 80).map(question => <label key={question.id} className="assessment-picker-row"><input type="checkbox" checked={selectedQuestionIds.includes(question.id)} onChange={e => { const next = e.target.checked ? [...selectedQuestionIds, question.id] : selectedQuestionIds.filter(id => id !== question.id); setSelectedQuestionIds(next); if (!e.target.checked) setVariantGroups(current => current.filter(group => !group.includes(question.id))) }}/><span>{question.prompt}<small>{question.category} · {subjects.find(row => row.id === question.subject_id)?.name || 'General'} · {question.difficulty} · {question.marks} mark(s)</small></span></label>)}{!filteredQuestions.length && <p className="muted">{listState === 'ready' ? 'The question bank is empty for these filters.' : listState === 'loading' ? 'Loading the question bank…' : 'The question bank could not be loaded.'}</p>}</div>{variantDelivery === 'variants' && <><button type="button" className="assessment-button secondary" onClick={groupSelectedVariants}>Group selected questions as one topic slot</button>{variantGroups.map((group, index) => <p className="assessment-help" key={index}>Variant slot {index + 1}: {group.map(id => questions.find(question => question.id === id)?.prompt).filter(Boolean).join(' · ')} <button type="button" className="assessment-icon danger" title="Remove variant group" onClick={() => setVariantGroups(current => current.filter((_, row) => row !== index))}><Trash2 size={13}/></button></p>)}</>}</div>
          <div className="assessment-actions"><button disabled={busy || selectedQuestionIds.length === 0} className="assessment-button primary"><Save size={15}/>{busy ? 'Saving…' : editingExam ? 'Save draft changes' : 'Save draft examination'}</button>{selectedQuestionIds.length === 0 && <small className="assessment-hint" role="note">Pick at least one question from the bank below to save this draft.</small>}{editingExam && <button type="button" className="assessment-button secondary" onClick={() => { setEditingExam(null); setExamForm(blankExam); setSelectedQuestionIds([]) }}>Cancel edit</button>}</div>
        </form>
        <section className="assessment-card"><div className="assessment-card-head"><div><p className="eyebrow">ASSESSMENT LIBRARY</p><h2>Examinations</h2></div><button className="assessment-button secondary" onClick={loadLists}><RefreshCw size={14}/> Refresh</button></div>{exams.length ? <div className="assessment-exam-list">{exams.map(exam => <article key={exam.id} className="assessment-exam-row"><div className="assessment-exam-title"><b>{exam.title}</b><span className={`badge ${exam.status === 'published' ? 'green' : exam.status === 'draft' ? 'amber' : 'red'}`}>{exam.status}</span></div><p>{exam.question_count} questions · {exam.max_marks} marks · {exam.duration_minutes} minutes · {exam.assessment_type}</p>{(exam.adaptive || (exam.monitoring && exam.monitoring !== 'off') || exam.has_coding) && <small>{[exam.adaptive && `Adaptive · ${exam.adaptive_question_count} questions per student`, exam.has_coding && 'Includes coding', exam.monitoring === 'browser' && 'Monitoring: browser events', exam.monitoring === 'camera' && 'Monitoring: browser, camera and microphone'].filter(Boolean).join(' · ')}</small>}{exam.starts_at || exam.ends_at ? <small>{dateTimeInput(exam.starts_at)} → {dateTimeInput(exam.ends_at)}</small> : null}<div className="assessment-actions">{exam.status === 'draft' && <><button className="assessment-button secondary" onClick={() => editDraft(exam)}>Edit draft</button><button className="assessment-button primary" onClick={() => publishExam(exam)}>Publish</button></>}{exam.status === 'published' && exam.answer_release === 'manual' && !exam.answers_released && <button className="assessment-button secondary" onClick={async () => { try { await request(`/api/assessments/exams/${exam.id}/release-answers`, { method: 'POST' }); setNotice('Answer key released.'); await loadAdmin() } catch (e) { setError(e.message) } }}>Release answers</button>}<button className="assessment-button secondary" onClick={() => showAnalytics(exam)}>View results</button><button className="assessment-button secondary" onClick={async () => { try { await request(`/api/assessments/exams/${exam.id}/duplicate`, { method: 'POST' }); setNotice('Draft copy created.'); await loadAdmin() } catch (e) { setError(e.message) } }}>Duplicate</button><button className="assessment-icon danger" title="Delete or deactivate" onClick={() => deactivateExam(exam)}><Trash2 size={14}/></button></div></article>)}</div> : <ListGate state={listState} onRetry={loadLists} label="examinations"><div className="assessment-empty"><p>No examinations yet.</p><small>Create questions in the bank, select them, and save a draft here. The seeded question bank is ready for a first practice assessment.</small></div></ListGate>}</section>
      </div>
    </>}

    {user?.role === 'admin' && section === 'Question bank' && <div className="assessment-two-col assessment-question-admin">
      <form className="assessment-card" onSubmit={saveQuestion}><div className="assessment-card-head"><div><p className="eyebrow">{editingQuestion ? 'EDIT QUESTION' : 'MANUAL QUESTION'}</p><h2>{editingQuestion ? 'Update question' : 'Add to question bank'}</h2></div><Plus size={19}/></div>
        <label>Question<textarea required minLength="8" rows="4" value={questionForm.prompt} onChange={e => setQuestionForm({ ...questionForm, prompt: e.target.value })}/></label>
        <div className="assessment-form-grid"><label>Subject<select value={questionForm.subject_id} onChange={e => setQuestionForm({ ...questionForm, subject_id: e.target.value, topic_id: '' })}><option value="">General</option>{subjects.map(subject => <option key={subject.id} value={subject.id}>{subject.name}</option>)}</select></label><label>Topic<select value={questionForm.topic_id} onChange={e => setQuestionForm({ ...questionForm, topic_id: e.target.value })}><option value="">Choose topic</option>{topicsForQuestion.map(topic => <option key={topic.id} value={topic.id}>{topic.name}</option>)}</select></label><label>Category<select value={questionForm.category} onChange={e => setQuestionForm({ ...questionForm, category: e.target.value })}><option>Aptitude</option><option>Communication</option><option>Technical</option><option>Other</option></select></label><label>Difficulty<select value={questionForm.difficulty} onChange={e => setQuestionForm({ ...questionForm, difficulty: e.target.value })}><option value="easy">Easy</option><option value="medium">Medium</option><option value="hard">Hard</option></select></label><label>Question type<select value={questionForm.question_type} onChange={e => setQuestionForm({ ...questionForm, question_type: e.target.value })}><option value="single_choice">Single choice</option><option value="multiple_select">Multiple select</option><option value="numeric">Numeric</option><option value="short_answer">Short answer</option><option value="descriptive">Descriptive · manual grading</option><option value="coding">Coding · marked by test cases</option></select></label><label>Marks<input type="number" min="0.5" step="0.5" value={questionForm.marks} onChange={e => setQuestionForm({ ...questionForm, marks: e.target.value })}/></label>{questionForm.question_type !== 'coding' && <label>Negative marks<input type="number" min="0" max={Number(questionForm.marks) > 0 ? questionForm.marks : undefined} step="0.25" value={questionForm.negative_marks} onChange={e => setQuestionForm({ ...questionForm, negative_marks: e.target.value })}/></label>}{questionForm.question_type === 'numeric' && <label>Accepted tolerance<input type="number" min="0" step="any" value={questionForm.tolerance} onChange={e => setQuestionForm({ ...questionForm, tolerance: e.target.value })}/></label>}</div>
        {['single_choice', 'multiple_select'].includes(questionForm.question_type) && <label>Options · one per line<textarea required rows="4" placeholder={'Option one\nOption two\nOption three\nOption four'} value={questionForm.options} onChange={e => setQuestionForm({ ...questionForm, options: e.target.value })}/><small>Options receive IDs A, B, C…</small></label>}
        {questionForm.question_type === 'coding' && <CodingQuestionFields value={questionForm} onChange={setQuestionForm} codingAvailable={capabilities.coding_available}/>}
        {questionForm.question_type === 'single_choice' && <label>Correct answer<select required value={formChoices.some(option => option.id === questionForm.correct_answer) ? questionForm.correct_answer : ''} onChange={e => setQuestionForm({ ...questionForm, correct_answer: e.target.value })}><option value="">{formChoices.length ? 'Choose the correct option' : 'Add the options above first'}</option>{formChoices.map(option => <option key={option.id} value={option.id}>{option.id} · {option.text}</option>)}</select></label>}
        {questionForm.question_type === 'multiple_select' && <fieldset><legend>Correct answers · choose two or more</legend>{formChoices.length ? <div className="assessment-checkbox-grid">{formChoices.map(option => <label key={option.id}><input type="checkbox" checked={pickedChoices.includes(option.id)} onChange={e => toggleChoice(option.id, e.target.checked)}/><span><b>{option.id}</b> · {option.text}</span></label>)}</div> : <small className="assessment-help">Add the options above first.</small>}</fieldset>}
        {!['coding', 'single_choice', 'multiple_select'].includes(questionForm.question_type) && <label>Correct answer<input required value={questionForm.correct_answer} onChange={e => setQuestionForm({ ...questionForm, correct_answer: e.target.value })} placeholder="Correct response"/></label>}
        {questionForm.question_type === 'descriptive' && <label>Rubric · one criterion per line<textarea required rows="3" value={questionForm.rubric} onChange={e => setQuestionForm({ ...questionForm, rubric: e.target.value })}/></label>}
        <label>Detailed solution / explanation<textarea required rows="3" value={questionForm.explanation} onChange={e => setQuestionForm({ ...questionForm, explanation: e.target.value })}/></label><label>Concept or formula<input value={questionForm.concept} onChange={e => setQuestionForm({ ...questionForm, concept: e.target.value })}/></label>
        <div className="assessment-actions"><button disabled={busy} className="assessment-button primary"><Save size={15}/>{editingQuestion ? 'Save update' : 'Add question'}</button>{editingQuestion && <button className="assessment-button secondary" type="button" onClick={() => { setQuestionForm(blankQuestion); setEditingQuestion(null) }}>Cancel edit</button>}</div>
      </form>
      <div className="assessment-stack"><form className="assessment-card" onSubmit={extractQuestionDocument}><div className="assessment-card-head"><div><p className="eyebrow">DOCUMENT QUESTION BANK</p><h2>Extract from PDF or Word</h2></div><FileCheck2 size={18}/></div><label>Question bank file<input type="file" accept=".pdf,.doc,.docx,application/pdf,application/msword,application/vnd.openxmlformats-officedocument.wordprocessingml.document" onChange={e => { const file=e.target.files?.[0]; if(!file)return; const allowed=/\.(pdf|doc|docx)$/i.test(file.name); if(!allowed){setError("Choose a PDF or Word document (.pdf, .doc, or .docx).");e.target.value="";setImportFile(null);return;} if(file.size>15*1024*1024){setError("The document must be 15 MB or smaller.");e.target.value="";setImportFile(null);return;} setError("");setImportFile(file); }}/><small>Accepted files: PDF or Word (.pdf, .doc, .docx), up to 15 MB. Number questions and label options A., B., C. for best extraction.</small></label><div className="assessment-form-grid"><label>Category<select value={importMetadata.category} onChange={e => setImportMetadata({ ...importMetadata, category: e.target.value })}><option>Aptitude</option><option>Communication</option><option>Technical</option><option>Other</option></select></label><label>Subject<select value={importMetadata.subject_id} onChange={e => setImportMetadata({ ...importMetadata, subject_id: e.target.value, topic_id: '' })}><option value="">General</option>{subjects.map(subject => <option key={subject.id} value={subject.id}>{subject.name}</option>)}</select></label><label>Topic<select value={importMetadata.topic_id} onChange={e => setImportMetadata({ ...importMetadata, topic_id: e.target.value })}><option value="">Choose topic</option>{subjects.find(subject => String(subject.id) === String(importMetadata.subject_id))?.topics?.map(topic => <option key={topic.id} value={topic.id}>{topic.name}</option>)}</select></label></div><button className="assessment-button secondary" disabled={busy || !importFile}>{busy ? 'Extracting…' : 'Extract questions for review'}</button>{extractedQuestions.length > 0 && <><p className="assessment-help">Review the extracted question, answer, and explanation. Import only saves the checked questions after validation.</p><div className="assessment-exam-list">{extractedQuestions.map((item, index) => <article className="assessment-ai-preview" key={index}><label className="assessment-inline-check"><input type="checkbox" checked={importSelection.includes(index)} onChange={e => setImportSelection(current => e.target.checked ? [...current, index] : current.filter(value => value !== index))}/>Import question {index + 1} · {item.question_type.replace('_', ' ')}</label><label>Question<textarea rows="3" value={item.prompt} onChange={e => setExtractedQuestions(current => current.map((row, i) => i === index ? { ...row, prompt: e.target.value } : row))}/></label>{item.options?.length > 0 && <p>{item.options.map(option => `${option.id}. ${option.text}`).join(' · ')}</p>}<label>Correct answer<input value={Array.isArray(item.correct_answer) ? item.correct_answer.join(', ') : item.correct_answer ?? ''} onChange={e => setExtractedQuestions(current => current.map((row, i) => i === index ? { ...row, correct_answer: row.question_type === 'numeric' && e.target.value !== '' ? Number(e.target.value) : e.target.value } : row))}/></label><label>Solution / explanation<textarea rows="2" value={item.explanation} onChange={e => setExtractedQuestions(current => current.map((row, i) => i === index ? { ...row, explanation: e.target.value } : row))}/></label></article>)}</div><button type="button" className="assessment-button primary" disabled={busy || !importSelection.length} onClick={importSelectedQuestions}>{busy ? 'Importing…' : `Import ${importSelection.length} selected question(s)`}</button></>}</form><form className="assessment-card" onSubmit={event => { event.preventDefault(); refreshQuestions().catch(e => setError(e.message)) }}><div className="assessment-card-head"><div><p className="eyebrow">QUESTION BANK</p><h2>Search and reuse</h2></div><button className="assessment-button secondary"><RefreshCw size={14}/> Filter</button></div><div className="assessment-filter-row"><input placeholder="Search text" value={questionFilters.search} onChange={e => setQuestionFilters({ ...questionFilters, search: e.target.value })}/><select value={questionFilters.subject_id} onChange={e => setQuestionFilters({ ...questionFilters, subject_id: e.target.value })}><option value="">All subjects</option>{subjects.map(subject => <option key={subject.id} value={subject.id}>{subject.name}</option>)}</select><select value={questionFilters.difficulty} onChange={e => setQuestionFilters({ ...questionFilters, difficulty: e.target.value })}><option value="">All difficulties</option><option value="easy">Easy</option><option value="medium">Medium</option><option value="hard">Hard</option></select></div><div className="assessment-exam-list">{filteredQuestions.map(question => <article className="assessment-question-row" key={question.id}><div className="assessment-exam-title"><b>{question.prompt}</b><span className="badge blue">{question.difficulty}</span></div><small>{question.category} · {subjects.find(row => row.id === question.subject_id)?.name || 'General'} · {question.marks} mark(s) · {question.source}</small><div className="assessment-answer-preview"><b>Correct:</b> {answerLabel(question, question.correct_answer)}<p>{question.explanation}</p></div><div className="assessment-actions"><button className="assessment-button secondary" type="button" onClick={() => editQuestion(question)}>Edit</button><button className="assessment-icon danger" type="button" title="Deactivate" onClick={() => deactivateQuestion(question.id)}><Trash2 size={14}/></button></div></article>)}</div></form>
        <form className="assessment-card" onSubmit={aiGenerate}><div className="assessment-card-head"><div><p className="eyebrow">AI QUESTION DRAFTS</p><h2>Generate for review</h2></div><Sparkles size={18}/></div><div className="assessment-form-grid"><label>Subject<select value={generatorForm.subject_id} onChange={e => setGeneratorForm({ ...generatorForm, subject_id: e.target.value, topic_id: '' })}><option value="">General</option>{subjects.map(subject => <option key={subject.id} value={subject.id}>{subject.name}</option>)}</select></label><label>Topic<select value={generatorForm.topic_id} onChange={e => setGeneratorForm({ ...generatorForm, topic_id: e.target.value, topic: topicsForAi.find(topic => String(topic.id) === e.target.value)?.name || '' })}><option value="">Any topic</option>{topicsForAi.map(topic => <option key={topic.id} value={topic.id}>{topic.name}</option>)}</select></label><label>Difficulty<select value={generatorForm.difficulty} onChange={e => setGeneratorForm({ ...generatorForm, difficulty: e.target.value })}><option value="easy">Easy</option><option value="medium">Medium</option><option value="hard">Hard</option></select></label><label>Type<select value={generatorForm.question_type} onChange={e => setGeneratorForm({ ...generatorForm, question_type: e.target.value })}><option value="single_choice">Single choice</option><option value="multiple_select">Multiple select</option><option value="numeric">Numeric</option><option value="short_answer">Short answer</option></select></label><label>Question count<input type="number" min="1" max="50" value={generatorForm.count} onChange={e => setGeneratorForm({ ...generatorForm, count: e.target.value })}/></label></div><button className="assessment-button secondary" disabled={busy}><Sparkles size={15}/>{busy ? 'Generating…' : 'Generate preview'}</button><small className="assessment-help">Requires a configured Groq or Gemini provider on the backend. Generated questions are not saved or published until you review and approve each one.</small>{generatedQuestions.map((question, index) => <article className="assessment-ai-preview" key={index}><div className="assessment-exam-title"><b>Preview {index + 1}</b><span className={`badge ${question.ready_for_review ? 'green' : 'red'}`}>{question.ready_for_review ? 'Ready for review' : 'Needs correction'}</span></div><label>Question<textarea rows="3" value={question.prompt || ''} onChange={e => setGeneratedQuestions(current => current.map((item, i) => i === index ? { ...item, prompt: e.target.value, validation_issues: ['Edited question needs revalidation.'], ready_for_review: false } : item))}/></label>{['single_choice','multiple_select'].includes(question.question_type) && <label>Answer options · one per line<textarea rows="3" value={optionRows(question.options).map(item => item.text).join('\n')} onChange={e => setGeneratedQuestions(current => current.map((item, i) => { if (i !== index) return item; const options = e.target.value.split('\n').map(text => text.trim()).filter(Boolean).map((text, optionIndex) => ({ id: String.fromCharCode(65 + optionIndex), text })); return { ...item, options, validation_issues: ['Edited question needs revalidation.'], ready_for_review: false } }))}/></label>}<label>Correct answer{question.question_type==='multiple_select'?' · comma-separated IDs':''}<input value={Array.isArray(question.correct_answer)?question.correct_answer.join(', '):question.correct_answer??''} onChange={e => setGeneratedQuestions(current => current.map((item, i) => { if (i !== index) return item; let correct_answer=e.target.value; if (item.question_type==='multiple_select') correct_answer=correct_answer.split(',').map(value=>value.trim()).filter(Boolean); else if (item.question_type==='numeric') correct_answer=Number(correct_answer); return { ...item, correct_answer, validation_issues: ['Edited answer needs revalidation.'], ready_for_review: false } }))}/></label><label>Explanation<textarea rows="2" value={question.explanation || ''} onChange={e => setGeneratedQuestions(current => current.map((item, i) => i === index ? { ...item, explanation: e.target.value, validation_issues: ['Edited question needs revalidation.'], ready_for_review: false } : item))}/></label>{question.validation_issues?.length > 0 && <p className="error" role="alert">{question.validation_issues.join(' ')}</p>}<div className="assessment-actions"><button type="button" className="assessment-button secondary" onClick={() => validatePreview(index)}>Validate edits</button><button type="button" className="assessment-button primary" disabled={!question.ready_for_review} onClick={() => saveGenerated(index)}>Approve & add</button><button type="button" className="assessment-button secondary" onClick={() => aiGenerate(null, 1, index)}>Regenerate one</button><button type="button" className="assessment-icon danger" title="Remove preview" onClick={() => setGeneratedQuestions(current => current.filter((_, i) => i !== index))}><Trash2 size={14}/></button></div></article>)}</form>
      </div>
    </div>}

    {user?.role === 'admin' && section === 'Subjects & topics' && <div className="assessment-two-col"><div className="assessment-card"><form onSubmit={saveSubject}><div className="assessment-card-head"><div><p className="eyebrow">EXTENSIBLE CATALOG</p><h2>Add subject</h2></div></div><label>Subject name<input required value={subjectForm.name} onChange={e => setSubjectForm({ ...subjectForm, name: e.target.value })}/></label><label>Category<select value={subjectForm.category} onChange={e => setSubjectForm({ ...subjectForm, category: e.target.value })}><option>Technical</option><option>Aptitude</option><option>Communication</option><option>Other</option></select></label><label>Description<textarea rows="2" value={subjectForm.description} onChange={e => setSubjectForm({ ...subjectForm, description: e.target.value })}/></label><button type="submit" className="assessment-button primary"><Plus size={15}/>Add subject</button></form><hr/><form onSubmit={saveTopic}><h3>Add topic / subtopic</h3><div className="assessment-topic-form"><label>Parent subject<select required value={topicForm.subject_id} onChange={e => setTopicForm({ ...topicForm, subject_id: e.target.value, parent_id: '' })}><option value="">Select subject</option>{subjects.map(subject => <option key={subject.id} value={subject.id}>{subject.name}</option>)}</select></label><label>Topic name<input required value={topicForm.name} onChange={e => setTopicForm({ ...topicForm, name: e.target.value })}/></label><label>Parent topic (optional)<select value={topicForm.parent_id} onChange={e => setTopicForm({ ...topicForm, parent_id: e.target.value })}><option value="">Top-level topic</option>{subjects.find(item => String(item.id) === String(topicForm.subject_id))?.topics?.map(topic => <option key={topic.id} value={topic.id}>{topic.name}</option>)}</select></label><button type="submit" className="assessment-button secondary"><Plus size={14}/>Add topic</button></div></form></div><section className="assessment-card"><div className="assessment-card-head"><div><p className="eyebrow">SUBJECTS & TOPICS</p><h2>Available catalog</h2></div></div><div className="assessment-subject-list">{subjects.map(subject => <article className="assessment-subject" key={subject.id}><div className="assessment-exam-title"><b>{subject.name}</b><span className="badge blue">{subject.category}</span></div><div className="assessment-tags">{subject.topics?.map(topic => <span key={topic.id}>{topic.name}</span>)}</div></article>)}</div></section></div>}

    {user?.role === 'admin' && section === 'Results & analytics' && <div className="assessment-stack"><LiveTests request={request} onOpen={openLiveAttempt}/><section className="assessment-card"><div className="assessment-card-head"><div><p className="eyebrow">EXAMINATION RESULTS</p><h2>{activeExam?.title || 'Select an examination'}</h2></div>{activeExam && <button className="assessment-button secondary" onClick={() => downloadReport(`/api/assessments/reports/attempts.csv?exam_id=${activeExam.id}`, `hirex-assessment-${activeExam.id}.csv`)}><Download size={14}/>CSV report</button>}</div><label>Examination<select value={activeExam?.id || ''} onChange={e => { const exam = exams.find(item => String(item.id) === e.target.value); if (exam) showAnalytics(exam) }}><option value="">Choose examination</option>{exams.map(exam => <option key={exam.id} value={exam.id}>{exam.title}</option>)}</select></label>{analytics && <><div className="assessment-metrics">{[['Assigned', analytics.assigned], ['Started', analytics.started], ['Completed', analytics.completed], ['In progress', analytics.incomplete], ['Passed', analytics.exam?.passing_marks ? analytics.passed : '—'], ['Failed', analytics.exam?.passing_marks ? analytics.failed : '—'], ['Average', analytics.average_percentage == null ? '—' : `${analytics.average_percentage}%`], ['Pass rate', analytics.pass_percentage == null ? '—' : `${analytics.pass_percentage}%`]].map(([label, value]) => <div key={label}><small>{label}</small><b>{value}</b></div>)}</div><h3>Performance by subject</h3><div className="assessment-breakdown">{analytics.subject_averages.map(row => <span key={row.subject}>{row.subject}<b>{row.average_percentage}%</b></span>)}</div><h3>Question analysis</h3><div className="assessment-exam-list">{analytics.question_stats.map(row => <article className="assessment-question-row" key={row.position}><b>Q{row.position} · {row.prompt}</b><small>{row.category} · {row.difficulty} · correct {row.correct}/{row.attempts} · avg {row.average_seconds}s</small><div className="assessment-progress"><i style={{ width: `${row.correct_rate}%` }}/></div></article>)}</div></>}</section><section ref={attemptsCard} className="assessment-card"><div className="assessment-card-head"><div><p className="eyebrow">STUDENT ATTEMPTS</p><h2>Individual analysis</h2></div>{selectedAttempt && !Array.isArray(selectedAttempt) && <button className="assessment-button secondary" onClick={backToAttempts}><ArrowLeft size={14}/>Back to all attempts</button>}</div><div className="assessment-exam-list">{(Array.isArray(selectedAttempt) ? selectedAttempt : []).map(row => <article key={row.attempt_id} className="assessment-question-row"><div className="assessment-exam-title"><b>{row.student_name}</b><span className={`badge ${row.status === 'submitted' ? 'green' : row.status === 'pending_review' ? 'amber' : 'blue'}`}>{row.status}</span></div><p>{row.register_number || row.student_email} · {row.title}</p><small>{row.percentage}% · {row.score}/{row.max_marks} · {Math.round(row.time_taken_seconds / 60)} min</small><AttemptMonitoring row={row}/><button className="assessment-button secondary" onClick={() => startAdminAttemptReview(row.attempt_id)}>Open answers</button></article>)}{activeExam && Array.isArray(selectedAttempt) && !selectedAttempt.length && <p className="muted">No attempts yet for this assessment.</p>}</div>{selectedAttempt && !Array.isArray(selectedAttempt) && <AdminAttemptResult attempt={selectedAttempt} onGrade={gradeDescriptive} onRecheck={recheckCode}/>}</section></div>}

    {user?.role !== 'admin' && section === 'Available tests' && <section className="assessment-card"><div className="assessment-card-head"><div><p className="eyebrow">ASSIGNED ASSESSMENTS</p><h2>Available tests</h2></div><button className="assessment-button secondary" onClick={loadLists}><RefreshCw size={14}/>Refresh</button></div><div className="assessment-exam-list">{mine.available.map(exam => <article className="assessment-exam-row" key={exam.id}><div className="assessment-exam-title"><b>{exam.title}</b><span className={`badge ${exam.status === 'available' ? 'green' : exam.status === 'in_progress' ? 'blue' : 'amber'}`}>{exam.status.replaceAll('_', ' ')}</span></div><p>{exam.description}</p><small>{exam.question_count} questions · {exam.adaptive ? 'adaptive difficulty' : `${exam.max_marks} marks`} · {exam.duration_minutes} minutes · {exam.attempts_used}/{exam.attempt_limit} attempts</small>{exam.adaptive && <p className="assessment-help">Each answer sets the difficulty of your next question, and you can't go back to a previous one.</p>}{exam.monitoring === 'browser' && <p className="assessment-caveat">This test notes, for the recruiter to review, when you leave the test tab or window, copy question text, paste a large block of text or leave full screen. It doesn't change your score.</p>}{exam.monitoring === 'camera' && <p className="assessment-caveat">This test asks to use your camera and microphone to note when no face, more than one face, a phone, book, laptop, TV or monitor is in view, or sound lasts a while. It also notes leaving the tab or window, copying question text, large pastes and leaving full screen. You can continue without the camera. Video and audio are analysed on your device and never uploaded; only event names and times are saved for the recruiter. It doesn't change your score.</p>}{exam.starts_at || exam.ends_at ? <small>{dateTimeInput(exam.starts_at)} → {dateTimeInput(exam.ends_at)}</small> : null}<div className="assessment-actions">{exam.status === 'in_progress' && exam.attempt_id ? <button className="assessment-button primary" onClick={() => startAttempt(exam.attempt_id, true)}>Continue test</button> : exam.status === 'available' ? <button className="assessment-button primary" disabled={busy} onClick={() => startAttempt(exam.id)}>Start assessment</button> : exam.status === 'completed' && exam.attempt_id ? <button className="assessment-button secondary" onClick={() => openResult(exam.attempt_id)}>View result</button> : null}</div></article>)}{!mine.available.length && <ListGate state={listState} onRetry={loadLists} label="tests"><div className="assessment-empty"><p>No assigned tests are currently available.</p><small>You can still practise independently using the subject and topic question bank.</small></div></ListGate>}</div></section>}

    {user?.role !== 'admin' && section === 'Independent practice' && <div className="assessment-two-col"><form className="assessment-card" onSubmit={launchPractice}><div className="assessment-card-head"><div><p className="eyebrow">PERSONAL LEARNING</p><h2>Build a practice test</h2></div><ShieldCheck size={19}/></div><p className="assessment-caveat">Practice results are private to you and never affect ATS scores, job qualification, or recruitment decisions.</p><label>Assessment category<select value={practiceForm.category} onChange={e => setPracticeForm({ ...practiceForm, category: e.target.value })}><option>Mixed</option><option>Aptitude</option><option>Communication</option><option>Technical</option></select></label><fieldset className="assessment-chip-field"><legend>Subjects · leave empty for all</legend><div className="assessment-checkbox-grid">{subjects.map(subject => <label key={subject.id} className={subject.question_count === 0 ? 'is-empty' : undefined} title={subject.question_count === 0 ? 'No questions in this subject yet' : undefined}><input type="checkbox" disabled={subject.question_count === 0 && !practiceForm.subject_ids.includes(subject.id)} checked={practiceForm.subject_ids.includes(subject.id)} onChange={e => setPracticeForm({ ...practiceForm, subject_ids: e.target.checked ? [...practiceForm.subject_ids, subject.id] : practiceForm.subject_ids.filter(id => id !== subject.id), topic_ids: [] })}/>{subject.name}{typeof subject.question_count === 'number' && <em className="chip-count">{subject.question_count}</em>}</label>)}</div></fieldset><fieldset className="assessment-chip-field"><legend>Topics · optional</legend><div className="assessment-checkbox-grid assessment-chip-scroll">{topicsForPractice.map(topic => <label key={topic.id} className={topic.question_count === 0 ? 'is-empty' : undefined} title={topic.question_count === 0 ? 'No questions in this topic yet' : undefined}><input type="checkbox" disabled={topic.question_count === 0 && !practiceForm.topic_ids.includes(topic.id)} checked={practiceForm.topic_ids.includes(topic.id)} onChange={e => setPracticeForm({ ...practiceForm, topic_ids: e.target.checked ? [...practiceForm.topic_ids, topic.id] : practiceForm.topic_ids.filter(id => id !== topic.id) })}/>{topic.name}{typeof topic.question_count === 'number' && <em className="chip-count">{topic.question_count}</em>}</label>)}</div><small>Pick any number of topics, or none for all.</small></fieldset><div className="assessment-form-grid"><label>Difficulty<select value={practiceForm.difficulty} onChange={e => setPracticeForm({ ...practiceForm, difficulty: e.target.value })}><option value="mixed">Mixed levels</option><option value="easy">Easy</option><option value="medium">Medium</option><option value="hard">Hard</option></select></label><label>Question count<input type="number" min="1" max="50" value={practiceForm.question_count} onChange={e => setPracticeForm({ ...practiceForm, question_count: Number(e.target.value) })}/></label><label>Duration (minutes)<input type="number" min="1" max="600" value={practiceForm.duration_minutes} onChange={e => setPracticeForm({ ...practiceForm, duration_minutes: Number(e.target.value) })}/></label></div>{practicePool !== null && <div className={`practice-pool${practicePool < practiceForm.question_count ? ' is-short' : ''}`} role="status">{practicePool === 0 ? <span>No questions match these choices. Try other subjects, a different difficulty or category, or fewer topics.</span> : practicePool < practiceForm.question_count ? <><span>Only <b>{practicePool}</b> {practicePool === 1 ? 'question matches' : 'questions match'} these choices, but the test asks for {practiceForm.question_count}.</span><button type="button" className="practice-pool-fix" onClick={() => setPracticeForm({ ...practiceForm, question_count: practicePool })}>Use {practicePool}</button></> : <span><b>{practicePool}</b> {practicePool === 1 ? 'question matches' : 'questions match'} these choices.</span>}</div>}{practiceError && <p className="practice-error" role="alert"><AlertCircle size={15}/>{practiceError}</p>}<button className="assessment-button primary" disabled={busy || (practicePool !== null && practicePool < practiceForm.question_count)}><Plus size={15}/>{busy ? 'Preparing…' : 'Start practice'}</button></form><section className="assessment-card"><p className="eyebrow">HOW IT WORKS</p><h2>Practice with feedback</h2><ol className="assessment-instructions"><li>Choose the subjects and topics you want to practise.</li><li>Answers are autosaved to your personal attempt.</li><li>Submit to see correct answers and explanations right away.</li><li>Review topic and difficulty breakdowns to choose your next practice.</li></ol></section></div>}

    {user?.role !== 'admin' && section === 'Completed tests' && <section className="assessment-card"><div className="assessment-card-head"><div><p className="eyebrow">YOUR HISTORY</p><h2>Completed and saved attempts</h2></div><button className="assessment-button secondary" onClick={() => downloadReport('/api/assessments/reports/my-attempts.csv', 'hirex-my-assessments.csv')}><Download size={14}/>Download history</button></div><div className="assessment-exam-list">{mine.attempts.map(attempt => <article className="assessment-exam-row" key={attempt.attempt_id}><div className="assessment-exam-title"><b>{attempt.title}</b><span className={`badge ${attempt.is_practice ? 'blue' : 'green'}`}>{attempt.is_practice ? 'Practice' : attempt.status === 'in_progress' ? 'in progress' : attempt.status}</span>{attempt.is_practice && attempt.status === 'in_progress' && <span className="badge amber">In progress</span>}</div>{attempt.status === 'in_progress' ? <small>{dateTimeInput(attempt.started_at)} · Not submitted yet</small> : <small>{dateTimeInput(attempt.started_at)} · {attempt.score}/{attempt.max_marks} · {attempt.percentage}% · {Math.round(attempt.time_taken_seconds / 60)} min</small>}{attempt.status === 'in_progress' ? <button className="assessment-button secondary" disabled={busy} onClick={() => startAttempt(attempt.attempt_id, true)}>Resume</button> : <button className="assessment-button secondary" onClick={() => openResult(attempt.attempt_id)}>View analysis</button>}</article>)}{!mine.attempts.length && <ListGate state={listState} onRetry={loadLists} label="attempts"><p className="assessment-empty">No assessments taken yet.</p></ListGate>}</div></section>}

    {section === 'Taking test' && activeAttempt && current && <section className="assessment-card assessment-player" data-monitor-area>{activeAttempt.monitoring?.mode && activeAttempt.monitoring.mode !== 'off' && <TestMonitor key={activeAttempt.id} attemptId={activeAttempt.id} mode={activeAttempt.monitoring.mode} request={request} controlRef={monitorRef}/>}<div className="assessment-player-head"><div><p className="eyebrow">{activeAttempt.title}</p><h2>Question {currentQuestion + 1} of {activeAttempt.adaptive ? activeAttempt.adaptive.total : activeAttempt.questions.length}</h2><small>{current.category} · {current.difficulty} · {current.marks} mark(s)</small></div><div className={`assessment-timer ${secondsRemaining < 60 ? 'urgent' : ''}`}><Clock3 size={17}/>{formatTime(secondsRemaining)}</div></div><div className="assessment-progress"><i style={{ width: `${(currentQuestion + 1) / (activeAttempt.adaptive ? activeAttempt.adaptive.total : activeAttempt.questions.length) * 100}%` }}/></div>{activeAttempt.adaptive && <p className="assessment-help">Adaptive test: a correct answer makes the next question harder and a wrong or skipped one makes it easier. You can't go back to earlier questions.</p>}<p className="assessment-prompt">{current.prompt}</p>{current.question_type === 'coding' ? <CodingAnswer key={current.exam_question_id} question={current} codingAvailable={capabilities.coding_available} onChange={answer => updateCodeAnswer(current, answer)} onRun={(language, source) => runSampleTests(current, language, source)}/> : ['single_choice', 'multiple_select'].includes(current.question_type) ? <div className="assessment-options">{optionRows(current.options).map(option => { const selected = current.question_type === 'multiple_select' ? (Array.isArray(current.answer) ? current.answer : []).includes(option.id) : current.answer === option.id; return <label className={selected ? 'selected' : ''} key={option.id}><input type={current.question_type === 'multiple_select' ? 'checkbox' : 'radio'} name={`q-${current.exam_question_id}`} checked={selected} onChange={e => { let answer = current.answer; if (current.question_type === 'multiple_select') { const old = Array.isArray(answer) ? answer : []; answer = e.target.checked ? [...new Set([...old, option.id])] : old.filter(item => item !== option.id) } else answer = option.id; recordAnswer(current, answer) }}/><span><b>{option.id}</b>{option.text}</span></label>})}</div> : current.question_type === 'numeric' ? <label>Your numerical answer<input type="number" step="any" value={current.answer ?? ''} onChange={e => recordAnswer(current, e.target.value === '' ? null : Number(e.target.value))}/></label> : current.question_type === 'descriptive' ? <label>Your response<textarea rows="8" value={current.answer ?? ''} onChange={e => recordAnswer(current, e.target.value)}/><small>This response will be reviewed using the examination rubric.</small></label> : <label>Your answer<input value={current.answer ?? ''} onChange={e => recordAnswer(current, e.target.value)} /></label>}
      <div className="assessment-player-actions">{activeAttempt.adaptive ? <span/> : <button className={`assessment-button ${current.marked_for_review ? 'review-active' : 'secondary'}`} onClick={() => recordAnswer(current, current.answer, !current.marked_for_review)}><Flag size={15}/>{current.marked_for_review ? 'Marked for review' : 'Mark for review'}</button>}<span className="assessment-save-state">{saving ? 'Saving answer…' : 'Answers save automatically'}</span>{activeAttempt.adaptive ? <div>{activeAttempt.adaptive.delivered < activeAttempt.adaptive.total ? <button className="assessment-button primary" disabled={busy} onClick={nextAdaptive}>{busy ? 'Loading…' : 'Save and next'}<ChevronRight size={15}/></button> : <span className="muted">Last question · submit when you're ready</span>}</div> : <div><button className="assessment-button secondary" disabled={currentQuestion === 0} onClick={() => goToQuestion(Math.max(0, currentQuestion - 1))}><ChevronLeft size={15}/>Previous</button><button className="assessment-button secondary" disabled={currentQuestion >= activeAttempt.questions.length - 1} onClick={() => goToQuestion(Math.min(activeAttempt.questions.length - 1, currentQuestion + 1))}>Next<ChevronRight size={15}/></button></div>}</div>{!activeAttempt.adaptive && <div className="assessment-question-nav">{activeAttempt.questions.map((question, index) => <button key={question.exam_question_id} className={`${index === currentQuestion ? 'current' : ''} ${isAnswered(question.answer) ? 'answered' : ''} ${question.marked_for_review ? 'marked' : ''}`} onClick={() => goToQuestion(index)} aria-current={index === currentQuestion ? 'step' : undefined} aria-label={`Question ${index + 1}, ${isAnswered(question.answer) ? 'answered' : 'not answered'}${question.marked_for_review ? ', marked for review' : ''}`} title={`Question ${index + 1}${question.marked_for_review ? ', marked for review' : ''}`}>{index + 1}</button>)}</div>}<button className="assessment-button primary submit-assessment" disabled={busy} onClick={() => submitAttempt(false)}><CheckCircle2 size={15}/>{busy ? 'Submitting…' : 'Submit assessment'}</button></section>}

    {section === 'Result' && activeAttempt && <section className="assessment-result"><div className="assessment-card assessment-result-hero"><div><p className="eyebrow">{activeAttempt.title}</p><h2>{activeAttempt.status === 'in_progress' ? 'Assessment in progress' : activeAttempt.status === 'pending_review' ? 'Submitted · awaiting manual review' : 'Assessment result'}</h2><p>{activeAttempt.status === 'pending_review' ? 'Some answers are still waiting to be marked, so this score may change.' : activeAttempt.result?.passed ? 'You met the passing mark.' : activeAttempt.status === 'in_progress' ? 'Continue your saved attempt.' : 'Review your topic strengths and the explanations below.'}</p></div><div className="assessment-score"><b>{activeAttempt.score ?? 0}<small> / {activeAttempt.max_marks}</small></b><span>{activeAttempt.percentage ?? 0}%</span></div></div>{activeAttempt.result && <><div className="assessment-metrics">{[['Correct', activeAttempt.correct_count], ['Incorrect', activeAttempt.incorrect_count], ['Unanswered', activeAttempt.unanswered_count], ['Time used', `${Math.round(activeAttempt.time_taken_seconds / 60)} min`]].map(([label, value]) => <div key={label}><small>{label}</small><b>{value}</b></div>)}</div><div className="assessment-two-col"><Breakdown title="By subject" rows={activeAttempt.result.subject_breakdown}/><Breakdown title="By topic" rows={activeAttempt.result.topic_breakdown}/><Breakdown title="By category" rows={activeAttempt.result.category_breakdown}/><Breakdown title="By difficulty" rows={activeAttempt.result.difficulty_breakdown}/></div><div className="assessment-card"><p className="eyebrow">PERSONAL FEEDBACK</p><h2>Strengths and next steps</h2><div className="assessment-two-col"><div><h3>Strong topics</h3>{activeAttempt.result.strengths?.length ? activeAttempt.result.strengths.map(item => <p className="assessment-feedback" key={item}><Check size={14}/>{item}</p>) : <p className="muted">No topic reached the strong-performance range yet.</p>}</div><div><h3>Review these topics</h3>{activeAttempt.result.weak_topics?.length ? activeAttempt.result.weak_topics.map(item => <p className="assessment-feedback weak" key={item}><AlertCircle size={14}/>{item}</p>) : <p className="muted">No topic was below the review threshold.</p>}</div></div>{activeAttempt.result.recommendations?.map((item, index) => <p className="assessment-recommendation" key={index}>{item}</p>)}{activeAttempt.result.difficulty_path?.length > 0 && <p className="assessment-help"><b>Difficulty path:</b> {activeAttempt.result.difficulty_path.join(' → ')}</p>}</div></>}
      <section className="assessment-card"><div className="assessment-card-head"><div><p className="eyebrow">QUESTION-BY-QUESTION REVIEW</p><h2>{activeAttempt.answers_released ? 'Answers and explanations' : 'Your submitted answers'}</h2></div></div>{!activeAttempt.answers_released && activeAttempt.status !== 'in_progress' && <p className="assessment-caveat">The answer key and explanations are hidden until the administrator releases them or the scheduled test closes.</p>}<div className="assessment-review-list">{activeAttempt.questions.map((question, index) => <article className="assessment-review-question" key={question.exam_question_id}><div className="assessment-exam-title"><b>Question {index + 1} · {question.prompt}</b>{question.is_correct != null && <span className={`badge ${question.is_correct ? 'green' : 'red'}`}>{question.is_correct ? 'Correct' : 'Review'}</span>}</div>{question.question_type === 'coding' ? <CodingReview question={question}/> : <p><b>Your answer:</b> {answerLabel(question, question.answer)}</p>}{activeAttempt.answers_released && <><p><b>Correct answer:</b> {answerLabel(question, question.correct_answer)}</p><p><b>Marks:</b> {question.marks_awarded ?? 0} / {question.marks}</p>{question.explanation && <p className="assessment-solution"><b>Solution</b>{question.explanation}</p>}{question.concept && <small>Concept: {question.concept}</small>}{question.grader_feedback && <p>{question.grader_feedback}</p>}</>}{user?.role === 'admin' && question.question_type === 'descriptive' && question.answer != null && <AdminGrade question={question} onSave={gradeDescriptive}/>}</article>)}</div></section>{activeAttempt.status !== 'in_progress' && Array.isArray(activeAttempt.monitoring?.events) && <section className="assessment-card"><MonitoringTimeline monitoring={activeAttempt.monitoring}/></section>}<div className="assessment-actions"><button className="assessment-button secondary" onClick={() => { setActiveAttempt(null); setSection(user?.role === 'admin' ? 'Results & analytics' : 'Completed tests') }}><ArrowLeft size={15}/>Back</button>{activeAttempt.status === 'in_progress' && <button className="assessment-button primary" onClick={() => { setSection('Taking test'); setCurrentQuestion(activeAttempt.adaptive ? Math.max(0, activeAttempt.questions.length - 1) : 0) }}>Continue attempt</button>}</div></section>}
  </section>
}

function Breakdown({ title, rows = [] }) {
  return <section className="assessment-card"><p className="eyebrow">PERFORMANCE BREAKDOWN</p><h2>{title}</h2>{rows?.length ? <div className="assessment-breakdown">{rows.map(row => <div key={row.name}><span>{row.name}<small>{row.correct} correct · {row.incorrect} incorrect · {row.unanswered} unanswered</small></span><b>{row.percentage}%</b><div className="assessment-progress"><i style={{ width: `${Math.max(0, Math.min(100, row.percentage))}%` }}/></div></div>)}</div> : <p className="muted">No scored questions in this group.</p>}</section>
}

function AdminAttemptResult({ attempt, onGrade, onRecheck }) {
  return <div className="assessment-review-list admin-attempt-detail"><h3>{attempt.student_name} · {attempt.score}/{attempt.max_marks} ({attempt.percentage}%)</h3><MonitoringTimeline monitoring={attempt.monitoring}/>{attempt.result?.difficulty_path?.length > 0 && <p className="assessment-help"><b>Difficulty path:</b> {attempt.result.difficulty_path.join(' → ')}</p>}{attempt.questions?.map((question, index) => <article className="assessment-review-question" key={question.exam_question_id}><b>Q{index + 1} · {question.prompt}</b>{question.question_type === 'coding' ? <CodingReview question={question} onRecheck={attempt.status !== 'in_progress' ? onRecheck : null}/> : <p><b>Submitted:</b> {answerLabel(question, question.answer)}</p>}<p><b>Correct:</b> {answerLabel(question, question.correct_answer)}</p><p><b>Explanation:</b> {question.explanation}</p><p>{question.marks_awarded}/{question.marks} marks</p>{['descriptive', 'coding'].includes(question.question_type) && question.answer != null && <AdminGrade question={question} onSave={onGrade}/>}</article>)}</div>
}

function AdminGrade({ question, onSave }) {
  const [marks, setMarks] = useState(question.marks_awarded ?? 0)
  const [feedback, setFeedback] = useState(question.grader_feedback || '')
  return <form className="assessment-grade-form" onSubmit={event => { event.preventDefault(); onSave(question, marks, feedback) }}>{(Array.isArray(question.rubric) ? question.rubric.length > 0 : Boolean(question.rubric)) && <b>Rubric: {Array.isArray(question.rubric) ? question.rubric.join(' · ') : question.rubric}</b>}{question.question_type === 'coding' && <small className="muted">Set marks by hand to override the test-case result.</small>}<label>Awarded marks<input type="number" min="0" max={question.marks} step="0.5" value={marks} onChange={e => setMarks(e.target.value)}/></label><label>Feedback<textarea rows="2" value={feedback} onChange={e => setFeedback(e.target.value)}/></label><button className="assessment-button primary">Save grade</button></form>
}
