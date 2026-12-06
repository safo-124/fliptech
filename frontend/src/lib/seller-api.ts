/**
 * The seller's own side. Browser only.
 *
 * Same session-and-CSRF fetch as the trainer and trainee portals: a phone
 * sign-in creates a Django session cookie and every write echoes the CSRF
 * token.
 */

import {addRole} from "./account-api";
import {forgetAccountCopies} from "./bag";
import {announceSignedOut} from "./sign-in";
import {clearAllDrafts} from "./drafts";
import {getWhoami} from "./session-api";
import {trainerFetch as sessionFetch} from "./trainer-api";
import {API_URL, TrainerApiError, csrfToken} from "./trainer-fetch";
import type {MarketplaceOrder, PayoutBank} from "./types";

export {TrainerApiError as SellerApiError} from "./trainer-api";

export type SellerProfile = {
  phone: string;
  email: string | null;
  business_name: string;
  about: string;
  area: number | null;
  approval_status: "pending" | "confirmed" | "declined";
  approval_note: string;
  /** Everything true at once: confirmed, switched on, and the shop filled in. */
  may_sell: boolean;
  /** What is still missing on the seller's own side. Empty is not the same as
      may_sell: the form can be complete while confirmation is still pending. */
  ready_to_sell: ("business_name" | "area")[];
  /** Cedis added for delivery at checkout; null: no delivery through the site. */
  delivery_fee: string | null;
  delivery_area: string;
  deposit_percent: number | null;
  /** Percent off for the workshop's own trainees; only for a workshop's shop. */
  student_discount_percent: number | null;
  collect_deposit_percent: number | null;
  id_status: "none" | "submitted" | "checked" | "rejected";
  level: "confirmed" | "payments" | "verified";
  takes_payments: boolean;
  /** Percent buyers pay on top of this shop's prices; null when they don't. */
  buyer_fee_percent?: number | null;
  /** The training listing this shop is, when it is one. */
  workshop: {name: string; slug: string; area_slug: string; trade_id?: number | null} | null;
  away_until: string | null;
  away_note: string;
  verified_at: string | null;
};

export type SellerSession =
  | {authenticated: false; seller: null}
  | {authenticated: true; seller: SellerProfile};

export type SellerProduct = {
  id: number;
  name: string;
  slug: string;
  description: string;
  price: string | null;
  was_price: string | null;
  trade: number | null;
  /** The seller's own words when the trade is not listed ("Other"). */
  trade_other?: string;
  availability: "available" | "made_to_order" | "sold_out";
  condition: "new" | "used";
  stock: number | null;
  make_days?: number | null;
  options: {id: number; label: string; price: string | null; available: boolean}[];
  status: "draft" | "published" | "suspended";
  /** What would most help it sell; see backend OwnProductSerializer.get_tips. */
  tips: ("add_photo" | "more_photos" | "add_price" | "describe" | "trade")[];
  status_label: string;
  staff_note: string;
  /** Published is not the same as visible: a published product whose seller
      is not yet confirmed is nowhere to be seen, and the dashboard says so. */
  visible: boolean;
  photos: {id: number; image: string | null; caption: string; display_order: number}[];
  created_at: string;
  updated_at: string;
};

export type SellerEnquiry = {
  id: number;
  reference_code: string;
  product: number | null;
  product_name: string;
  /** Null when they asked in the chat: their number is theirs to share. */
  buyer_phone: string | null;
  buyer_name: string;
  message: string;
  /** Whether it reached the seller yet (a question in the chat always has). */
  told: boolean;
  /** WhatsApp, for a question from before the chat; null for one in it. */
  reply_url: string | null;
  /** The chat the question is in, at /inbox/<id>. */
  conversation_id: number | null;
  replied_at: string | null;
  created_at: string;
};

export function getSellerSession() {
  return sessionFetch<SellerSession>("/api/seller/session/me/");
}

