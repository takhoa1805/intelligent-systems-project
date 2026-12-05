import { db } from '../../config/database.js';
import { toProductDto } from '../../shared/mappers/product.mapper.js';
import type { RecommendationItemDto, RecommendationStrategy } from './recommendation.dto.js';

interface Candidate {
  id: number;
  score: number;
  source: string;
  reason: string;
}

export function findActiveModel() {
  return db.recModelVersion.findFirst({ where: { isActive: true } });
}

export function findProductCategory(productId: number) {
  return db.product.findUnique({ where: { id: productId }, select: { categoryId: true } });
}

/** Precomputed list of the active model for one anchor product. */
export async function findModelCandidates(
  modelVersionId: number,
  strategy: RecommendationStrategy,
  productId: number,
): Promise<Candidate[]> {
  const rows = await db.recRecommendation.findMany({
    where: { modelVersionId, strategy, productId },
    orderBy: { rank: 'asc' },
  });
  return rows.map((row) => ({
    id: row.recommendedProductId, score: row.score, source: row.source, reason: row.reason,
  }));
}

/** Popular products of the training window; categoryId 0 is the global list. */
export async function findPopularCandidates(modelVersionId: number, categoryId: number): Promise<Candidate[]> {
  const rows = await db.recPopular.findMany({
    where: { modelVersionId, categoryId },
    orderBy: { rank: 'asc' },
  });
  return rows.map((row) => ({
    id: row.productId,
    score: 0,
    source: 'popular',
    reason: `Popular product (${row.nBaskets} orders)`,
  }));
}

/** Loads candidate products in order, skipping the anchor, duplicates and inactive products. */
export async function hydrateCandidates(
  candidates: Candidate[],
  excludeId: number,
  limit: number,
): Promise<RecommendationItemDto[]> {
  // First occurrence wins, so a learned candidate keeps its score over a later fallback copy.
  const seen = new Set<number>([excludeId]);
  const unique = candidates.filter((c) => !seen.has(c.id) && seen.add(c.id));
  const products = await db.product.findMany({
    where: { id: { in: unique.map((c) => c.id) }, active: true },
    include: { category: true },
  });
  const byId = new Map(products.map((p) => [p.id, p]));
  return unique
    .filter((c) => byId.has(c.id))
    .slice(0, limit)
    .map((c) => ({ ...toProductDto(byId.get(c.id)!), score: c.score, source: c.source, reason: c.reason }));
}

export async function findPlaceholderRecommendations(
  productId: number,
  limit: number,
): Promise<RecommendationItemDto[]> {
  const source = productId
    ? await db.product.findFirst({ where: { id: productId, active: true }, select: { categoryId: true } })
    : null;
  const [categoryMatches, fallback] = await Promise.all([
    source ? db.product.findMany({
      where: { active: true, id: { not: productId }, categoryId: source.categoryId },
      include: { category: true },
      orderBy: [{ rating: 'desc' }, { id: 'asc' }],
      take: limit,
    }) : [],
    db.product.findMany({
      where: {
        active: true,
        ...(productId ? { id: { not: productId } } : {}),
        ...(source ? { categoryId: { not: source.categoryId } } : {}),
      },
      include: { category: true },
      orderBy: [{ featured: 'desc' }, { rating: 'desc' }, { id: 'asc' }],
      take: limit,
    }),
  ]);

  return [...categoryMatches, ...fallback].slice(0, limit)
    .map((product) => ({
      ...toProductDto(product),
      score: source && product.categoryId === source.categoryId
        ? 0.91
        : product.featured ? 0.78 : 0.62,
    }));
}
