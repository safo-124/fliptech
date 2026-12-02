import {
  applyFilter,
  chatTime,
  dayGroup,
  filtersFor,
  firstTab,
  forTab,
  initialsOf,
  inOrder,
  previewOf,
  sentByYou,
  topicOf,
  topicTag,
  totalUnread,
  type ChatRole,
} from "./messages";
import type { ChatSummary } from "./types";

const role = (name: ChatRole["role"], unread = 0, waiting = 0): ChatRole => ({ role: name, unread, waiting });

function chat(id: number, fields: Partial<ChatSummary> & { from?: "buyer" | "seller" } = {}): ChatSummary {
  const { from = "seller", ...rest } = fields;
  return {
    id,
    kind: "shop",
    with: { name: `Chat ${id}`, id: null },
    business: { kind: "shop", id: 1, name: "Shop", path: "/marketplace/seller/1" },
    last: { id, sender: from, kind: "text", body: "Hello", product: null, course: null, created_at: "2026-11-27T10:00:00Z" },
    unread: 0,
    can_write: true,
    last_message_at: `2026-11-2${id}T10:00:00Z`,
    ...rest,
  } as ChatSummary;
}

describe("firstTab", () => {
  it("opens where people wait on a reply, shop first, before a buyer's news", () => {
    expect(firstTab([role("buying", 3, 3), role("teaching", 1, 1)], null)).toBe("teaching");
    expect(firstTab([role("buying", 3, 3), role("selling", 0, 1), role("teaching", 0, 1)], null)).toBe("selling");
  });

  it("then buying with something unread, then the tab used last, then the first", () => {
    expect(firstTab([role("buying", 2), role("selling")], "selling")).toBe("buying");
    expect(firstTab([role("buying"), role("selling")], "selling")).toBe("selling");
    expect(firstTab([role("teaching"), role("buying")], null)).toBe("buying");
    expect(firstTab([], null)).toBeNull();
  });
});

describe("tabs", () => {
  it("lists roles as buying, selling, teaching and adds up the unread", () => {
    const roles = [role("teaching", 1), role("buying", 2), role("selling")];
    expect(inOrder(roles).map((entry) => entry.role)).toEqual(["buying", "selling", "teaching"]);
    expect(totalUnread(roles)).toBe(3);
  });

  it("splits the inbox into the shop's and the workshop's, those waiting on you first", () => {
    const chats = [
      chat(1, { from: "buyer" }),
      chat(2, { from: "seller" }),
      chat(3, { kind: "workshop", from: "buyer" }),
      chat(4, { from: "buyer", closed: true }),
    ];
    expect(forTab(chats, "selling").map((entry) => entry.id)).toEqual([1, 4, 2]);
    expect(forTab(chats, "teaching").map((entry) => entry.id)).toEqual([3]);
  });

  it("tags a chat with the product it is about", () => {
    const about = chat(1);
    about.last = { ...about.last!, product: { id: 5, name: "Woven basket", price: null, photo: null } } as ChatSummary["last"];
    expect(topicOf(about)).toBe("Woven basket");
    expect(topicOf(chat(2))).toBeNull();
  });
});

describe("the list's filters and rows", () => {
  it("offers Waiting only to a shop or a workshop, and filters by it", () => {
    expect(filtersFor("buying")).toEqual(["all", "unread"]);
    expect(filtersFor("selling")).toEqual(["all", "waiting", "unread"]);
    const asked = chat(1, { from: "buyer" });
    const answered = chat(2, { from: "seller", unread: 1 });
    expect(applyFilter([asked, answered], "selling", "waiting")).toEqual([asked]);
    expect(applyFilter([asked, answered], "selling", "unread")).toEqual([answered]);
    expect(applyFilter([asked, answered], "selling", "all")).toHaveLength(2);
  });

  it("says whose the last word was and what it said", () => {
    expect(sentByYou(chat(1, { from: "buyer" }), "buying")).toBe(true);
    expect(sentByYou(chat(1, { from: "buyer" }), "selling")).toBe(false);
    const shared = chat(3);
    shared.last = { ...shared.last!, kind: "phone", body: "0240000000" };
    expect(previewOf(shared)).toBe("Shared a phone number");
  });

  it("makes initials, a day heading and a time", () => {
    expect(initialsOf("Adenta Hairdressing Enterprise")).toBe("AH");
    expect(initialsOf("  kofi ")).toBe("K");
    const now = new Date(2026, 11, 2, 15, 0);
    expect(dayGroup(new Date(2026, 11, 2, 9, 5).toISOString(), now)).toBe("Today");
    expect(dayGroup(new Date(2026, 11, 1, 9, 5).toISOString(), now)).toBe("Earlier");
    expect(chatTime(new Date(2026, 11, 2, 9, 5).toISOString(), now)).toBe("09:05");
    expect(chatTime(new Date(2026, 10, 30, 9, 5).toISOString(), now)).toBe("Mon");
    expect(chatTime(new Date(2026, 9, 3, 9, 5).toISOString(), now)).toBe("3 Oct");
  });

  it("tags a chat with its product or course", () => {
    const about = chat(4);
    about.last = { ...about.last!, product: { id: 9, name: "Metal gate", price: "900", photo: "p.jpg" } };
    expect(topicTag(about)).toEqual({ label: "Metal gate", photo: "p.jpg", course: false });
    about.last = { ...about.last!, product: null, course: { reference: "r", title: "Braiding", fee: "600", starts: null } };
    expect(topicTag(about)).toEqual({ label: "Braiding · GH₵600", photo: null, course: true });
    expect(topicTag(chat(5))).toBeNull();
  });
});
