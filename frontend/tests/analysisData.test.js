import test from 'node:test'
import assert from 'node:assert/strict'
import {
  assessmentOutcomes, attemptPercent, barFill, componentLabel, qualificationTone, scoreBands, sentenceCase, sharePercent,
} from '../src/analysisData.js'

test('ATS component keys and statuses read as plain words', () => {
  assert.equal(componentLabel('semantic_relevance'), 'JD relevance')
  assert.equal(componentLabel('optional'), 'Preferred skills')
  assert.equal(componentLabel('new_component'), 'New component')
  assert.equal(sentenceCase('NOT QUALIFIED'), 'Not qualified')
  assert.equal(sentenceCase('in_progress'), 'In progress')
  assert.equal(sentenceCase(null), '')
})

test('result badges use the same colours as the other recruiter pages', () => {
  assert.equal(qualificationTone('QUALIFIED'), 'green')
  assert.equal(qualificationTone('NOT QUALIFIED'), 'red')
  assert.equal(qualificationTone('Pending'), 'amber')
  assert.equal(qualificationTone(undefined), 'amber')
})

test('a bar is empty for zero, visible for a small value and never longer than its track', () => {
  assert.equal(barFill(0, 100), 0)
  assert.equal(barFill(null, 100), 0)
  assert.equal(barFill(0.5, 100), 2)
  assert.equal(barFill(73.7, 100), 73.7)
  assert.equal(barFill(140, 100), 100)
  assert.equal(barFill(5, 0), 0)
})

test('shares are whole percentages and undefined for an empty chart', () => {
  assert.equal(sharePercent(1, 3), 33)
  assert.equal(sharePercent(0, 3), 0)
  assert.equal(sharePercent(0, 0), null)
})

test('every score lands in exactly one band, including the edges and fractions', () => {
  const scores = [0, 20, 20.5, 40, 41, 60, 80, 80.1, 100]
  const bands = scoreBands(scores)
  assert.deepEqual(bands.map(band => band.label), ['0–20', '21–40', '41–60', '61–80', '81–100'])
  assert.deepEqual(bands.map(band => band.value), [2, 2, 2, 1, 2])
  assert.equal(bands.reduce((sum, band) => sum + band.value, 0), scores.length)
  assert.deepEqual(scoreBands([]).map(band => band.value), [0, 0, 0, 0, 0])
})

test('a test awaiting review is not counted as a fail, and an unfinished one is not counted at all', () => {
  const attempts = [
    { status: 'submitted', passed: true },
    { status: 'submitted', passed: false },
    { status: 'pending_review', passed: null },
    { status: 'in_progress', passed: null },
  ]
  assert.deepEqual(assessmentOutcomes(attempts), { passed: 1, failed: 1, awaiting: 1, noPassMark: 0 })
  assert.deepEqual(assessmentOutcomes([]), { passed: 0, failed: 0, awaiting: 0, noPassMark: 0 })
})

test('a finished test without a passing mark is neither a pass, a fail nor awaiting review', () => {
  assert.deepEqual(assessmentOutcomes([{ status: 'submitted', passed: null }]), { passed: 0, failed: 0, awaiting: 0, noPassMark: 1 })
})

test('a test shows no percentage until it is finished', () => {
  assert.equal(attemptPercent({ status: 'in_progress', percentage: 0 }), null)
  assert.equal(attemptPercent({ status: 'submitted', percentage: null }), null)
  assert.equal(attemptPercent({ status: 'submitted', percentage: 0 }), 0)
  assert.equal(attemptPercent({ status: 'submitted', percentage: 66.7 }), 67)
})
