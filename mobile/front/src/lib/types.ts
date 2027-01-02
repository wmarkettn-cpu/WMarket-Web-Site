export type Size = { size: string; product_id: string; available: boolean };

/** One model in a list, with all its sizes. */
export type Card = {
  id: string; ids: string[]; name: string; brand: string; category: string; price: number; old_price: number | null; stock: number;
  condition: string; gender: string; image: string; sizes: Size[]; sold_out: boolean;
};

export type Product = {
  id: string; name: string; name_ar?: string; brand: string; category: string; images: string[]; description?: string; description_ar?: string;
  details?: string; stock: number; options: string[]; condition: string; gender: string; price: number; old_price: number | null;
  promo_end: string | null; available: boolean;
};

export type Category = { slug: string; name: string; ar?: string; description?: string; image?: string; count: number; subcategories: string[] };
export type Facet = { key: string; label: string; options: { value: string; label: string; count: number }[] };
export type Filters = Record<string, string[]>;
export type CatalogPage = { items: Card[]; total: number; page: number; pages: number; facets: Facet[] };
export type ReviewItem = { id: string; author: string; rating: number; comment: string; created_at: string };
export type Home = {
  categories: Category[]; rows: { key: string; title: string; items: Card[] }[];
  reviews: { items: ReviewItem[]; stats: { count: number; average: number } | null };
};

export type Address = {
  id: string; label: string; full_name: string; phone: string; gouvernorat: string; delegation: string; locality: string; postal_code: string;
  address: string; locality_id: number | null; is_default: boolean;
};
export type Locality = { locality_id: number; locality: string; delegation: string };
export type Customer = {
  full_name: string; phone: string; city: string; delegation?: string; locality?: string; postal_code?: string; address?: string;
  locality_id?: number | null; note?: string;
};
export type Place = { address: string; gouvernorat: string; phone: string; hours: string };
export type Relay = Place & { id: string; name: string; fee: number; delegation?: string; locality?: string };
export type Places = { shop: Place | null; relays: Relay[] };

export type OrderItem = { product_id: string; name: string; brand: string; price: number; qty: number; option: string; image: string };
export type Order = {
  id: string; number: string; status: string; created_at: string; items: OrderItem[]; customer: Customer; subtotal: number; delivery_fee: number;
  total: number; loyalty_discount?: number; promo_discount?: number; admin_discount?: number; promo?: { code: string } | null;
  loyalty_points?: number; credit?: { number: string; amount: number } | null; credit_request?: string | null;
  pickup_point?: { type: string; name?: string; hours?: string; phone?: string } | null;
  delivery?: { carrier?: string; tracking_number?: string; tracking_url?: string; expected_date?: string | null; note?: string } | null;
  history: { status: string; at: string; by: string; action?: string }[];
};
export type MyReview = { order_id: string; rating: number; comment: string; status: string };

export type Tier = { id: string; points: number; value: number; affordable: boolean };
export type Loyalty = {
  balance: number; card_number: string; name: string; email: string; earned_total: number; used_total: number; pending_points: number;
  tiers: Tier[]; min_balance: number; can_redeem: boolean; points_per_dt: number; welcome_bonus: number;
  history: { id: string; at: string; label: string; points: number; order_number?: string }[];
};
export type Credit = {
  id: string; number: string; order_id: string | null; order_number: string | null; article?: string; status: string; amount: number; waived: number;
  paid: number; balance: number; mode: string; due_date: string | null; rows: { due: string; amount: number; status: string }[];
  late_amount: number; created_at: string; refusal?: string; split?: number | null;
};
export type Credits = { open: boolean; areas: string[]; splits: number[]; split_min: number; items: Credit[] };
export type Preorder = {
  id: string; number: string; kind: 'stock' | 'web'; status: string; created_at: string;
  items: { name: string; option?: string; qty: number; image?: string; price?: number }[];
  offer?: { id: string; total: number; delivery_fee?: number; eta?: string; message?: string } | null; order?: { number: string } | null;
};
export type Notice = {
  id: string; type: string; title: string; message: string; link: string; created_at: string; read_at: string | null; done_at: string | null; open: boolean;
};
export type Inbox = { items: Notice[]; unread: number };
export type Me = { email: string; name: string; phone: string; blocked: boolean; blocked_reason: string };
export type Wish = { product_id: string; name: string; image: string; available: boolean; in_stock: boolean; product: Product | null };
