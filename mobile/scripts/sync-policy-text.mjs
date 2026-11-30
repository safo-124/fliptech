#!/usr/bin/env node
/**
 * Copies the website's policy wording into the app, so the app shows the
 * same words without opening the website:
 * - the marketplace terms, returns policy and certificate wording, from
 *   frontend/messages/en.json;
 * - the privacy policy, from frontend/src/content/privacy.json.
 *
 * Run it from mobile/ after any of those change:
 *
 *   node scripts/sync-policy-text.mjs
 *
 * src/content/policies.test.ts fails until you do, so the app cannot quietly
 * drift from the website.
 */

import { readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

/** The groups of website text the app shows. Keep in step with policies.test.ts. */
const GROUPS = ["MarketTerms", "Returns", "Certificate"];

const here = dirname(fileURLToPath(import.meta.url));
const frontend = join(here, "..", "..", "frontend");
const messagesFile = join(frontend, "messages", "en.json");
const privacyFile = join(frontend, "src", "content", "privacy.json");
const target = join(here, "..", "src", "content", "policy-text.json");

const messages = JSON.parse(readFileSync(messagesFile, "utf8"));
const copy = {};
for (const group of GROUPS) {
  if (!messages[group]) throw new Error(`${group} is missing from ${messagesFile}`);
  copy[group] = messages[group];
}
copy.Privacy = JSON.parse(readFileSync(privacyFile, "utf8"));

writeFileSync(target, `${JSON.stringify(copy, null, 2)}\n`);
console.log(`Copied ${[...GROUPS, "Privacy"].join(", ")} into ${target}`);
