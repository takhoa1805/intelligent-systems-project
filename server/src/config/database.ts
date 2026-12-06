import { Prisma, PrismaClient } from '@prisma/client';
import { env } from './env.js';

export const db = new PrismaClient({ datasourceUrl: env.databaseUrl });

const MAX_ATTEMPTS = 5;

/** PostgreSQL aborted the transaction because another one touched the same rows (Prisma P2034). */
export function isWriteConflict(error: unknown): boolean {
  return error instanceof Prisma.PrismaClientKnownRequestError && error.code === 'P2034';
}

/** A row referred to another row that does not exist (Prisma P2003). */
export function isForeignKeyViolation(error: unknown): boolean {
  return error instanceof Prisma.PrismaClientKnownRequestError && error.code === 'P2003';
}

/**
 * Runs `work` in a serializable transaction. When two transactions touch the same rows at
 * once, PostgreSQL lets one commit and aborts the other; the aborted one is run again from
 * the start, so `work` must read and write only through `client`.
 */
export async function withTransaction<T>(
  work: (client: Prisma.TransactionClient) => Promise<T>,
): Promise<T> {
  for (let attempt = 1; ; attempt += 1) {
    try {
      return await db.$transaction(work, { isolationLevel: 'Serializable' });
    } catch (error) {
      if (!isWriteConflict(error) || attempt === MAX_ATTEMPTS) throw error;
      // A short random pause keeps the retried transactions from colliding again.
      await new Promise((resolve) => setTimeout(resolve, Math.random() * 40 * attempt));
    }
  }
}
