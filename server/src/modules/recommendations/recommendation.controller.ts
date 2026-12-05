import { getActiveModel, getRecommendations } from './recommendation.service.js';
import type { Request, Response } from 'express';
import type { ActiveModelDto, RecommendationQueryDto, RecommendationResponseDto } from './recommendation.dto.js';

export async function list(
  req: Request<Record<string, never>, RecommendationResponseDto, unknown, RecommendationQueryDto>,
  res: Response<RecommendationResponseDto>,
): Promise<void> {
  res.json(await getRecommendations(req.query));
}

export async function activeModel(_req: Request, res: Response<ActiveModelDto>): Promise<void> {
  res.json(await getActiveModel());
}
