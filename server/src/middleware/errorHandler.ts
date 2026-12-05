import { AppError } from '../shared/AppError.js';
import { isWriteConflict } from '../config/database.js';
import type { ErrorRequestHandler } from 'express';

// express.json() rejects a body it cannot use with an error that carries one of these types.
const BODY_ERRORS: Record<string, { status: number; message: string }> = {
  'entity.parse.failed': { status: 400, message: 'Request body is not valid JSON' },
  'entity.too.large': { status: 413, message: 'Request body is too large' },
};

function bodyErrorType(error: unknown): string {
  const type = typeof error === 'object' && error !== null ? (error as { type?: unknown }).type : undefined;
  return typeof type === 'string' ? type : '';
}

export const errorHandler: ErrorRequestHandler = (error: unknown, _req, res, _next) => {
  if (error instanceof AppError) {
    return res.status(error.statusCode).json({ message: error.message });
  }
  const bodyError = BODY_ERRORS[bodyErrorType(error)];
  if (bodyError) {
    return res.status(bodyError.status).json({ message: bodyError.message });
  }
  // A write conflict that outlasted the retries in withTransaction; the request can be repeated.
  if (isWriteConflict(error)) {
    return res.status(503).json({ message: 'The store is busy. Please try again.' });
  }
  console.error(error);
  return res.status(500).json({ message: 'Unexpected server error' });
};