/**
 * The seller session for someone who has come to start selling. Like the
 * trainer one: a visitor already signed in on the site becomes a seller on
 * the same login instead of being asked for their phone again.
 */
export async function getSellerSessionForJoining(): Promise<SellerSession> {
  const session = await getSellerSession();
  if (session.authenticated) return session;
  const who = await getWhoami().catch(() => null);
  if (!who?.customer) return session;
  try {
    await addRole("seller");
  } catch {
    return session;
  }
  return getSellerSession();
}

export function requestSellerCode(phone: string) {
  return sessionFetch<{challenge_id: string; expires_in_seconds: number}>(
    "/api/seller/auth/request-code/",
    {method: "POST", body: JSON.stringify({phone})},
  );
}

export function verifySellerCode(challengeId: string, phone: string, code: string) {
  return sessionFetch<SellerSession>("/api/seller/auth/verify-code/", {
    method: "POST",
    body: JSON.stringify({challenge_id: challengeId, phone, code}),
  });
}

/** Turn selling on for a trainer who is already signed in. No second code. */
export function startSelling() {
  return sessionFetch<SellerProfile>("/api/trainer/selling/", {method: "POST"});
}

export function signOutSeller() {
  clearAllDrafts();
  forgetAccountCopies();
  announceSignedOut();
  return sessionFetch<SellerSession>("/api/seller/logout/", {method: "POST"});
}

export function saveShop(
  patch: Partial<
    Pick<
      SellerProfile,
      | "business_name"
      | "about"
      | "area"
      | "delivery_fee"
      | "delivery_area"
      | "deposit_percent"
      | "student_discount_percent"
      | "collect_deposit_percent"
      | "away_until"
      | "away_note"
    >
  >,
) {
  return sessionFetch<SellerProfile>("/api/seller/account/", {
    method: "PATCH",
    body: JSON.stringify(patch),
  });
}

export function getSellerProducts() {
  return sessionFetch<{results: SellerProduct[]}>("/api/seller/products/");
}

export type ProductInput = {
  name: string;
  description?: string;
  price?: string | null;
  was_price?: string | null;
  trade?: number | null;
  trade_other?: string;
  availability?: SellerProduct["availability"];
  condition?: SellerProduct["condition"];
  stock?: number | null;
  make_days?: number | null;
};

/** What the quick "Add an item" form sends: the item, the photos already
 *  uploaded for it, sizes or colours, and whether to put it on sale. */
export type QuickItemInput = ProductInput & {
  photos?: number[];
  options?: string[];
  publish?: boolean;
};

export type CreatedProduct = SellerProduct & {
  /** Asked to put it on sale but the shop cannot sell yet: saved as a draft. */
  not_published?: {detail: string; code: string};
};

