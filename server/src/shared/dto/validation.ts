import { type ZodType, type ZodTypeDef } from 'zod';
import { AppError } from '../AppError.js';

/** Largest value of a PostgreSQL INTEGER column. A larger id cannot exist, and a larger
 *  number in a query makes the database driver fail, so requests are checked against it. */
export const MAX_INT4 = 2_147_483_647;
/** Largest value of a NUMERIC(12,2) money column. */
export const MAX_MONEY = 9_999_999_999.99;

export function parseDto<T>(schema: ZodType<T, ZodTypeDef, unknown>, value: unknown): T {
  const result = schema.safeParse(value);
  if (result.success) return result.data;

  const message = result.error.issues
    .map((issue) => `${issue.path.join('.') || 'request'}: ${issue.message}`)
    .join('; ');
  throw new AppError(message, 400);
}
