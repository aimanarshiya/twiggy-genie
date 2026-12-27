export const DIET_OPTIONS = ["veg", "jain", "egg", "nonveg"] as const;

export type DietPreference = (typeof DIET_OPTIONS)[number];

export interface UserProfile {
  diet: DietPreference | null;
  allergens: string[];
  city: string | null;
  budget: number | null;
}

export interface ProfileUpdateRequest {
  diet?: DietPreference | null;
  allergens?: string[];
  city?: string | null;
  budget?: number | null;
}

export interface AuthenticatedUser {
  user_id: string;
  subject: string;
  profile: UserProfile;
}

export interface BackendErrorDetail {
  code: string;
  message: string;
  details: Record<string, unknown>;
  request_id?: string | null;
}

export interface BackendErrorEnvelope {
  error: BackendErrorDetail;
}

export interface MoneyAmount {
  amount_paise: number;
  amount_inr: string;
  currency: "INR";
}

export interface PaginationMeta {
  page: number;
  page_size: number;
  total: number;
  total_pages: number;
  has_next: boolean;
  has_prev: boolean;
}

export type RestaurantSortOption =
  | "rating_desc"
  | "rating_asc"
  | "price_band_asc"
  | "price_band_desc"
  | "name_asc";

export interface RestaurantOut {
  id: string;
  name: string;
  city: string;
  cuisine: string;
  description: string | null;
  description_is_untrusted_data: boolean;
  prompt_injection_detected: boolean;
  prompt_injection_rules: string[];
  lat: number;
  lng: number;
  rating: number;
  open_hours: string;
  is_open: boolean;
  is_open_source: string;
  price_band: number;
}

export interface RestaurantSearchParams {
  city?: string;
  cuisine?: string;
  name?: string;
  min_rating?: number;
  max_rating?: number;
  price_band?: number;
  max_price_band?: number;
  is_open?: boolean;
  sort_by?: RestaurantSortOption;
  page?: number;
  page_size?: number;
}

export interface RestaurantSearchResponse {
  items: RestaurantOut[];
  pagination: PaginationMeta;
  data_disclaimer: string;
}

export type VegType = "veg" | "egg" | "nonveg";

export type AllergenDataStatus = "declared" | "none_listed_unverified" | "unknown";

export type MenuSortOption =
  | "rating_desc"
  | "price_asc"
  | "price_desc"
  | "prep_asc"
  | "name_asc";

export interface DishOut {
  id: string;
  restaurant_id: string;
  name: string;
  name_is_untrusted_data: boolean;
  prompt_injection_detected: boolean;
  veg_type: string;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  allergen_data_status: AllergenDataStatus;
  price_inr: number;
  price: MoneyAmount;
  prep_minutes: number;
  prep_minutes_note: string;
  rating: number;
  dietary_eligible: boolean | null;
  allergen_warnings: string[];
  restaurant_name?: string | null;
  restaurant_city?: string | null;
  restaurant_cuisine?: string | null;
  restaurant_is_open?: boolean | null;
}

export interface MenuQueryParams {
  veg_type?: VegType;
  vegetarian_only?: boolean;
  jain_friendly?: boolean;
  min_spice_level?: number;
  max_spice_level?: number;
  max_price?: number;
  exclude_allergens?: string[];
  strict_allergen_verification?: boolean;
  sort_by?: MenuSortOption;
  page?: number;
  page_size?: number;
}

export interface MenuResponse {
  restaurant_id: string;
  restaurant_name: string;
  restaurant_is_open: boolean;
  is_open_source: string;
  items: DishOut[];
  pagination: PaginationMeta;
  data_disclaimer: string;
}

export type CartStatus = "empty" | "active" | "checked_out" | "abandoned";

export interface AddToCartRequest {
  restaurant_id: string;
  dish_id: string;
  quantity?: number;
}

export interface UpdateCartItemRequest {
  quantity: number;
}

export interface CartItemOut {
  id: string;
  dish_id: string;
  dish_name: string;
  quantity: number;
  unit_price_snapshot: MoneyAmount;
  current_unit_price: MoneyAmount;
  price_changed: boolean;
  line_total: MoneyAmount;
  veg_type: string;
  jain_friendly: boolean;
  allergens: string[];
  allergen_data_status: AllergenDataStatus;
  warnings: string[];
}

export interface CartViewResponse {
  cart_id: string | null;
  status: CartStatus;
  version: number;
  restaurant_id: string | null;
  restaurant_name: string | null;
  restaurant_is_open: boolean | null;
  items: CartItemOut[];
  subtotal: MoneyAmount;
  warnings: string[];
  updated_at: string | null;
}

// ---------------------------------------------------------------------------
// Orders (mirrors backend/app/schemas/order.py)
// ---------------------------------------------------------------------------

export type BudgetStatus = "within_budget" | "exceeds_budget" | "no_budget_set";

export interface OrderLineSnapshot {
  dish_id: string;
  dish_name: string;
  quantity: number;
  unit_price: MoneyAmount;
  line_total: MoneyAmount;
  allergen_data_status: string;
  allergens: string[];
}