export function createProduct(body: QuickItemInput) {
  return sessionFetch<CreatedProduct>("/api/seller/products/", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export type PendingPhoto = {id: number; image: string | null};

/**
 * Upload a photo for an item not saved yet, reporting progress (0 to 1).
 * XMLHttpRequest rather than fetch: fetch cannot report upload progress.
 */
export function uploadPendingPhoto(file: File, onProgress?: (share: number) => void) {
  return new Promise<PendingPhoto>((resolve, reject) => {
    const body = new FormData();
    body.append("image", file);
    const request = new XMLHttpRequest();
    request.open("POST", `${API_URL}/api/seller/photos/`);
    request.withCredentials = true;
    request.setRequestHeader("Accept", "application/json");
    const token = csrfToken();
    if (token) request.setRequestHeader("X-CSRFToken", token);
    request.upload.onprogress = (event) => {
      if (event.lengthComputable && onProgress) onProgress(event.loaded / event.total);
    };
    request.onload = () => {
      let data: unknown = null;
      try {
        data = JSON.parse(request.responseText);
      } catch {
        // Not JSON: a proxy's error page.
      }
      if (request.status >= 200 && request.status < 300 && data) {
        resolve(data as PendingPhoto);
      } else {
        const detail = (data as {detail?: string} | null)?.detail;
        reject(new TrainerApiError(detail ?? "That photo did not upload.", request.status));
      }
    };
    request.onerror = () => reject(new TrainerApiError("No connection. Try again.", 0));
    request.send(body);
  });
}

export function removePendingPhoto(id: number) {
  return sessionFetch<void>(`/api/seller/photos/${id}/`, {method: "DELETE"});
}

export function updateProduct(id: number, body: Partial<ProductInput>) {
  return sessionFetch<SellerProduct>(`/api/seller/products/${id}/`, {
    method: "PATCH",
    body: JSON.stringify(body),
  });
}

export function deleteProduct(id: number) {
  return sessionFetch<void>(`/api/seller/products/${id}/`, {method: "DELETE"});
}

export function publishProduct(id: number) {
  return sessionFetch<SellerProduct>(`/api/seller/products/${id}/published/`, {method: "POST"});
}

export function withdrawProduct(id: number) {
  return sessionFetch<SellerProduct>(`/api/seller/products/${id}/published/`, {method: "DELETE"});
}

export function addProductPhoto(id: number, file: File) {
  const body = new FormData();
  body.append("image", file);
  // No Content-Type: the browser has to set the multipart boundary itself.
  return sessionFetch<{id: number; image: string | null}>(
    `/api/seller/products/${id}/photos/`,
    {method: "POST", body},
  );
}

export function removeProductPhoto(id: number, photoId: number) {
  return sessionFetch<void>(`/api/seller/products/${id}/photos/${photoId}/`, {method: "DELETE"});
}

export function getSellerEnquiries() {
  return sessionFetch<{results: SellerEnquiry[]}>("/api/seller/enquiries/");
}

// ---------------------------------------------------------------------------
// Numbers, boosts, the Shop plan, payouts and orders.
// See backend marketplace/selling_views.py.

export type SellerStats = {
  days: number;
  totals: {views: number; enquiries: number; sold: number};
  products: {
    id: number;
    name: string;
    status: SellerProduct["status"];
    views_7d: number;
    views_30d: number;
    enquiries_30d: number;
    sold_30d: number;
    boosted_until: string | null;
  }[];
};

export type BoostKind = "boost_week" | "boost_month";

export type SellerGrowth = {
  payments_enabled: boolean;
  /** Cedis, by what is bought. */
  prices: Record<BoostKind | "plan_month" | "lead" | "verification", string>;
  free_product_limit: number;
  published: number;
  plan: {running: boolean; ends_at: string | null; free_boost_available: boolean};
  /** Running boosts and those that ended in the last 30 days, with the views each brought. */
  boosts: {
    product: number | null;
    product_name: string;
    kind: BoostKind;
    starts_at?: string;
    ends_at: string;
    running?: boolean;
    views?: number;
  }[];
  banner: string | null;
  verification: {verified_at: string | null; requested: boolean};
};

export type SellerPayout = {
  payments_enabled: boolean;
  commission_percent: number;
  /** "buyer": the seller keeps their price; buyers pay the percentage on top. */
  fee_payer?: "seller" | "buyer";
  /** Buyer protection: paid by transfer once the buyer has it. */
  protected: boolean;
  release_days: number;
  payout: {
    ready: boolean;
    bank_code: string;
    bank_name: string;
    account_last4: string;
    account_name: string;
  };
};

export function getSellerStats() {
  return sessionFetch<SellerStats>("/api/seller/stats/");
}

export function getSellerGrowth() {
  return sessionFetch<SellerGrowth>("/api/seller/growth/");
}

/** Pay for a boost (returns Paystack's page), or use the plan's free week. */
export function boostProduct(product: number, choice: BoostKind | "plan_credit") {
  const body = choice === "plan_credit" ? {product, use_plan_credit: true} : {product, kind: choice};
  return sessionFetch<Partial<SellerGrowth> & {authorization_url?: string}>("/api/seller/boosts/", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function buyShopPlan() {
  return sessionFetch<{authorization_url: string; reference: string}>("/api/seller/plan/", {
    method: "POST",
  });
}

export function verifySellerPayment(reference: string) {
  return sessionFetch<SellerGrowth & {status: "pending" | "paid" | "failed"; kind: string}>(
    `/api/seller/payments/${encodeURIComponent(reference)}/verify/`,
    {method: "POST"},
  );
}

export function uploadShopBanner(file: File) {
  const body = new FormData();
  body.append("image", file);
  return sessionFetch<SellerGrowth>("/api/seller/banner/", {method: "PUT", body});
}

export function removeShopBanner() {
  return sessionFetch<SellerGrowth>("/api/seller/banner/", {method: "DELETE"});
}

export function getSellerPayout() {
  return sessionFetch<SellerPayout>("/api/seller/payout/");
}

export function getSellerPayoutBanks() {
  return sessionFetch<{banks: PayoutBank[]}>("/api/seller/payout/banks/");
}

export function saveSellerPayout(body: {bank_code: string; account_number: string; account_name: string}) {
  return sessionFetch<SellerPayout>("/api/seller/payout/", {method: "PUT", body: JSON.stringify(body)});
}

export function stopSellingOnline() {
  return sessionFetch<SellerPayout>("/api/seller/payout/", {method: "DELETE"});
}

export function getSellerOrders() {
  return sessionFetch<{results: MarketplaceOrder[]}>("/api/seller/orders/");
}

export function markOrderHandedOver(reference: string) {
  return sessionFetch<MarketplaceOrder>(`/api/seller/orders/${encodeURIComponent(reference)}/`, {
    method: "PATCH",
    body: JSON.stringify({stage: "delivered"}),
  });
}


export type ProductOptionInput = {label: string; price: string | null; available: boolean};

export function saveProductOptions(id: number, options: ProductOptionInput[]) {
  return sessionFetch<SellerProduct["options"]>(`/api/seller/products/${id}/options/`, {
    method: "PUT",
    body: JSON.stringify({options}),
  });
}

export function markEnquiryReplied(id: number) {
  return sessionFetch<{replied_at: string}>(`/api/seller/enquiries/${id}/replied/`, {method: "POST"});
}

export function payForVerification() {
  return sessionFetch<{authorization_url: string}>("/api/seller/verification/", {method: "POST"});
}

export type DiscountCode = {
  id: number;
  code: string;
  percent: number;
  ends_on: string | null;
  active: boolean;
  uses: number;
};

export function getDiscountCodes() {
  return sessionFetch<{results: DiscountCode[]}>("/api/seller/codes/");
}

export function createDiscountCode(body: {code: string; percent: number; ends_on: string | null}) {
  return sessionFetch<DiscountCode>("/api/seller/codes/", {method: "POST", body: JSON.stringify(body)});
}

export function setDiscountCodeActive(id: number, active: boolean) {
  return sessionFetch<DiscountCode>(`/api/seller/codes/${id}/`, {
    method: "PATCH",
    body: JSON.stringify({active}),
  });
}

export function deleteDiscountCode(id: number) {
  return sessionFetch<void>(`/api/seller/codes/${id}/`, {method: "DELETE"});
}

export type SellerQuote = {
  id: number;
  reference: string;
  trade: string;
  area: string | null;
  title: string;
  details: string;
  quantity: string;
  budget: string;
  needed_by: string | null;
  created_at: string;
  spots_left: number;
  unlocked: boolean;
  buyer_name: string | null;
  buyer_phone: string | null;
};

export function getSellerQuotes() {
  return sessionFetch<{
    lead_price: string;
    free_on_plan: boolean;
    payments_enabled: boolean;
    results: SellerQuote[];
  }>("/api/seller/quotes/");
}

/** Free on the Shop plan (returns the quote); otherwise Paystack's page. */
export function unlockQuote(id: number) {
  return sessionFetch<Partial<SellerQuote> & {authorization_url?: string}>(
    `/api/seller/quotes/${id}/unlock/`,
    {method: "POST"},
  );
}

export function copyProduct(id: number) {
  return sessionFetch<SellerProduct>(`/api/seller/products/${id}/copy/`, {method: "POST"});
}

export function markOrderReady(reference: string) {
  return sessionFetch<MarketplaceOrder>(`/api/seller/orders/${encodeURIComponent(reference)}/`, {
    method: "PATCH",
    body: JSON.stringify({stage: "ready"}),
  });
}

export type Earnings = {
  month: string;
  totals: {orders: number; sales: string; fliiptech: string; yours: string};
  orders: {
    reference: string;
    paid_at: string;
    product: string;
    buyer: string;
    total: string;
    paid: string;
    fliiptech: string;
    yours: string;
    stage: string;
    payout: string;
  }[];
};

export function getEarnings(month: string) {
  return sessionFetch<Earnings>(`/api/seller/earnings/?month=${encodeURIComponent(month)}`);
}

export function getOwnBundles() {
  return sessionFetch<{results: import("./types").Bundle[]}>("/api/seller/bundles/");
}

export type BundleInput = {
  title?: string;
  blurb?: string;
  percent_off?: number;
  includes_course?: boolean;
  is_active?: boolean;
  items?: {product: number; quantity: number}[];
};

export function createBundle(body: BundleInput) {
  return sessionFetch<import("./types").Bundle>("/api/seller/bundles/", {method: "POST", body: JSON.stringify(body)});
}

export function updateBundle(id: number, body: BundleInput) {
  return sessionFetch<import("./types").Bundle>(`/api/seller/bundles/${id}/`, {
    method: "PATCH",
    body: JSON.stringify(body),
  });
}

export function deleteBundle(id: number) {
  return sessionFetch<void>(`/api/seller/bundles/${id}/`, {method: "DELETE"});
}

export type SellerIdState = {
  status: "none" | "submitted" | "checked" | "rejected";
  status_label: string;
  note: string;
  submitted_at: string | null;
  checked_at: string | null;
  required: boolean;
  level: "confirmed" | "payments" | "verified";
  takes_payments: boolean;
};

export function getSellerId() {
  return sessionFetch<SellerIdState>("/api/seller/id/");
}

export function sendSellerId(file: File) {
  const body = new FormData();
  body.append("document", file);
  return sessionFetch<SellerIdState>("/api/seller/id/", {method: "POST", body});
}

export type SellerPayouts = {
  results: {
    reference: string;
    product: string;
    paid_at: string;
    yours: string;
    state: "paid_out" | "held" | "refunded";
    stage: string;
    due: string | null;
    waiting_for: "" | "handover" | "buyer" | "problem";
    quantity?: number;
    /** What the buyer paid online for it, before Fliiptech's commission. */
    gross?: string;
    commission?: string;
    /** Buyer protection the buyer paid on top of the seller's price. */
    buyer_fee?: string;
    /** Exactly where its money is. */
    status?: "held" | "handover" | "problem" | "sending" | "paid" | "failed" | "refunded";
    /** "account": the seller's payout account is the problem. */
    fix?: "" | "account";
    released_at?: string | null;
  }[];
  totals: {paid_out: string; held: string; refunded: string};
  /** This month: sold on the site, commission, paid out, still to come. */
  month?: {sold: string; commission: string; paid_out: string; to_come: string};
  /** Where the money goes. */
  account?: {bank: string; last4: string} | null;
  level: "confirmed" | "payments" | "verified";
  takes_payments: boolean;
};

export function getSellerPayouts() {
  return sessionFetch<SellerPayouts>("/api/seller/payouts/");
}

export function replyToProblem(reference: string, reply: string) {
  return sessionFetch<unknown>(`/api/seller/orders/${encodeURIComponent(reference)}/reply/`, {
    method: "POST",
    body: JSON.stringify({reply}),
  });
}
