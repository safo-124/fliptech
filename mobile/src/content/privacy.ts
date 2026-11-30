/**
 * The privacy policy, as the website shows it at /privacy.
 *
 * The words are the website's frontend/src/content/privacy.json, copied
 * into policy-text.json by scripts/sync-policy-text.mjs; policies.test.ts
 * fails when the copy is out of date. These types match the website's
 * (frontend/src/content/privacy.ts).
 *
 * {brand}, {contact} and {updated} are filled in when shown (policies.ts).
 */

import text from "./policy-text.json";

/** Shown only while the condition holds, as the website does. */
type When = "unregistered" | "contact" | "noContact";

export type PrivacyBlock =
  /** A paragraph, maybe opening with a few words in bold. */
  | { kind: "p"; text: string; lead?: string; when?: When }
  /** A paragraph set apart in a box; `warn` in the warning colours. */
  | { kind: "note"; text: string; lead?: string; when?: When; warn?: boolean }
  /** A small heading inside a section. */
  | { kind: "h"; text: string }
  /** The website's two-column tables: what, and why. */
  | { kind: "rows"; rows: readonly (readonly [string, string])[] }
  /** A list of points, each opening in bold. */
  | { kind: "list"; items: readonly { lead: string; text: string }[] };

export type PrivacySection = { id: string; title: string; blocks: readonly PrivacyBlock[] };

export type Privacy = {
  /** The date at the top and in the last section. */
  updated: string;
  /** Where data requests go: empty until a real, watched address is set. */
  contact: string;
  /** Whether registration with the Data Protection Commission is done. */
  registered: boolean;
  eyebrow: string;
  title: string;
  intro: string;
  /** The warning at the top while there is no contact address. */
  unfinished: { title: string; body: string };
  sections: readonly PrivacySection[];
};

export const PRIVACY = text.Privacy as Privacy;

/** Whether a block shows, given what the website currently says. */
export function shows(block: PrivacyBlock, policy: Privacy = PRIVACY): boolean {
  if (block.kind !== "p" && block.kind !== "note") return true;
  if (block.when === "unregistered") return !policy.registered;
  if (block.when === "contact") return Boolean(policy.contact);
  if (block.when === "noContact") return !policy.contact;
  return true;
}
