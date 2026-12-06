import { z } from 'zod';
import { MAX_INT4, parseDto } from '../../shared/dto/validation.js';
import type { ProductDto } from '../products/product.dto.js';

export const RECOMMENDATION_STRATEGIES = ['hybrid', 'rules', 'similar'] as const;
export type RecommendationStrategy = typeof RECOMMENDATION_STRATEGIES[number];

export interface RecommendationQueryDto {
  productId?: string;
  limit?: string;
  strategy?: string;
}

export interface RecommendationItemDto extends ProductDto {
  score: number;
  /** rule | category | similar | popular for learned models; absent for the placeholder. */
  source?: string;
  reason?: string;
}

export interface RecommendationResponseDto {
  model: string;
  strategy: string;
  note: string;
  items: RecommendationItemDto[];
}

export interface ActiveModelDto {
  active: null | {
    version: string;
    status: string;
    activated_at: Date | null;
    dw_batch_id: number | null;
    mlflow_run_id: string | null;
    hybrid: unknown;
    dataset: unknown;
    evaluation: unknown;
  };
}

export function parseRecommendationQuery(query: RecommendationQueryDto): {
  productId: number;
  limit: number;
  strategy: RecommendationStrategy;
} {
  const schema = z.object({
    productId: z.coerce.number().int().nonnegative().max(MAX_INT4).optional(),
    limit: z.coerce.number().int().min(1).max(12).optional(),
    strategy: z.enum(RECOMMENDATION_STRATEGIES).optional(),
  });
  const parsed = parseDto(schema, query);
  return { productId: parsed.productId ?? 0, limit: parsed.limit ?? 4, strategy: parsed.strategy ?? 'hybrid' };
}
