/**
 * The privacy policy, typed: the words live in privacy.json beside this file.
 *
 * One copy for both: the website's /privacy page renders it, and the mobile
 * app copies it (mobile/scripts/sync-policy-text.mjs) for its own privacy
 * screen. Change the JSON, then run that script; the app's tests fail until
 * its copy matches.
 *
 * {brand}, {contact} and {updated} are filled in when shown.
 */

import data from "./privacy.json";

/** Shown only while the condition holds: no DPC registration yet, a contact address set, or none. */
export type When = "unregistered" | "contact" | "noContact";

export type PrivacyBlock =
  /** A paragraph, maybe opening with a few words in bold. */
  | {kind: "p"; text: string; lead?: string; when?: When}
  /** A paragraph set apart in a box; `warn` in the warning colours. */
  | {kind: "note"; text: string; lead?: string; when?: When; warn?: boolean}
  /** A small heading inside a section. */
  | {kind: "h"; text: string}
  /** A two-column table: what, and why. */
  | {kind: "rows"; rows: readonly (readonly [string, string])[]}
  /** A list of points, each opening in bold. */
  | {kind: "list"; items: readonly {lead: string; text: string}[]};

export type PrivacySection = {id: string; title: string; blocks: readonly PrivacyBlock[]};

export type Privacy = {
  /** "29 November 2026": the date at the top and in the last section. */
  updated: string;
  /** Where data requests go. Empty until a real, watched address is set. */
  contact: string;
  /** Whether registration with the Data Protection Commission is done. */
  registered: boolean;
  eyebrow: string;
  title: string;
  intro: string;
  /** The warning at the top while there is no contact address. */
  unfinished: {title: string; body: string};
  sections: readonly PrivacySection[];
};

export const PRIVACY = data as Privacy;

/** Whether a block shows, given the contact address and registration above. */
export function shows(block: PrivacyBlock, policy: Privacy = PRIVACY): boolean {
  if (block.kind !== "p" && block.kind !== "note") return true;
  if (block.when === "unregistered") return !policy.registered;
  if (block.when === "contact") return Boolean(policy.contact);
  if (block.when === "noContact") return !policy.contact;
  return true;
}

/** A policy line with its {placeholders} filled; one with no value stays as it is. */
export function fill(text: string, values: Record<string, string>): string {
  return text.replace(/\{(\w+)\}/g, (whole, key: string) => values[key] ?? whole);
}
