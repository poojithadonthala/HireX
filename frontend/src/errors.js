// What HireX says when something goes wrong, in one place. ErrorPage.jsx draws these; App.jsx decides when.
// `code` is the big number on the page. Problems that are not HTTP errors have none and show the HireX orbs instead.

export const ERROR_PAGES = {
  'not-found': {
    code: '404', tab: 'Page not found',
    title: 'Oops! Page Not Found',
    text: "The page you're looking for doesn't exist, has been moved, or the URL may be incorrect.",
  },
  missing: {
    code: '404', tab: 'Not found',
    title: "We couldn't find that record",
    text: 'It may have been removed, or the link may be incorrect.',
  },
  forbidden: {
    code: '403', tab: 'No access',
    title: "You don't have access to this page",
    text: "Your account doesn't have permission to open it. If you need access, contact your placement team.",
  },
  account: {
    code: '403', tab: 'Account unavailable',
    title: "This account can't be used right now",
    text: 'Contact your placement team to have it checked.',
  },
  'bad-request': {
    code: '400', tab: 'Invalid link',
    title: "That link doesn't look right",
    text: "It contains something HireX can't read. Check the address, or go back and open the page again.",
  },
  timeout: {
    code: '408', tab: 'Taking too long',
    title: 'This is taking too long',
    text: "The server didn't answer in time. Your connection may be slow, so try again in a moment.",
  },
  'rate-limited': {
    code: '429', tab: 'Too many requests',
    title: 'Too many requests',
    text: 'HireX received a lot of requests from you in a short time. Wait a little, then try again.',
  },
  server: {
    code: '500', tab: 'Something went wrong',
    title: 'Something went wrong on our side',
    text: "You didn't do anything wrong. Try again in a moment, and tell your placement team if it keeps happening.",
  },
  'bad-gateway': {
    code: '502', tab: 'Server problem',
    title: "HireX's server sent a bad reply",
    text: 'It may be restarting. Try again in a moment.',
  },
  unavailable: {
    code: '503', tab: 'Temporarily unavailable',
    title: 'HireX is temporarily unavailable',
    text: 'The service is busy or restarting. Try again in a few minutes.',
  },
  network: {
    tab: 'No connection',
    title: "We can't reach HireX",
    text: 'Check your internet connection, then try again. This page also retries by itself.',
  },
  offline: {
    tab: 'Offline',
    title: "You're offline",
    text: 'Reconnect to the internet and this page will load by itself.',
  },
  maintenance: {
    tab: 'Maintenance',
    title: "We'll be right back",
    text: 'HireX is down for planned maintenance. This page opens again by itself when the work is finished.',
  },
  crash: {
    tab: 'Something went wrong',
    title: 'This page hit a problem',
    text: 'Something unexpected stopped it from loading. Anything you already saved is still there.',
  },
}

const KIND_BY_STATUS = {
  400: 'bad-request', 403: 'forbidden', 404: 'missing', 408: 'timeout', 410: 'missing', 422: 'bad-request',
  429: 'rate-limited', 502: 'bad-gateway', 503: 'unavailable', 504: 'timeout',
}

/** Which page describes an error thrown by apiFetch or readJson. */
export function errorKind(error, online = true) {
  if (error?.unreachable && !online) return 'offline'
  if (KIND_BY_STATUS[error?.status]) return KIND_BY_STATUS[error.status]
  return error?.unreachable ? 'network' : 'server'
}

/** True when asking again could help: no answer, a slow or busy server, or a server error. A wrong or private address stays so. */
export function canRetry(error) {
  const status = error?.status
  return !status || status === 408 || status === 429 || status >= 500
}

const GOOGLE_ERRORS = {
  400: 'Google sign-in was cancelled or took too long. Please try again.',
  401: 'Google could not confirm your sign-in. Please try again.',
  403: 'That Google account does not match a verified HireX account. Create and verify an account with the same email first, or sign in with your password.',
  409: 'This HireX account is already linked to a different Google account.',
}

/** The message for the status the server puts in #google_error=… when Google sign-in fails. */
export const googleErrorText = status => GOOGLE_ERRORS[status] || 'Google sign-in is not available right now. Please sign in with your email and password.'
