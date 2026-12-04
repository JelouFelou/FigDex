export type Origin = 'lego' | 'replica' | 'third_party';
export type Card = {
  figure_id: string; name: string; theme: string | null; origin: Origin; quantity: number; favorite: boolean; image_url: string | null; image_is_reference: boolean;
};
export type CollectionPage = { items: Card[]; total: number; page: number; page_size: number };
export type VariantCard = Card & {
  lego: number; replica: number; third_party: number; damaged: number; catalogued: boolean;
};
export type VariantPage = { items: VariantCard[]; total: number; page: number; page_size: number };
export type Statistics = { copies: number; variants: number; groups: number; duplicates: number };
export type Batch = { id: string; figure_id: string; origin: Origin; condition: 'new'|'used'|'damaged'; completeness: 'complete'|'incomplete'|null; quantity: number; notes: string|null; purchase_price_minor: number|null; version: number };

export class ApiError extends Error {
  constructor(public status: number, public code: string) { super(code); }
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api/v1/${path}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', 'X-FigDex-Request': '1', ...init?.headers },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new ApiError(response.status, body.code ?? 'request_failed');
  }
  return response.json();
}
