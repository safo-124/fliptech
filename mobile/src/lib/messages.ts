/**
 * The rules behind Messages in the app (app/messages.tsx, the count on the
 * Me tab and the eyes on Home), the same as the website's floating messages
 * button (frontend lib/floating-messages.ts).
 *
 * A login can be up to three things in chat: a person buying or asking
 * (buying), a shop (selling) and a training workshop (teaching). See backend
 * marketplace/chat.py, UnreadView.
 */

import type { ChatSummary } from "./types";

export type Role = "buying" | "selling" | "teaching";
export type ChatRole = { role: Role; unread: number; waiting: number };

/** The tabs' order: what I buy, what I sell, what I teach. */
export const ROLE_ORDER: Role[] = ["buying", "selling", "teaching"];

export const ROLE_LABEL: Record<Role, string> = { buying: "Buying", selling: "Selling", teaching: "Teaching" };

export function inOrder(roles: ChatRole[]): ChatRole[] {
  return [...roles].sort((a, b) => ROLE_ORDER.indexOf(a.role) - ROLE_ORDER.indexOf(b.role));
}

/** Which tab opens: people waiting on a reply (the shop, then the workshop),
 * then buying with something unread, then the tab used last, then the first. */
export function firstTab(roles: ChatRole[], last: Role | null): Role | null {
  if (!roles.length) return null;
  const find = (role: Role) => roles.find((entry) => entry.role === role);
  for (const role of ["selling", "teaching"] as const) {
    if ((find(role)?.waiting ?? 0) > 0) return role;
  }
  if ((find("buying")?.unread ?? 0) > 0) return "buying";
  if (last && find(last)) return last;
  return inOrder(roles)[0].role;
}

/** This chat waits on you: unread news for a buyer; for a business, the
 * person wrote last and can still be answered. */
export function waitsOnYou(chat: ChatSummary, role: Role): boolean {
  if (role === "buying") return chat.unread > 0;
  return chat.last?.sender === "buyer" && !chat.closed && chat.can_write !== false;
}

/** One tab's chats: the shop's or the workshop's out of the inbox, or all of
 * a buyer's; those waiting on you first, then the newest. */
export function forTab(chats: ChatSummary[], role: Role): ChatSummary[] {
  const kind = role === "selling" ? "shop" : role === "teaching" ? "workshop" : null;
  const mine = kind ? chats.filter((chat) => chat.kind === kind) : chats;
  return [...mine].sort(
    (a, b) =>
      Number(waitsOnYou(b, role)) - Number(waitsOnYou(a, role)) ||
      (b.last_message_at ?? "").localeCompare(a.last_message_at ?? ""),
  );
}

/** What a chat is about, for its tag: the product or the course last
 * mentioned in it, if any. */
export function topicOf(chat: ChatSummary): string | null {
  return chat.last?.product?.name ?? chat.last?.course?.title ?? null;
}

export function totalUnread(roles: ChatRole[]): number {
  return roles.reduce((sum, role) => sum + role.unread, 0);
}

/** The filters above a list: everything, only unread, or (for a shop or a
 * workshop) only those waiting on a reply. */
export type ChatFilter = "all" | "unread" | "waiting";

export function filtersFor(role: Role): ChatFilter[] {
  return role === "buying" ? ["all", "unread"] : ["all", "waiting", "unread"];
}

export function applyFilter(chats: ChatSummary[], role: Role, filter: ChatFilter): ChatSummary[] {
  if (filter === "unread") return chats.filter((chat) => chat.unread > 0);
  if (filter === "waiting") return chats.filter((chat) => waitsOnYou(chat, role));
  return chats;
}

/** The last message was this side's: shown as "You: …". */
export function sentByYou(chat: ChatSummary, role: Role): boolean {
  return chat.last ? chat.last.sender === (role === "buying" ? "buyer" : "seller") : false;
}

/** The last message, as a one-line preview. */
export function previewOf(chat: ChatSummary): string {
  if (!chat.last) return "";
  if (chat.last.kind === "phone") return "Shared a phone number";
  return chat.last.body;
}

/** Up to two letters for an avatar: "Adenta Hairdressing" → "AH". */
export function initialsOf(name: string): string {
  const words = name.trim().split(/\s+/).filter((word) => /\p{L}|\p{N}/u.test(word));
  return words
    .slice(0, 2)
    .map((word) => (word.match(/[\p{L}\p{N}]/u)?.[0] ?? "").toUpperCase())
    .join("");
}

/** "Today" or "Earlier", for the list's two headings. */
export function dayGroup(iso: string | null | undefined, now = new Date()): "Today" | "Earlier" {
  if (!iso) return "Earlier";
  const date = new Date(iso);
  return date.toDateString() === now.toDateString() ? "Today" : "Earlier";
}

/** When, on the right of a row: a time today, a weekday this week, else a date. */
export function chatTime(iso: string | null | undefined, now = new Date()): string {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  if (date.toDateString() === now.toDateString()) {
    return `${String(date.getHours()).padStart(2, "0")}:${String(date.getMinutes()).padStart(2, "0")}`;
  }
  const days = (now.getTime() - date.getTime()) / 86_400_000;
  if (days < 6) return date.toLocaleDateString("en-GB", { weekday: "short" });
  const sameYear = date.getFullYear() === now.getFullYear();
  return date.toLocaleDateString("en-GB", { day: "numeric", month: "short", ...(sameYear ? {} : { year: "numeric" }) });
}

/** The product or course a chat is about, with the product's photo. */
export function topicTag(chat: ChatSummary): { label: string; photo: string | null; course: boolean } | null {
  const product = chat.last?.product;
  if (product) return { label: product.name, photo: product.photo, course: false };
  const course = chat.last?.course;
  if (course) return { label: course.fee ? `${course.title} · GH₵${course.fee}` : course.title, photo: null, course: true };
  return null;
}

/** Where a tap on a chat goes. */
export function chatHref(chat: ChatSummary, role: Role) {
  return role === "buying"
    ? ({ pathname: "/chats/[id]", params: { id: String(chat.id) } } as const)
    : ({ pathname: "/inbox/[id]", params: { id: String(chat.id) } } as const);
}
