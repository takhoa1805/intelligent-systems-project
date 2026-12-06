import { z } from 'zod';
import { MAX_INT4, MAX_MONEY, parseDto } from '../../shared/dto/validation.js';

export interface ProductDto {
  id: number;
  category_id: number;
  name: string;
  slug: string;
  description: string;
  price: number;
  stock: number;
  image_url: string | null;
  accent: string;
  featured: boolean;
  active: boolean;
  rating: number;
  tags: string[];
  created_at: Date;
  updated_at: Date;
  category?: string;
  category_slug?: string;
}

export interface ProductWriteDto {
  name: string;
  description: string;
  price: number;
  stock: number;
  categoryId: number;
  tags: string[];
  accent: string;
  featured: boolean;
}

/** An update may leave `stock` out; the stored stock then stays as it is. */
export type ProductUpdateDto = Omit<ProductWriteDto, 'stock'> & { stock?: number | undefined };

export interface ProductCreateRecord extends ProductWriteDto {
  slug: string;
}

export interface ProductFilterDto {
  search: string;
  category: string;
  featured: boolean;
  page: number;
  pageSize: number;
  sort: 'featured' | 'low' | 'high' | 'rating';
}

export interface ProductPageDto {
  items: ProductDto[];
  total: number;
  page: number;
  pageSize: number;
  totalPages: number;
}

export interface ProductQueryDto {
  search?: string;
  category?: string;
  featured?: string;
  page?: string;
  pageSize?: string;
  sort?: string;
}

export interface IdParamsDto {
  id: string;
}

const productWriteSchema = z.object({
  name: z.string().trim().min(1).max(160),
  description: z.string().trim().min(1),
  price: z.coerce.number().positive().max(MAX_MONEY),
  stock: z.coerce.number().int().nonnegative().max(MAX_INT4),
  categoryId: z.coerce.number().int().positive().max(MAX_INT4),
  tags: z.array(z.string().trim().min(1)),
  accent: z.string().regex(/^#[0-9a-fA-F]{6}$/),
  featured: z.boolean(),
});

export function parseProductWriteDto(input: unknown): ProductWriteDto {
  return parseDto(productWriteSchema, input);
}

// Checkouts change stock while an edit form is open. A form that did not touch the stock
// field leaves it out, so saving the form cannot put back an older stock figure.
const productUpdateSchema = productWriteSchema.extend({ stock: productWriteSchema.shape.stock.optional() });

export function parseProductUpdateDto(input: unknown): ProductUpdateDto {
  return parseDto(productUpdateSchema, input);
}

export function parseProductId(value: unknown): number {
  return parseDto(z.coerce.number().int().positive().max(MAX_INT4), value);
}

const productFilterSchema = z.object({
  search: z.string().trim().max(200).default(''),
  category: z.string().trim().max(80).default(''),
  featured: z.enum(['true', 'false']).optional().transform((value) => value === 'true'),
  page: z.coerce.number().int().min(1).max(100000).default(1),
  pageSize: z.coerce.number().int().min(1).max(60).default(24),
  sort: z.enum(['featured', 'low', 'high', 'rating']).default('featured'),
});

export function parseProductFilters(query: ProductQueryDto): ProductFilterDto {
  return parseDto(productFilterSchema, query);
}
