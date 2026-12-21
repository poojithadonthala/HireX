// Page addresses (#/job-roles, #/students/12, …) so the browser's Back/Forward, refresh and bookmarks work.
// App.jsx keeps its own page state; these helpers only translate between a page key and the address bar.

const ROUTES = {
  admin: [
    ['Dashboard', 'overview'],
    ['Candidates', 'students'],
    ['Candidate Detail', 'students', 'id'],
    ['Job Roles', 'job-roles'],
    ['Available Jobs', 'job-roles'],
    ['My Applications', 'candidate-applications'],
    ['ATS Screening', 'ats-screening'],
    ['ATS Analysis', 'ats-analysis', 'id'],
    ['Assessments', 'assessments'],
    ['AI Interviews', 'interviews'],
    ['Final Analysis', 'evaluation'],
    ['Candidate Ranking', 'ranking'],
    ['Analytics', 'analytics'],
    ['Profile', 'profile'],
  ],
  student: [
    ['Dashboard', 'dashboard'],
    ['Resume', 'resume-screening'],
    ['Available Jobs', 'resume-screening'],
    ['My Applications', 'resume-screening'],
    ['Candidates', 'my-applications'], // students' application list (App.jsx shows it on the 'Candidates' page key)
    ['ATS Analysis', 'ats-analysis', 'id'],
    ['Tests & Assessments', 'assessments'],
    ['AI Interviews', 'interviews'],
    ['Final Analysis', 'my-results'],
    ['Profile', 'profile'],
  ],
}

const table = role => ROUTES[role === 'admin' ? 'admin' : 'student']

/** The address for a page, e.g. '#/students/12'; '' when the page has none or needs an id it was not given. */
export function routeFor(role, page, id = null) {
  const entry = table(role).find(([key]) => key === page)
  if (!entry) return ''
  const [, slug, needsId] = entry
  if (needsId) return id === null || id === undefined || id === '' ? '' : `#/${slug}/${encodeURIComponent(id)}`
  return `#/${slug}`
}

/** The page an address points to for this role: { page, id } or null when it is not a page this role can open. */
export function pageFromHash(role, hash) {
  const match = /^#\/([a-z-]+)(?:\/(\d+))?\/?$/.exec(String(hash || ''))
  if (!match) return null
  const [, slug, rawId] = match
  const id = rawId ? Number(rawId) : null
  const entry = table(role).find(([, entrySlug, needsId]) => entrySlug === slug && Boolean(needsId) === Boolean(id))
  return entry ? { page: entry[0], id } : null
}
