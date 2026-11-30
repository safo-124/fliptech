/**
 * The website's marketplace terms, returns policy and certificate wording,
 * for the app's own screens of them (app/terms.tsx, app/returns.tsx,
 * app/certificate/[code].tsx).
 *
 * policy-text.json is a straight copy of those groups from the website's
 * frontend/messages/en.json, made by scripts/sync-policy-text.mjs;
 * policies.test.ts fails when the copy is out of date.
 */

import text from "./policy-text.json";

/** The website's BRAND (frontend/src/lib/brand.ts). */
export const BRAND = "Fliiptech";

export const TERMS = text.MarketTerms;
export const RETURNS = text.Returns;
export const CERTIFICATE = text.Certificate;

/** In the website's order: frontend/src/app/marketplace/terms/page.tsx. */
export const TERMS_SECTIONS = [
  "who",
  "buying",
  "deposits",
  "delivery",
  "problems",
  "refunds",
  "sellers",
  "banned",
  "fees",
  "privacy",
] as const;

/** In the website's order: frontend/src/app/returns/page.tsx. */
export const RETURNS_SECTIONS = ["held", "window", "how", "exceptions", "changeOfMind", "refunds", "afterRelease"] as const;

/**
 * A website text with its {placeholders} filled in: {brand} always, others
 * when given. One it has no value for is left as it is, so a gap shows.
 */
export function fill(template: string, values: Record<string, string> = {}): string {
  const all: Record<string, string> = { brand: BRAND, ...values };
  return template.replace(/\{(\w+)\}/g, (whole, key: string) => all[key] ?? whole);
}

/**
 * A website plural, such as "{count, plural, one {# lesson} other {# lessons}}",
 * for a number: the one or the other form with # as the number, then any
 * words after it. Anything else comes back as it is.
 */
export function plural(template: string, value: number): string {
  const match = /^\{\w+, plural, one \{([^{}]*)\} other \{([^{}]*)\}\}(.*)$/.exec(template);
  if (!match) return template;
  const [, one, other, rest] = match;
  return `${(value === 1 ? one : other).replace(/#/g, String(value))}${rest}`;
}

/**
 * A certificate's teaching time, as the website words it: hours to one
 * decimal from an hour up, whole minutes under it, nothing when unknown.
 */
export function teachingTime(seconds: number): string | null {
  const hours = seconds / 3600;
  if (!(hours > 0)) return null;
  if (hours >= 1) return plural(CERTIFICATE.hours, Math.round(hours * 10) / 10);
  return plural(CERTIFICATE.minutes, Math.max(1, Math.round(hours * 60)));
}
