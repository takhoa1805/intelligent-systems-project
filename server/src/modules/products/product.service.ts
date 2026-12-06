import * as repository from './product.repository.js';
import { isForeignKeyViolation } from '../../config/database.js';
import { AppError } from '../../shared/AppError.js';
import { createUniqueSlug } from '../../shared/slug.js';
import {
  parseProductFilters,
  parseProductId,
  parseProductUpdateDto,
  parseProductWriteDto,
  type ProductDto,
  type ProductPageDto,
  type ProductQueryDto,
  type ProductWriteDto,
} from './product.dto.js';

export function listProducts(filters: ProductQueryDto): Promise<ProductPageDto> {
  return repository.findProducts(parseProductFilters(filters));
}

export function listAdminProducts(filters: ProductQueryDto): Promise<ProductPageDto> {
  return repository.findAdminProducts(parseProductFilters(filters));
}

export async function getProduct(id: unknown): Promise<ProductDto> {
  const productId = parseProductId(id);
  const product = await repository.findProductById(productId);
  if (!product) throw new AppError('Product not found', 404);
  return product;
}

function normalizeProduct(input: unknown): ProductWriteDto {
  return parseProductWriteDto(input);
}

/** The category is a product's only foreign key; an unknown categoryId violates it (Prisma P2003). */
async function rejectUnknownCategory<T>(write: Promise<T>): Promise<T> {
  try {
    return await write;
  } catch (error) {
    if (isForeignKeyViolation(error)) {
      throw new AppError('categoryId: category does not exist', 400);
    }
    throw error;
  }
}

export function createProduct(input: unknown): Promise<ProductDto> {
  const product = normalizeProduct(input);
  return rejectUnknownCategory(repository.insertProduct({ ...product, slug: createUniqueSlug(product.name) }));
}

export async function updateProduct(id: unknown, input: unknown): Promise<ProductDto> {
  const productId = parseProductId(id);
  const updated = await rejectUnknownCategory(repository.updateProduct(productId, parseProductUpdateDto(input)));
  if (!updated) throw new AppError('Product not found', 404);
  return updated;
}

export async function removeProduct(id: unknown): Promise<void> {
  const productId = parseProductId(id);
  const removed = await repository.deactivateProduct(productId);
  if (!removed) throw new AppError('Product not found', 404);
}
