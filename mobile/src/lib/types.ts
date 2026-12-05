/**
 * The API's shapes the app reads. Copied from frontend/src/lib/types.ts,
 * trimmed to the fields used here; the backend is the same for both.
 */

export type Paginated<T> = { count: number; next: string | null; previous: string | null; results: T[] };

export type Trade = { name: string; slug: string; colour: string };

export type CourseCard = {
  id: number;
  /** The centre's name; `title` is the course's own. */
  name: string;
  title?: string;
  /** Which of the centre's online courses ("id" and "slug" are the centre's). */
  course_id?: number | null;
  /** Empty for the centre's first course; else /course/<area>/<centre>?course=<this>. */
  course_slug?: string;
  /** Its page on the website, /learn/... */
  path?: string;
  slug: string;
  area: string;
  area_slug: string;
  trade: Trade | null;
  lessons: number;
  total_seconds: number | null;
  poster: string | null;
  price: string | null;
  full_price?: string | null;
  level?: string;
  summary?: string;
  rating?: number | null;
  reviews?: number;
  /** Staff's own pick. */
  featured?: boolean;
  /** A paid boost is running: labelled "Sponsored" (backend courses/promotion.py). */
  sponsored?: boolean;
  /** The first lesson, free to anybody signed in, for "Watch free lesson". */
  free_lesson?: { id: number; seconds: number | null } | null;
};

export type ProductCard = {
  id: number;
  name: string;
  /** Can be bought online now: the seller can be paid on the site. */
  buy_online?: boolean;
  price: string | null;
  was_price: string | null;
  /** Buyer protection included in `price`, where the buyer pays it. */
  protection?: string | null;
  availability: "available" | "made_to_order" | "sold_out";
  trade: Trade | null;
  photo: string | null;
  seller: {
    id: number;
    business_name: string;
    area: string | null;
    /** The training listing, when the shop is also a workshop on the site. */
    workshop: { name: string; slug: string; area_slug: string } | null;
    verified?: boolean;
    rating?: { average: number; count: number } | null;
    student_discount?: number | null;
    /** The fixed delivery fee, or null when the seller does not deliver. */
    delivery_fee?: string | null;
    /** Made to order: the share paid up front, in percent. */
    deposit_percent?: number | null;
  };
  /** "used" for second-hand tools. */
  condition?: "new" | "used";
  /** "Only N left". */
  few_left?: number | null;
  sponsored: boolean;
};

export type ProviderCard = {
  id: number;
  name: string;
  slug: string;
  area: string;
  area_slug: string;
  region: string;
  lowest_fee: string | null;
  shortest_duration_weeks: number | null;
  next_intake: string | null;
  primary_photo: string | null;
  trade: Trade | null;
  lat: number;
  lng: number;
  /** Trainees' stars (backend providers/centre_reviews.py); average null with none. */
  rating?: { average: number | null; count: number };
};

export type TradeOption = {
  id: number;
  name: string;
  slug: string;
  colour: string;
  provider_count: number;
  category?: { name: string } | null;
};

/**
 * A group of trades, for browsing (backend catalog.models.TradeCategory),
 * with what is live in it: workshops, online courses, shop items.
 */
export type TradeCategory = {
  id: number;
  name: string;
  slug: string;
  description: string;
  /** See lib/categories.ts. */
  icon: string;
  provider_count: number;
  course_count: number;
  product_count: number;
  live: boolean;
  trades: { slug: string; name: string; colour: string; provider_count: number }[];
};

export type Intake = {
  id: number;
  start_date: string;
  places_offered: number | null;
  places_remaining: number | null;
  is_open: boolean;
};

export type Programme = {
  id: number;
  title: string;
  trade: string;
  trade_slug: string;
  trade_colour: string;
  fee: string;
  instalments_allowed: boolean;
  instalment_note: string;
  fee_includes_tools: boolean;
  fee_includes_materials: boolean;
  fee_includes_ppe: boolean;
  fee_includes_certificate: boolean;
  certificate_awarded: string;
  extra_costs: string | null;
  extra_costs_note: string;
  duration_weeks: number;
  hours_per_week: number | null;
  weekly_schedule: string;
  capacity: number | null;
  intakes: Intake[];
};

