import { isForeignKeyViolation } from '../../config/database.js';
import { AppError } from '../../shared/AppError.js';
import { insertEvent } from './event.repository.js';
import { parseRecordEventDto, type EventRecordedDto } from './event.dto.js';

export async function recordEvent(input: unknown): Promise<EventRecordedDto> {
  try {
    await insertEvent(parseRecordEventDto(input));
  } catch (error) {
    // The product is an event's only foreign key.
    if (isForeignKeyViolation(error)) throw new AppError('productId: product does not exist', 400);
    throw error;
  }
  return { recorded: true };
}
