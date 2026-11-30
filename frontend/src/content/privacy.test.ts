/**
 * privacy.json is hand-edited and read by two renderers (the website's
 * /privacy page and the mobile app's privacy screen), neither of which
 * checks it: this does, so a typo fails here rather than showing up as a
 * blank or broken section.
 */

import {describe, expect, it} from "vitest";

import data from "./privacy.json";
import {fill, PRIVACY, shows, type Privacy, type PrivacyBlock} from "./privacy";

const KINDS = new Set(["p", "note", "h", "rows", "list"]);
const WHEN = new Set(["unregistered", "contact", "noContact"]);
const PLACEHOLDERS = new Set(["brand", "contact", "updated"]);

function blocks(): PrivacyBlock[] {
  return PRIVACY.sections.flatMap((section) => [...section.blocks]);
}

function strings(block: PrivacyBlock): string[] {
  if (block.kind === "rows") return block.rows.flat();
  if (block.kind === "list") return block.items.flatMap((item) => [item.lead, item.text]);
  if (block.kind === "h") return [block.text];
  return block.lead ? [block.lead, block.text] : [block.text];
}

describe("privacy.json", () => {
  it("has a date, a title, an introduction and the unfinished warning", () => {
    expect(PRIVACY.updated).toMatch(/^\d{1,2} [A-Z][a-z]+ \d{4}$/);
    expect(PRIVACY.title).toBeTruthy();
    expect(PRIVACY.intro).toBeTruthy();
    expect(PRIVACY.unfinished.title && PRIVACY.unfinished.body).toBeTruthy();
    expect(typeof PRIVACY.contact).toBe("string");
    expect(typeof PRIVACY.registered).toBe("boolean");
  });

  it("gives every section a unique id and a title", () => {
    const ids = PRIVACY.sections.map((section) => section.id);
    expect(new Set(ids).size).toBe(ids.length);
    for (const section of PRIVACY.sections) {
      expect(section.id).toMatch(/^[a-z]+(-[a-z]+)*$/);
      expect(section.title).toBeTruthy();
      expect(section.blocks.length).toBeGreaterThan(0);
    }
  });

  it("uses only the kinds of block the page and the app know how to draw", () => {
    const raw = (data as {sections: {blocks: Record<string, unknown>[]}[]}).sections.flatMap((section) => section.blocks);
    for (const block of raw) {
      expect(KINDS.has(String(block.kind))).toBe(true);
      if ("when" in block) expect(WHEN.has(String(block.when))).toBe(true);
    }
    for (const block of blocks()) {
      if (block.kind === "rows") {
        for (const row of block.rows) {
          expect(row).toHaveLength(2);
          expect(row[0] && row[1]).toBeTruthy();
        }
      }
      if (block.kind === "list") for (const item of block.items) expect(item.lead && item.text).toBeTruthy();
      if (block.kind === "p" || block.kind === "note" || block.kind === "h") expect(block.text).toBeTruthy();
    }
  });

  it("uses only placeholders that are filled in", () => {
    const all = [PRIVACY.intro, ...blocks().flatMap(strings)];
    const used = new Set(all.flatMap((line) => [...line.matchAll(/\{(\w+)\}/g)].map((match) => match[1])));
    for (const name of used) expect(PLACEHOLDERS.has(name)).toBe(true);
  });

  it("has a line for both with and without a contact address, and one for registration", () => {
    const when = blocks().flatMap((block) => ("when" in block && block.when ? [block.when] : []));
    expect(when.sort()).toEqual(["contact", "noContact", "unregistered"]);
  });

  it("has no duplicate rows in a table, so the page's keys stay unique", () => {
    for (const block of blocks()) {
      if (block.kind !== "rows") continue;
      const firsts = block.rows.map(([what]) => what);
      expect(new Set(firsts).size).toBe(firsts.length);
    }
  });
});

describe("which lines show", () => {
  const contactLine = blocks().find((block) => block.kind === "p" && block.when === "contact")!;
  const noContactLine = blocks().find((block) => block.kind === "note" && block.when === "noContact")!;
  const registrationLine = blocks().find((block) => block.kind === "note" && block.when === "unregistered")!;

  it("shows the missing-contact warning until an address is set, then the address", () => {
    const without: Privacy = {...PRIVACY, contact: ""};
    const withAddress: Privacy = {...PRIVACY, contact: "privacy@example.com"};
    expect(shows(noContactLine, without)).toBe(true);
    expect(shows(contactLine, without)).toBe(false);
    expect(shows(noContactLine, withAddress)).toBe(false);
    expect(shows(contactLine, withAddress)).toBe(true);
  });

  it("shows the registration note only until registration is done", () => {
    expect(shows(registrationLine, {...PRIVACY, registered: false})).toBe(true);
    expect(shows(registrationLine, {...PRIVACY, registered: true})).toBe(false);
  });

  it("always shows a line with no condition", () => {
    expect(blocks().filter((block) => !("when" in block) || !block.when).every((block) => shows(block))).toBe(true);
  });
});

describe("filling in a line", () => {
  it("puts in the values given and leaves any other placeholder alone", () => {
    expect(fill("Run by {brand}, updated {updated}.", {brand: "Fliiptech", updated: "1 May 2027"})).toBe(
      "Run by Fliiptech, updated 1 May 2027.",
    );
    expect(fill("Write to {contact}", {})).toBe("Write to {contact}");
  });
});