export type WorkshopDetail = ProviderCard & {
  address: string;
  owner_name: string;
  photos: { id: number; kind: string; image: string; caption: string; before: string | null }[];
  directions: string;
  entrance_photo: string | null;
  master: {
    name: string;
    portrait: string | null;
    years_in_trade: number | null;
    apprentices_trained: number | null;
    languages: string[];
  } | null;
  videos: { id: number }[];
  /** Every online course of the centre on show. */
  online_courses?: CourseCard[];
  programmes: Programme[];
  site_visit: { visited_on: string; outcome: "passed" | "passed_with_notes" | "failed" } | null;
  government_status: { registration_status: string; label: string };
  contact_phone: string;
};

export type EnquiryConfirmation = {
  reference_code: string;
  provider_name: string;
  /** The chat with the workshop the enquiry opened (/chats/<id>). */
  conversation_id?: number | null;
  /** Only when there is no chat (a switched-off account). */
  whatsapp_url: string | null;
  expect_reply_within_hours: number | null;
};

export type VideoSource = { quality: number; url: string; bytes: number | null };

/** A lesson of a course. A locked one, of a paid course not bought, has no sources. */
export type Lesson = {
  id: number;
  title: string;
  kind: "upload" | "youtube";
  youtube_id: string;
  duration_seconds: number | null;
  poster: string | null;
  sources: VideoSource[];
  stream?: string | null;
  locked?: boolean;
  section?: string;
  description?: string;
};

export type CourseDetail = {
  course: CourseCard;
  lessons: Lesson[];
  details: { summary: string; outcomes: string[]; tools: string[]; level: string; sale_ends_at: string | null };
  programmes: { id: number; title: string; trade: string; fee: string; duration_weeks: number }[];
};

export type LessonProgressRow = { position: number; furthest: number; completed: boolean };

/** A course certificate. See backend courses/learner.py, certificate_payload. */
export type Certificate = {
  code: string;
  trainee_name: string;
  course_name: string;
  area_name: string;
  trade_name: string;
  lessons: number;
  total_seconds: number;
  issued_at: string;
  is_revoked: boolean;
  path: string;
};

/** What anyone checking a certificate's code sees, with the course's site path. */
export type CertificateCheck = Certificate & { course_path: string };

/** What this signed-in phone may watch of a course. See backend courses/views.py. */
export type CourseAccess = {
  price: string | null;
  full_price: string | null;
  sale_ends_at: string | null;
  owned: boolean;
  signed_in: boolean;
  payments_enabled: boolean;
  sources: Record<string, VideoSource[]>;
  streams: Record<string, string>;
  /** By lesson id: a YouTube lesson's id, for a viewer allowed to watch it. */
  youtube?: Record<string, string>;
  progress: Record<string, LessonProgressRow>;
  certificate: Certificate | null;
};

export type MyCourse = {
  course: CourseCard;
  done: number;
  total: number;
  bought: boolean;
  last_watched: string | null;
  resume: { id: number; title: string; position: number; duration_seconds: number | null } | null;
  certificate: Certificate | null;
};

export type ProductOption = { id: number; label: string; price: string | null; available: boolean };

export type ProductDetail = ProductCard & {
  description: string;
  buy_online: boolean;
  photos: { id: number; image: string | null; caption: string; display_order: number }[];
  options: ProductOption[];
  /** Collect from the workshop, when the shop is a training workshop. */
  pickup: PickupPoint | null;
  /** Made to order: about how many days the maker needs, when they said. */
  make_days?: number | null;
};

export type PickupPoint = {
  name: string;
  address: string;
  directions: string;
  area: string;
  lat: number | null;
  lng: number | null;
  workshop_path: string;
};

export type BasketPrice = {
  lines: {
    product: number;
    product_name: string;
    option: number | null;
    option_label: string;
    unit_price: string;
    quantity: number;
    total: string;
  }[];
  subtotal: string;
  discount: string;
  code: string;
  delivery: string;
  delivery_fee: string | null;
  delivery_area: string;
  /** Buyer protection on top of the sellers' prices, paid with pay_now. */
  fee?: string;
  fee_percent?: number | null;
  total: string;
  protected: boolean;
  plan: "full" | "deposit" | "collect";
  deposit_percent: number | null;
  collect_deposit_percent?: number | null;
  pay_now: string;
  balance: string;
  /** The workshop's student price was applied. */
  student?: boolean;
};

