/**
 * The website's addresses, as the app's own screens.
 *
 * Used for three things: a tapped notification (its link is a site path),
 * an https link to the site opened from WhatsApp or SMS (Android App Links,
 * see +native-intent.tsx), and anything else that hands the app a site path.
 * Anything the app has no screen for yet (joining as a trainer, the back
 * office) opens the website inside the app (the /web screen).
 */

const KNOWN_FIRST = new Set([
  "account",
  "app-return",
  "certificates",
  "dashboard",
  "enquiry",
  "inbox",
  "join",
  "language",
  "learn",
  "map",
  "marketplace",
  "privacy",
  "returns",
  "search",
  "sell",
  "trades",
  "trainee",
  "trainer",
  "training",
  "_next",
  "api",
  "back-office",
  "media",
]);

export function appPath(sitePath: string): string {
  let url: URL;
  try {
    url = new URL(sitePath, "https://site.invalid");
  } catch {
    return "/";
  }
  const parts = url.pathname.split("/").filter(Boolean);
  const query = url.searchParams;
  const [first, second, third, fourth] = parts;

  if (!parts.length) return "/";
  // The policies, a certificate and the language page: the app's own copies.
  if (first === "privacy") return "/privacy";
  if (first === "returns") return "/returns";
  if (first === "language") return "/language";
  if (first === "certificates" && second) return `/certificate/${encodeURIComponent(second)}`;
  // The business inbox: a shop's and a workshop's chats. The texts and
  // notices about a new message link here.
  if (first === "inbox") return second && /^\d+$/.test(second) ? `/inbox/${second}` : "/inbox";
  if (first === "account" && second === "chats" && third) return `/chats/${third}`;
  if (first === "account" && second === "chats") return "/chats";
  if (first === "account" && second === "orders") return "/orders";
  if (first === "sell") {
    const tab = query.get("tab");
    if (tab === "orders") return "/seller/orders";
    if (tab === "chats") return "/inbox";
    return "/seller";
  }
  if (first === "marketplace") {
    if (second === "terms") return "/terms";
    if (second === "order" && third) return `/order/${third}`;
    if (second === "seller" && third) return `/shop/${third}`;
    // The basket, and the old per-seller bag and checkout links to it.
    if (second === "basket" || second === "bag") return "/basket";
    if (second === "checkout" && third) return `/checkout?seller=${third}`;
    if (second === "saved") return "/saved";
    if (second && /^\d+$/.test(second)) return `/product/${second}`;
    const q = query.get("q");
    return q ? `/search?q=${encodeURIComponent(q)}` : "/shop";
  }
  if (first === "learn") {
    if (second === "mine") return "/my-courses";
    // A centre's other online courses: /learn/<area>/<centre>/<course>.
    if (second && third && fourth) return `/course/${second}/${third}?course=${encodeURIComponent(fourth)}`;
    if (second && third) return `/course/${second}/${third}`;
    return "/learn";
  }
  if (first === "training") {
    const keep = new URLSearchParams();
    for (const key of ["q", "trade", "area"]) {
      const value = query.get(key);
      if (value) keep.set(key, value);
    }
    const rest = keep.toString();
    return rest ? `/explore?${rest}` : "/explore";
  }
  if (first === "search") {
    const q = query.get("q");
    return q ? `/search?q=${encodeURIComponent(q)}` : "/search";
  }
  if (first === "map") return "/map";
  // /<area>/<workshop>: a workshop's page.
  if (parts.length === 2 && !KNOWN_FIRST.has(first)) {
    // "How was <centre>?": the review invitation opens the reviews screen.
    if (url.hash === "#reviews") return `/reviews/${first}/${second}`;
    return `/workshop/${first}/${second}`;
  }
  return `/web?path=${encodeURIComponent(`${url.pathname}${url.search}`)}`;
}
