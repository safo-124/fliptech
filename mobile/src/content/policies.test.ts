/**
 * The app's policy screens say what the website says.
 *
 * Reads the website's own files (frontend/ beside mobile/ in this repository)
 * and fails when the app's copy differs: run `node scripts/sync-policy-text.mjs`
 * to copy them again. Skipped where the website's files are not there.
 */

import { existsSync, readFileSync } from "fs";
import { join } from "path";

import { CERTIFICATE, fill, plural, RETURNS, RETURNS_SECTIONS, teachingTime, TERMS, TERMS_SECTIONS } from "./policies";
import { PRIVACY, shows, type PrivacyBlock } from "./privacy";

const FRONTEND = join(__dirname, "..", "..", "..", "frontend");
const describeWithWebsite = existsSync(join(FRONTEND, "messages", "en.json")) ? describe : describe.skip;

function read(path: string) {
  return readFileSync(join(FRONTEND, path), "utf8");
}

function sectionsOf(page: string) {
  const list = /const SECTIONS = \[([^\]]*)\]/.exec(page);
  return list ? [...list[1].matchAll(/"(\w+)"/g)].map((match) => match[1]) : [];
}

function blocks(): PrivacyBlock[] {
  return PRIVACY.sections.flatMap((section) => [...section.blocks]);
}

describeWithWebsite("the app's policy text matches the website's (else run node scripts/sync-policy-text.mjs)", () => {
  it("has the website's terms, returns and certificate text", () => {
    const messages = JSON.parse(read("messages/en.json"));
    expect(TERMS).toEqual(messages.MarketTerms);
    expect(RETURNS).toEqual(messages.Returns);
    expect(CERTIFICATE).toEqual(messages.Certificate);
  });

  it("has the website's privacy policy", () => {
    expect(PRIVACY).toEqual(JSON.parse(read("src/content/privacy.json")));
  });

  it("shows the terms and returns sections the website shows, in its order", () => {
    expect(sectionsOf(read("src/app/marketplace/terms/page.tsx"))).toEqual([...TERMS_SECTIONS]);
    expect(sectionsOf(read("src/app/returns/page.tsx"))).toEqual([...RETURNS_SECTIONS]);
  });
});

describe("the privacy policy", () => {
  it("uses only the kinds of block the privacy screen can draw", () => {
    for (const block of blocks()) expect(["p", "note", "h", "rows", "list"]).toContain(block.kind);
  });

  it("has a title and a section to show", () => {
    expect(PRIVACY.title).toBeTruthy();
    expect(PRIVACY.sections.length).toBeGreaterThan(0);
  });
});

describe("filling in website text", () => {
  it("puts in the brand, and other values when given", () => {
    expect(fill("Sold on {brand}.")).toBe("Sold on Fliiptech.");
    expect(fill("Updated {updated}.", { updated: "16 September 2026" })).toBe("Updated 16 September 2026.");
  });

  it("leaves a placeholder it has no value for, and plural forms, alone", () => {
    expect(fill("Hello {name}")).toBe("Hello {name}");
    expect(fill(CERTIFICATE.lessons)).toBe(CERTIFICATE.lessons);
  });
});

describe("website plurals", () => {
  it("picks the form for the number and keeps the words after it", () => {
    expect(plural(CERTIFICATE.lessons, 1)).toBe("1 lesson");
    expect(plural(CERTIFICATE.lessons, 12)).toBe("12 lessons");
    expect(plural(CERTIFICATE.hours, 1)).toBe("1 hour of teaching");
    expect(plural(CERTIFICATE.hours, 2.5)).toBe("2.5 hours of teaching");
    expect(plural(CERTIFICATE.minutes, 40)).toBe("40 minutes of teaching");
  });

  it("gives back a text that is not a plural as it is", () => {
    expect(plural(CERTIFICATE.issued, 3)).toBe(CERTIFICATE.issued);
  });
});

describe("a certificate's teaching time", () => {
  it("is in hours to one decimal from an hour up, as on the website", () => {
    expect(teachingTime(3600)).toBe("1 hour of teaching");
    expect(teachingTime(5 * 3600 + 20 * 60)).toBe("5.3 hours of teaching");
  });

  it("is in whole minutes under an hour, never 0", () => {
    expect(teachingTime(45 * 60)).toBe("45 minutes of teaching");
    expect(teachingTime(10)).toBe("1 minute of teaching");
  });

  it("is left out when the length is not known", () => {
    expect(teachingTime(0)).toBeNull();
  });
});

describe("which privacy paragraphs show", () => {
  const unregistered = blocks().find((block) => block.kind === "note" && block.when === "unregistered")!;
  const noContact = blocks().find((block) => block.kind === "note" && block.when === "noContact")!;
  const contact = blocks().find((block) => block.kind === "p" && block.when === "contact")!;

  it("shows the registration note and the missing-contact warning while the website does", () => {
    expect(shows(unregistered)).toBe(!PRIVACY.registered);
    expect(shows(noContact)).toBe(!PRIVACY.contact);
    expect(shows(contact)).toBe(Boolean(PRIVACY.contact));
  });

  it("swaps the warning for the address once one is set", () => {
    const set = { ...PRIVACY, contact: "privacy@example.com" };
    expect(shows(noContact, set)).toBe(false);
    expect(shows(contact, set)).toBe(true);
  });
});