export interface OrderPreviewResponse {
  confirmation_id: string;
  preview_hash: string;
  cart_id: string;
  cart_version: number;
  restaurant_id: string;
  restaurant_name: string;
  delivery_address: DeliveryAddress | null;
  delivery_distance_km: number | null;
  delivery_distance_kind: "straight_line" | null;
  preparation_estimate_minutes: number | null;
  delivery_estimate_note: string;
  restaurant_is_open: boolean;
  items: OrderLineSnapshot[];
  subtotal: MoneyAmount;
  total: MoneyAmount;
  currency: "INR";
  dietary_check_passed: boolean;
  allergen_check_passed: boolean;
  budget_status: BudgetStatus;
  requires_explicit_confirmation: boolean;
  requires_reconfirmation_above_threshold: boolean;
  reconfirmation_threshold: MoneyAmount;
  warnings: string[];
  expires_at: string;
}

export interface PlaceOrderRequest {
  confirmation_id: string;
  preview_hash: string;
  explicit_confirmation: boolean;
  reconfirmed_above_threshold: boolean;
  idempotency_key: string;
}

export interface OrderItemOut {
  dish_id: string;
  dish_name_snapshot: string;
  quantity: number;
  unit_price_snapshot: MoneyAmount;
  line_total: MoneyAmount;
}

export interface OrderEventOut {
  id: string;
  event_type: string;
  from_status: string | null;
  to_status: string | null;
  reason: string | null;
  source: string | null;
  created_at: string;
}

export interface OrderOut {
  id: string;
  cart_id: string;
  restaurant_id: string;
  restaurant_name: string | null;
  confirmation_id: string;
  status: "placed" | "accepted" | "preparing" | "out_for_delivery" | "delivered" | "cancelled";
  subtotal: MoneyAmount;
  total: MoneyAmount;
  currency: "INR";
  is_simulated_status: boolean;
  tracking_note: string;
  delivery_address: DeliveryAddress | null;
  delivery_distance_km: number | null;
  delivery_distance_kind: "straight_line" | null;
  preparation_estimate_minutes: number | null;
  delivery_estimate_note: string;
  cancellation_reason: string | null;
  cancelled_at: string | null;
  items: OrderItemOut[];
  events: OrderEventOut[];
  created_at: string;
  updated_at: string;
}

export interface DeliveryAddress {
  id: string;
  label: string;
  recipient_name: string;
  phone_number: string | null;
  house_details: string;
  street_locality: string;
  city: string;
  state: string;
  postal_code: string;
  country: string;
  latitude: number | null;
  longitude: number | null;
  is_default: boolean;
}

export type DeliveryAddressInput = Omit<DeliveryAddress, "id" | "is_default"> & { is_default?: boolean };


export interface CancelOrderRequest {
  reason: string;
}

// ---------------------------------------------------------------------------
// Genie AI Orchestrator & Persistence (mirrors backend/app/schemas/genie.py)
// ---------------------------------------------------------------------------

export type GenieToolExecutionStatus =
  | "ok"
  | "error"
  | "blocked"
  | "requires_confirmation"
  | "skipped_duplicate";

export type GeniePendingActionType =
  | "confirm_cart_replace"
  | "confirm_clear_cart"
  | "confirm_place_order"
  | "confirm_cancel_order";

export interface GenieChatRequest {
  message: string;
  conversation_id?: string | null;
  client_message_id?: string | null;
}

export interface GenieToolExecutionSummary {
  tool_name: string;
  status: GenieToolExecutionStatus;
  error_code: string | null;
  duration_ms: number | null;
  summary: string;
}

export interface GeniePendingAction {
  action_type: GeniePendingActionType;
  title: string;
  description: string;
  payload: Record<string, unknown>;
  requires_reconfirmation_above_threshold: boolean;
}

export interface GenieUsageMetadata {
  input_tokens: number | null;
  output_tokens: number | null;
  thought_tokens: number | null;
  tool_use_tokens: number | null;
  cached_tokens: number | null;
  total_tokens: number | null;
  estimated_cost_usd: number | null;
}

export interface GenieChatResponse {
  conversation_id: string | null;
  client_message_id: string | null;
  deduplicated: boolean;
  assistant_message: string;
  restaurants: RestaurantOut[];
  dishes: DishOut[];
  cart: CartViewResponse | null;
  order_preview: OrderPreviewResponse | null;
  orders: OrderOut[];
  tool_calls: GenieToolExecutionSummary[];
  pending_actions: GeniePendingAction[];
  warnings: string[];
  prompt_injection_detected: boolean;
  usage: GenieUsageMetadata | null;
  model: string;
  data_disclaimer: string;
}

export interface GenieConversationSummary {
  id: string;
  title: string | null;
  status: "active" | "archived";
  message_count: number;
  last_message_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface GenieConversationListResponse {
  items: GenieConversationSummary[];
  pagination: PaginationMeta;
}

export interface GenieMessageCards {
  restaurants?: RestaurantOut[];
  dishes?: DishOut[];
  cart?: CartViewResponse | null;
  order_preview?: OrderPreviewResponse | null;
  orders?: OrderOut[];
}

export interface GenieMessageOut {
  id: string;
  conversation_id: string;
  seq: number;
  role: "user" | "assistant";
  content: string;
  client_message_id: string | null;
  in_reply_to_message_id: string | null;
  cards: GenieMessageCards | null;
  tool_calls: GenieToolExecutionSummary[];
  pending_actions: GeniePendingAction[];
  warnings: string[];
  prompt_injection_detected: boolean;
  model: string | null;
  usage: GenieUsageMetadata | null;
  created_at: string;
}

export interface GenieConversationDetailResponse {
  conversation: GenieConversationSummary;
  messages: GenieMessageOut[];
}