export type Order = {
  reference: string;
  product_name: string;
  quantity: number;
  amount: string;
  /** Buyer protection paid on top of the seller's prices. */
  buyer_fee?: string;
  buyer_name: string;
  buyer_phone: string;
  fulfilment: "pickup" | "delivery";
  note: string;
  items: { product: number | null; product_name: string; option_label: string; unit_price: string; quantity: number }[];
  /** "direct": ordered through the site, paid to the maker directly. */
  plan: "full" | "deposit" | "collect" | "direct";
  deposit: string;
  balance: string;
  balance_status: string;
  delivery: string;
  discount: string;
  status: "pending" | "paid" | "failed" | "refunded";
  stage: string;
  protected: boolean;
  /** Report a problem before this, while the money is held after the
   * handover (fliiptech.com/returns). Null otherwise. */
  report_by?: string | null;
  seller_name: string;
  seller_phone: string | null;
  /** For "Message the seller". */
  seller_id?: number;
  created_at?: string;
  paid_at?: string | null;
  problem?: string;
  problem_reply?: string;
  pickup?: PickupPoint | null;
  ready_at?: string | null;
  delivered_at?: string | null;
  received_at?: string | null;
};

/** A shop that is also a training workshop. See backend TrainerShopsView. */
export type TrainerShop = {
  id: number;
  business_name: string;
  area: string;
  photo: string | null;
  product_count: number;
  workshop: { name: string; slug: string; area_slug: string };
};

/** A shop in the Shop tab's Shops view (GET /api/sellers/): trainers' first. */
export type ShopListItem = {
  id: number;
  business_name: string;
  area: string;
  photo: string | null;
  photos: string[];
  product_count: number;
  is_trainer: boolean;
  rating: { average: number; count: number } | null;
};

/** A shop in Home's slideshow (GET /api/sellers/hero/): one photo, three
 * items or more, trainers' shops first, taking turns each hour. */
export type HeroShop = {
  id: number;
  business_name: string;
  area: string;
  photo: string;
  product_count: number;
  is_trainer: boolean;
};

/** A shop page. See backend SellerDetailView. */
export type ShopDetail = {
  seller: {
    id: number;
    business_name: string;
    about: string;
    area: string;
    region: string;
    workshop: { name: string; slug: string; area_slug: string } | null;
    rating: { average: number; count: number } | null;
    verified: boolean;
    replies_fast: boolean;
    delivery_fee: string | null;
    delivery_area: string;
    student_discount: number | null;
    away_until: string | null;
    away_note: string;
  };
  products: ProductCard[];
  /** Where to collect: the workshop's address and how to find the gate. */
  pickup?: PickupPoint | null;
  on_plan: boolean;
  banner: string | null;
  reviews: { id: number; rating: number; comment: string; bought: boolean; product_name: string; buyer_name: string; created_at: string }[];
};

export type FollowState = { following: boolean; followers: number; signed_in: boolean };

/**
 * Chats between a person and a shop or a training workshop (backend
 * marketplace/chat.py). "buyer" is the person's side, a buyer or a trainee;
 * "seller" is the shop's or the workshop's.
 */
export type ChatMessage = {
  id: number;
  sender: "buyer" | "seller";
  /** "enquiry" carries a course card; "phone" is the sender sharing their own number. */
  kind?: "text" | "enquiry" | "phone";
  body: string;
  /** "outside_payment": talk of paying outside the site; shown with a
   * warning under it. Only in shop chats. */
  warning?: "outside_payment" | null;
  product: { id: number; name: string; price: string | null; photo: string | null } | null;
  course?: { reference: string; title: string; fee: string | null; starts: string | null } | null;
  created_at: string;
};

export type ChatReportReason = "scam" | "money" | "abuse" | "other";

export type ChatSummary = {
  id: number;
  kind?: "shop" | "workshop";
  with: { name: string; id: number | null };
  /** The shop or workshop in the chat, and its page on the site. */
  business?: { kind: "shop" | "workshop"; id: number; name: string; path: string };
  last: ChatMessage | null;
  unread: number;
  last_message_at: string;
  /** The person closed their account: the business keeps the chat to read. */
  closed?: boolean;
  /** This side blocked the other, and may unblock. */
  blocked_by_you?: boolean;
  /** False when either side blocked the other, or the person closed their account. */
  can_write?: boolean;
  /** False in a shop chat: neither side may share a number there. */
  can_share_number?: boolean;
};

/**
 * A paid order between the buyer and the shop, shown as a card in their chat
 * (backend marketplace/chat_orders.py). `can` is what this side may do now;
 * `yours` and `commission` are only sent to the seller.
 */
