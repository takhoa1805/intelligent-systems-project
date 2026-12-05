import {
  findActiveModel,
  findModelCandidates,
  findPlaceholderRecommendations,
  findPopularCandidates,
  findProductCategory,
  hydrateCandidates,
} from './recommendation.repository.js';
import {
  parseRecommendationQuery,
  type ActiveModelDto,
  type RecommendationQueryDto,
  type RecommendationResponseDto,
} from './recommendation.dto.js';

export async function getRecommendations(query: RecommendationQueryDto): Promise<RecommendationResponseDto> {
  const { productId, limit, strategy } = parseRecommendationQuery(query);
  const model = await findActiveModel();

  if (!model) {
    return {
      model: 'hybrid-placeholder-v0',
      strategy: productId ? 'category-affinity-placeholder' : 'popular-placeholder',
      note: 'No model version is active; run the ML pipeline and activate a published version.',
      items: await findPlaceholderRecommendations(productId, limit),
    };
  }

  if (!productId) {
    return {
      model: model.version,
      strategy: 'popular',
      note: 'Most purchased products in the training window.',
      items: await hydrateCandidates(await findPopularCandidates(model.id, 0), 0, limit),
    };
  }

  // Precomputed list first. Products added after training (no list) or lists shortened by
  // deactivated products are topped up with popular products of the category, then overall.
  const [learned, anchor, popular] = await Promise.all([
    findModelCandidates(model.id, strategy, productId),
    findProductCategory(productId),
    findPopularCandidates(model.id, 0),
  ]);
  const categoryPopular = anchor ? await findPopularCandidates(model.id, anchor.categoryId) : [];
  const fallback = [...categoryPopular, ...popular];
  return {
    model: model.version,
    strategy,
    note: 'Association rules and word-embedding neighbours fused by weighted reciprocal rank, with popularity as fallback.',
    items: await hydrateCandidates([...learned, ...fallback], productId, limit),
  };
}

export async function getActiveModel(): Promise<ActiveModelDto> {
  const model = await findActiveModel();
  if (!model) return { active: null };
  const params = model.params as Record<string, unknown>;
  const metrics = model.metrics as Record<string, unknown>;
  return {
    active: {
      version: model.version,
      status: model.status,
      activated_at: model.activatedAt,
      dw_batch_id: model.dwBatchId,
      mlflow_run_id: model.mlflowRunId,
      hybrid: params.hybrid ?? null,
      dataset: model.dataset,
      evaluation: { basket: metrics.basket ?? null, review: metrics.review ?? null },
    },
  };
}
