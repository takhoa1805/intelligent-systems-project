import { AppError } from '../shared/AppError.js';
import { isWriteConflict } from '../config/database.js';
import type { ErrorRequestHandler } from 'express';

// express.json() rejects a body it cannot use with an error that carries one of these types.
const BODY_ERRORS: Record<string, { status: number; message: string }> = {
  'entity.parse.failed': { status: 400, message: 'Request body is not valid JSON' },
  'entity.too.large': { status: 413, message: 'Request body is too large' },
};

// Express and its body parser refuse some requests before a route runs (a URL that cannot be
// decoded, an unsupported charset or encoding) and mark the error with the 4xx status to send.
const REFUSED_REQUESTS: Record<number, string> = {
  400: 'Malformed request',
  413: 'Request body is too large',
  415: 'Unsupported content type, charset or encoding',
};

function bodyErrorType(error: unknown): string {
  const type = typeof error === 'object' && error !== null ? (error as { type?: unknown }).type : undefined;
  return typeof type === 'string' ? type : '';
}

/** The 4xx status a library attached to its error, if any. */
function refusedStatus(error: unknown): number | null {
  if (typeof error !== 'object' || error === null) return null;
  const { status, statusCode } = error as { status?: unknown; statusCode?: unknown };
  const code = typeof status === 'number' ? status : statusCode;
  return typeof code === 'number' && Number.isInteger(code) && code >= 400 && code < 500 ? code : null;
}

export const errorHandler: ErrorRequestHandler = (error: unknown, _req, res, _next) => {
  if (error instanceof AppError) {
    return res.status(error.statusCode).json({ message: error.message });
  }
  const bodyError = BODY_ERRORS[bodyErrorType(error)];
  if (bodyError) {
    return res.status(bodyError.status).json({ message: bodyError.message });
  }
  const refused = refusedStatus(error);
  if (refused) {
    return res.status(refused).json({ message: REFUSED_REQUESTS[refused] ?? 'Request could not be processed' });
  }
  // A write conflict that outlasted the retries in withTransaction; the request can be repeated.
  if (isWriteConflict(error)) {
    return res.status(503).json({ message: 'The store is busy. Please try again.' });
  }
  console.error(error);
  return res.status(500).json({ message: 'Unexpected server error' });
};
