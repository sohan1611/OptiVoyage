import {
  demoRoleHeader,
  expireAccessToken,
  requireSignIn,
  useIdentity,
} from './identity';

const WAKE_AFTER_MS = 4_000;
const REQUEST_TIMEOUT_MS = 65_000;
const MAX_GET_ATTEMPTS = 4;

const listeners = new Set<() => void>();
let slowRequests = 0;
function changeSlowRequests(delta: number) {
  slowRequests += delta;
  listeners.forEach((notify) => notify());
}

export function subscribeToSlowRequests(notify: () => void) {
  listeners.add(notify);
  return () => {
    listeners.delete(notify);
  };
}

export const hasSlowRequests = () => slowRequests > 0;

function backoff(ms: number, signal: AbortSignal) {
  return new Promise<void>((resolve, reject) => {
    signal.throwIfAborted();
    const abort = () => {
      clearTimeout(timer);
      reject(new DOMException('The request was aborted.', 'AbortError'));
    };
    const timer = setTimeout(() => {
      signal.removeEventListener('abort', abort);
      resolve();
    }, ms);
    signal.addEventListener('abort', abort, { once: true });
  });
}

function hasReason(problem: unknown) {
  return (
    typeof problem === 'object' &&
    problem !== null &&
    'detail' in problem &&
    typeof problem.detail === 'string' &&
    problem.detail.trim().length > 0
  );
}

async function shouldRetry(response: Response) {
  if (
    response.status === 503 &&
    response.headers.get('content-type')?.includes('json')
  ) {
    const problem: unknown = await response
      .clone()
      .json()
      .catch(() => null);
    if (hasReason(problem)) return false;
  }
  return [502, 503, 504].includes(response.status);
}

async function wrongCurrentPassword(response: Response) {
  const problem: unknown = await response
    .clone()
    .json()
    .catch(() => null);
  return (
    typeof problem === 'object' &&
    problem !== null &&
    'detail' in problem &&
    problem.detail === 'Current password is incorrect.'
  );
}

/** Bounds a request including backoff, retrying transient failures for GET only. */
export async function requestWithRecovery(request: Request): Promise<Response> {
  expireAccessToken();
  const { token, mode, demoRole, revision, session } = useIdentity.getState();
  const path = new URL(request.url).pathname;
  const credentials =
    request.method === 'POST' &&
    ['/auth/login', '/auth/register', '/auth/google'].some((route) =>
      path.endsWith(route),
    );
  if (credentials) request.headers.delete('Authorization');
  else if (token) request.headers.set('Authorization', 'Bearer ' + token);
  else if (mode !== 'token') request.headers.set(demoRoleHeader, demoRole);
  const deadline = new AbortController();
  const signal = AbortSignal.any([request.signal, deadline.signal]);
  const timeout = setTimeout(() => deadline.abort(), REQUEST_TIMEOUT_MS);
  let slow = false;
  const notice = setTimeout(() => {
    slow = true;
    changeSlowRequests(1);
  }, WAKE_AFTER_MS);
  const attempts = request.method === 'GET' ? MAX_GET_ATTEMPTS : 1;
  try {
    for (let attempt = 1; ; attempt++) {
      try {
        const response = await globalThis.fetch(
          new Request(attempts > 1 ? request.clone() : request, { signal }),
        );
        if (attempt >= attempts || !(await shouldRetry(response))) {
          // Read the body under the same deadline, including responses that stall after headers.
          if (
            response.body &&
            !response.headers.get('content-type')?.includes('text/event-stream')
          )
            await response.clone().arrayBuffer();
          if (session !== useIdentity.getState().session)
            throw new DOMException('The account has changed.', 'AbortError');
          if (
            response.status === 401 &&
            !credentials &&
            !(
              path.endsWith('/auth/password') &&
              (await wrongCurrentPassword(response))
            )
          )
            requireSignIn(revision);
          return response;
        }
        void response.body?.cancel().catch(() => undefined);
      } catch (error) {
        if (
          signal.aborted ||
          attempt >= attempts ||
          !(error instanceof TypeError)
        )
          throw error;
      }
      await backoff(500 * 2 ** (attempt - 1), signal);
    }
  } catch (error) {
    if (deadline.signal.aborted)
      throw new Error('The demo server took too long to respond. Try again.');
    throw error;
  } finally {
    clearTimeout(timeout);
    clearTimeout(notice);
    if (slow) changeSlowRequests(-1);
  }
}