export type ChatOrder = {
  reference: string;
  product: string;
  product_id: number | null;
  quantity: number;
  photo: string | null;
  paid: string;
  fulfilment: "pickup" | "delivery";
  held: boolean;
  status: "handover" | "with_buyer" | "sending" | "paid" | "problem" | "failed" | "refunded";
  stage: string;
  paid_at: string | null;
  delivered_at: string | null;
  received_at: string | null;
  released_at: string | null;
  problem_at: string | null;
  release_on: string | null;
  to: { bank: string; last4: string } | null;
  can: { received: boolean; problem: boolean; handover: boolean };
  balance_due: boolean;
  /** Buyer protection the buyer paid on top of the seller's prices. */
  buyer_fee?: string;
  yours?: string;
  commission?: string;
};

export type ChatThread = ChatSummary & { messages: ChatMessage[]; orders?: ChatOrder[] };

export type SavedSearch = {
  id: number;
  label: string;
  params: Record<string, string>;
  path: string;
  created_at: string;
  last_told_at: string | null;
};

/** Learn and buy: a workshop's course and kit together. See backend bundles.py. */
export type Bundle = {
  id: number;
  title: string;
  blurb: string;
  percent_off: number;
  includes_course: boolean;
  course: { name: string; price: string | null; path: string; area_slug: string; slug: string } | null;
  items: { product: { id: number; name: string; price: string | null; photo: string | null }; quantity: number }[];
  seller: { id: number; business_name: string };
  full_price: string | null;
  price: string | null;
  saving: string | null;
  delivery_fee: string | null;
  buy_online: boolean;
  problem: string;
};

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
  totals: { paid_out: string; held: string; refunded: string };
  /** This month: sold on the site, commission, paid out, still to come. */
  month?: { sold: string; commission: string; paid_out: string; to_come: string };
  /** Where the money goes. */
  account?: { bank: string; last4: string } | null;
  level: "confirmed" | "payments" | "verified";
  takes_payments: boolean;
  /** Percent buyers pay on top of this shop's prices; null when they don't. */
  buyer_fee_percent?: number | null;
};

export type SellerProduct = {
  id: number;
  name: string;
  description: string;
  price: string | null;
  was_price: string | null;
  trade: number | null;
  /** The seller's own words when the trade is not listed. */
  trade_other?: string;
  availability: "available" | "made_to_order" | "sold_out";
  condition: "new" | "used";
  stock: number | null;
  make_days?: number | null;
  options: { id: number; label: string; price: string | null; available: boolean }[];
  status: "draft" | "published" | "suspended";
  visible: boolean;
  photos: { id: number; image: string | null }[];
};

/** What "Add an item" sends (backend marketplace/views.py OwnProductsView). */
export type QuickItemInput = {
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
  photos?: number[];
  options?: string[];
  publish?: boolean;
};

export type CreatedProduct = SellerProduct & {
  /** Asked to put it on sale but the shop cannot sell yet: saved as a draft. */
  not_published?: { detail: string; code: string };
};

/** Site search (backend search/views.py). */
export type SiteSearch = {
  q: string;
  understood: {
    trade: Trade | null;
    area: { slug: string; name: string; region: string } | null;
    words: string;
  };
  trades: (Trade & { provider_count: number })[];
  workshops: { count: number; results: ProviderCard[] };
  courses: { count: number; results: CourseCard[] };
  products: { count: number; results: ProductCard[] };
  shops: { count: number; results: { id: number; business_name: string; area: string }[] };
  nearby: ProviderCard[];
  trades_here: Trade[];
};

/** A region and its towns, for the "Where" picker (api.regions). */
export type Region = {
  id: number;
  name: string;
  slug: string;
  areas: { id: number; name: string; slug: string; provider_count: number }[];
};

/** A course someone could still join, soonest first (api.upcomingIntakes). */
export type UpcomingIntake = {
  start_date: string;
  places_remaining: number | null;
  course: string;
  trade: string;
  trade_colour: string;
  provider: string;
  area: string;
  area_slug: string;
  slug: string;
};

/** A trainee's review of a training centre (GET /api/providers/<id>/reviews/). */
export type CentreReview = {
  id: number;
  name: string;
  rating: number;
  praise: { key: string; label: string }[];
  body: string;
  via_fliiptech: boolean;
  reply: string;
  replied_at: string | null;
  created_at: string;
};

export type CentreReviewPage = {
  summary: {
    average: number | null;
    count: number;
    spread: Record<string, number>;
    praise: { key: string; label: string; count: number }[];
  };
  results: CentreReview[];
  next_offset: number | null;
  praise_options: { key: string; label: string }[];
  mine: CentreReview | null;
  may_review: boolean;
  reason: "" | "sign_in" | "own_centre" | "no_enquiry" | "too_soon";
  reason_text: string;
  ready_on: string | null;
};
