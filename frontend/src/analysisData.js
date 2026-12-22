// Numbers behind the Candidate Evaluation & Analytics charts. Kept apart from the page so they can be tested on their own.

const COMPONENT_LABELS = {
  required: 'Required skills',
  optional: 'Preferred skills',
  semantic_relevance: 'JD relevance',
  experience: 'Experience',
  projects: 'Projects',
  certifications: 'Certifications',
  resume_quality: 'Resume quality',
  technical_expression: 'Technical expression',
}

/** 'required' → 'Required skills'; an unknown key is shown as plain words. */
export function componentLabel(key) {
  const name = String(key ?? '')
  if (COMPONENT_LABELS[name]) return COMPONENT_LABELS[name]
  return sentenceCase(name)
}

/** 'NOT QUALIFIED' or 'in_progress' → 'Not qualified', 'In progress'. */
export function sentenceCase(value) {
  const text = String(value ?? '').replaceAll('_', ' ').trim().toLowerCase()
  return text ? text[0].toUpperCase() + text.slice(1) : ''
}

/** Badge colour for an ATS result, the same rule the other recruiter pages use. */
export function qualificationTone(status) {
  if (status === 'QUALIFIED') return 'green'
  return status === 'NOT QUALIFIED' ? 'red' : 'amber'
}

/** The filled part of a bar in percent: 0 for nothing, and at least 2 so that a small value stays visible. */
export function barFill(value, max) {
  const number = Number(value) || 0
  if (number <= 0 || !(max > 0)) return 0
  return Math.max(2, Math.min(100, number / max * 100))
}

/** A part's share of the whole as a whole percentage, or null when there is no whole. */
export function sharePercent(value, total) {
  return total > 0 ? Math.round((Number(value) || 0) / total * 100) : null
}

/** How many scores fall in each fifth of the 0–100 scale. */
export function scoreBands(scores) {
  const bands = [['0–20', 20], ['21–40', 40], ['41–60', 60], ['61–80', 80], ['81–100', Infinity]]
  let floor = -Infinity
  return bands.map(([label, ceiling]) => {
    const value = scores.filter(score => score > floor && score <= ceiling).length
    floor = ceiling
    return { label, value }
  })
}

/** Finished tests by result. A test waiting for the recruiter's marks, or one without a passing mark, is neither a pass nor a fail. */
export function assessmentOutcomes(attempts) {
  const finished = attempts.filter(row => row.status === 'submitted' || row.status === 'pending_review')
  return {
    passed: finished.filter(row => row.passed === true).length,
    failed: finished.filter(row => row.passed === false).length,
    awaiting: finished.filter(row => row.passed == null && row.status === 'pending_review').length,
    noPassMark: finished.filter(row => row.passed == null && row.status === 'submitted').length,
  }
}

/** The percentage to show for a test: none while it is still being taken. */
export function attemptPercent(row) {
  return row.status === 'in_progress' || row.percentage == null ? null : Math.round(row.percentage)
}
