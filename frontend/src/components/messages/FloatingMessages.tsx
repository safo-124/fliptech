"use client";

/**
 * The floating messages button: the Fliiptech mark in a round button at the
 * bottom right of every page, with a red count of unread messages, for
 * anybody signed in who has a chat, and always for a shop or a workshop
 * (customers write to them first).
 *
 * A tap opens a panel with a tab for each role this login has (rules in
 * lib/floating-messages.ts): Buying, a person's chats with shops and
 * workshops; Selling, the shop's inbox; Teaching, the workshop's. One role,
 * no tabs. It opens on the tab with people waiting on a reply.
 *
 * On a computer a chat opens inside the panel, to read and reply on the
 * spot; on a phone it opens the chat's own page, where the keyboard has room.
 * Blocking, reporting and sharing a number work in both.
 *
 * Light on data: the count is two numbers per role (backend UnreadView),
 * asked for once a minute while the page is in view and at once when it
 * comes back; the lists only while the panel is open. Signed out, it asks
 * once and stays away. The browser tab's title carries the count too.
 */

import { ArrowLeft, ArrowRight, BookOpen, GraduationCap, Loader2, Store, UserRound, X } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { useCallback, useEffect, useRef, useState } from "react";

import { ChatThread } from "@/components/account/ChatThread";
import { WatchingMark } from "@/components/messages/WatchingMark";
import {
  blockChat,
  blockInboxChat,
  getChat,
  getChatCounts,
  getChats,
  getInbox,
  getInboxChat,
  reportChat,
  reportInboxChat,
  sendChat,
  sendInboxChat,
  shareInboxNumber,
  shareMyNumber,
  type ChatReportReason,
  type ChatRole,
  type ChatSummary,
} from "@/lib/account-api";
import {
  applyFilter,
  chatTime,
  dayGroup,
  filtersFor,
  firstTab,
  forTab,
  hiddenOn,
  initialsOf,
  inOrder,
  topicTag,
  totalUnread,
  waitsOnYou,
  withCount,
  type ChatFilter,
  type Role,
} from "@/lib/floating-messages";
import { SESSION_CHANGED, SIGNED_OUT } from "@/lib/sign-in";

import styles from "./FloatingMessages.module.css";

const COUNT_MS = 60_000;
const LIST_MS = 20_000;
const LAST_TAB = "fliiptech:messages-tab";
/** From here a chat opens inside the panel; below it, on its own page. */
const WIDE = "(min-width: 640px)";

function readLastTab(): Role | null {
  try {
    const value = window.localStorage.getItem(LAST_TAB);
    return value === "buying" || value === "selling" || value === "teaching" ? value : null;
  } catch {
    return null;
  }
}

function rememberTab(role: Role) {
  try {
    window.localStorage.setItem(LAST_TAB, role);
  } catch {
    // A private window: the panel just opens on the first tab next time.
  }
}

const chatPath = (role: Role, id: number) => (role === "buying" ? `/account/chats/${id}` : `/inbox/${id}`);
const visible = () => document.visibilityState === "visible";

export function FloatingMessages() {
  const t = useTranslations("FloatingMessages");
  const path = usePathname() ?? "/";
  const [roles, setRoles] = useState<ChatRole[]>([]);
  // The page the panel was opened on: moving to another page closes it.
  const [openOn, setOpenOn] = useState<string | null>(null);
  const [tab, setTab] = useState<Role | null>(null);
  const [buying, setBuying] = useState<ChatSummary[] | null>(null);
  const [inbox, setInbox] = useState<ChatSummary[] | null>(null);
  const [chatId, setChatId] = useState<number | null>(null);
  const [filter, setFilter] = useState<ChatFilter>("all");
  const button = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);

  const open = openOn === path;
  const total = totalUnread(roles);
  const hasRoles = roles.length > 0;

  const refreshCounts = useCallback(() => {
    getChatCounts()
      .then((answer) => setRoles(answer.roles))
      .catch(() => {});
  }, []);

  const loadList = useCallback((role: Role) => {
    if (role === "buying") {
      getChats()
        .then((answer) => setBuying(answer.results))
        .catch(() => setBuying((now) => now ?? []));
    } else {
      getInbox()
        .then((answer) => setInbox(answer.results))
        .catch(() => setInbox((now) => now ?? []));
    }
  }, []);

  // Who is signed in, now and whenever that changes.
  useEffect(() => {
    refreshCounts();
    const forget = () => {
      setRoles([]);
      setOpenOn(null);
      setChatId(null);
      setBuying(null);
      setInbox(null);
    };
    window.addEventListener(SESSION_CHANGED, refreshCounts);
    window.addEventListener(SIGNED_OUT, forget);
    return () => {
      window.removeEventListener(SESSION_CHANGED, refreshCounts);
      window.removeEventListener(SIGNED_OUT, forget);
    };
  }, [refreshCounts]);

  // The count: once a minute while in view, and on coming back to the page.
  useEffect(() => {
    if (!hasRoles) return;
    const tick = () => visible() && refreshCounts();
    const timer = window.setInterval(tick, COUNT_MS);
    document.addEventListener("visibilitychange", tick);
    window.addEventListener("focus", tick);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", tick);
      window.removeEventListener("focus", tick);
    };
  }, [hasRoles, refreshCounts]);

  // The list on show, kept fresh while the panel is open on it.
  useEffect(() => {
    if (!open || !tab || chatId !== null) return;
    const timer = window.setInterval(() => visible() && loadList(tab), LIST_MS);
    return () => window.clearInterval(timer);
  }, [open, tab, chatId, loadList]);

  // "(2) Fliiptech …" in the browser tab, kept on as pages change the title.
  useEffect(() => {
    const apply = () => {
      const next = withCount(document.title, total);
      if (next !== document.title) document.title = next;
    };
    apply();
    const watcher = new MutationObserver(apply);
    watcher.observe(document.head, { childList: true, subtree: true, characterData: true });
    return () => {
      watcher.disconnect();
      document.title = withCount(document.title, 0);
    };
  }, [total, path]);

  // Escape, or a tap outside, closes it; opening it moves focus into it.
  useEffect(() => {
    if (!open) return;
    panel.current?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpenOn(null);
        button.current?.focus();
      }
    };
    const onPointer = (event: PointerEvent) => {
      const target = event.target as Node;
      if (!panel.current?.contains(target) && !button.current?.contains(target)) setOpenOn(null);
    };
    document.addEventListener("keydown", onKey);
    document.addEventListener("pointerdown", onPointer);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("pointerdown", onPointer);
    };
  }, [open]);

  if (!hasRoles || hiddenOn(path)) return null;

  const ordered = inOrder(roles);
  const current = ordered.find((entry) => entry.role === tab) ?? ordered[0];
  const source = current.role === "buying" ? buying : inbox;
  const chats = source ? forTab(source, current.role) : null;
  const shown = chats ? applyFilter(chats, current.role, filter) : null;
  const filterCount = (name: ChatFilter) =>
    !chats || name === "all"
      ? 0
      : name === "unread"
        ? chats.filter((chat) => chat.unread > 0).length
        : chats.filter((chat) => waitsOnYou(chat, current.role)).length;

  function toggle() {
    if (open) {
      setOpenOn(null);
      return;
    }
    const chosen = firstTab(roles, readLastTab()) ?? "buying";
    setTab(chosen);
    setChatId(null);
    setFilter("all");
    setOpenOn(path);
    loadList(chosen);
    refreshCounts();
  }

  function choose(role: Role) {
    setTab(role);
    setChatId(null);
    setFilter("all");
    rememberTab(role);
    loadList(role);
  }

  function backToList() {
    setChatId(null);
    loadList(current.role);
    refreshCounts();
  }

  return (
    <>
      {open ? (
        <div
          ref={panel}
          id="floating-messages"
          role="dialog"
          aria-labelledby="floating-messages-title"
          tabIndex={-1}
          className="fixed inset-x-2 top-[4.5rem] bottom-[calc(10.25rem+env(safe-area-inset-bottom))] z-[950] flex flex-col overflow-hidden rounded-2xl border border-[var(--color-border)] bg-[var(--color-card)] shadow-[var(--shadow-lg)] outline-none sm:inset-x-auto sm:right-4 sm:top-auto sm:h-[min(34rem,calc(100dvh-14rem))] sm:w-[23rem] lg:bottom-24 lg:right-6 lg:h-[min(34rem,calc(100dvh-9rem))]"
        >
          {chatId !== null ? (
            <PanelChat id={chatId} role={current.role} onBack={backToList} backLabel={t("back")} />
          ) : (
            <>
              <div className="flex items-center justify-between gap-2 px-4 pb-2 pt-3">
                <h2 id="floating-messages-title" className="text-base font-bold">
                  {t("title")}
                </h2>
                <button
                  type="button"
                  onClick={() => {
                    setOpenOn(null);
                    button.current?.focus();
                  }}
                  aria-label={t("close")}
                  className="grid size-9 place-items-center rounded-full hover:bg-[var(--color-muted)]"
                >
                  <X aria-hidden="true" className="size-5" />
                </button>
              </div>

              {ordered.length > 1 ? (
                <div
                  role="tablist"
                  aria-label={t("tabsLabel")}
                  className="mx-4 mb-2 flex gap-1 rounded-xl bg-[var(--color-muted)] p-1"
                >
                  {ordered.map((entry) => {
                    const on = entry.role === current.role;
                    return (
                      <button
                        key={entry.role}
                        type="button"
                        role="tab"
                        aria-selected={on}
                        onClick={() => choose(entry.role)}
                        className={`flex min-h-9 flex-1 items-center justify-center gap-1.5 rounded-lg px-2 text-xs font-semibold transition-colors ${
                          on
                            ? "bg-[var(--color-card)] text-[var(--color-foreground)] shadow-sm"
                            : "text-[var(--color-muted-foreground)] hover:text-[var(--color-foreground)]"
                        }`}
                      >
                        {t(`tab.${entry.role}`)}
                        {entry.unread ? (
                          <span className="grid min-w-4 place-items-center rounded-full bg-[var(--color-brand-pink)] px-1 text-[10px] font-bold leading-4 text-white">
                            {entry.unread > 99 ? "99+" : entry.unread}
                            <span className="sr-only"> {t("unread")}</span>
                          </span>
                        ) : null}
                      </button>
                    );
                  })}
                </div>
              ) : null}

              {chats && chats.length ? (
                <div role="group" aria-label={t("filtersLabel")} className="flex gap-1.5 px-4 pb-2">
                  {filtersFor(current.role).map((name) => {
                    const on = name === filter;
                    const number = filterCount(name);
                    return (
                      <button
                        key={name}
                        type="button"
                        aria-pressed={on}
                        onClick={() => setFilter(name)}
                        className={`min-h-8 rounded-full border px-3 text-xs font-bold transition-colors ${
                          on
                            ? "border-[var(--color-brand-deep)] bg-[var(--color-brand-deep)] text-white"
                            : "border-[var(--color-border)] text-[var(--color-muted-foreground)] hover:text-[var(--color-foreground)]"
                        }`}
                      >
                        {t(`filter.${name}`)}
                        {number ? ` · ${number}` : ""}
                      </button>
                    );
                  })}
                </div>
              ) : null}

              <div role={ordered.length > 1 ? "tabpanel" : undefined} className="min-h-0 flex-1 overflow-y-auto border-t border-[var(--color-border)]">
                {shown === null ? (
                  <p className="grid place-items-center py-10" aria-label={t("loading")}>
                    <Loader2 aria-hidden="true" className="size-5 animate-spin text-[var(--color-muted-foreground)]" />
                  </p>
                ) : !chats?.length ? (
                  <EmptyPanel role={current.role} />
                ) : shown.length === 0 ? (
                  <p className="px-4 py-10 text-center text-sm text-[var(--color-muted-foreground)]">
                    {filter === "waiting" ? t("noneWaiting") : t("noneUnread")}
                  </p>
                ) : (
                  <ul>
                    {shown.map((chat, index) => {
                      // A buyer's chats under Today and Earlier; a shop's
                      // put those waiting first, so they are not split.
                      const group = current.role === "buying" ? dayGroup(chat.last_message_at) : null;
                      const before = index ? shown[index - 1] : null;
                      const heading = group && (!before || dayGroup(before.last_message_at) !== group);
                      return (
                        <ChatRow
                          key={chat.id}
                          chat={chat}
                          role={current.role}
                          heading={heading ? t(`day.${group}`) : null}
                          onOpen={(event) => {
                            // On a computer, read it here; on a phone, on its page.
                            if (!window.matchMedia(WIDE).matches) return;
                            event.preventDefault();
                            setChatId(chat.id);
                          }}
                        />
                      );
                    })}
                  </ul>
                )}
              </div>

              <div className="flex items-center justify-between gap-2 border-t border-[var(--color-border)] px-4 py-2.5 text-xs">
                <span className="text-[var(--color-muted-foreground)]">
                  {current.role !== "buying" && current.waiting > 0 ? t("waiting", { count: current.waiting }) : null}
                </span>
                <Link
                  href={current.role === "buying" ? "/account#messages" : "/inbox"}
                  className="inline-flex items-center gap-1 font-semibold text-[var(--color-brand)] hover:underline"
                >
                  {current.role === "buying" ? t("allBuying") : t("allInbox")}
                  <ArrowRight aria-hidden="true" className="size-3.5" />
                </Link>
              </div>
            </>
          )}
        </div>
      ) : null}

      <button
        ref={button}
        type="button"
        onClick={toggle}
        aria-expanded={open}
        aria-controls={open ? "floating-messages" : undefined}
        aria-label={t("open", { count: total })}
        className="fixed bottom-[calc(6rem+env(safe-area-inset-bottom))] right-4 z-[950] grid size-14 place-items-center rounded-full border border-[var(--color-border)] bg-[var(--color-card)] shadow-[var(--shadow-lg)] transition-transform hover:-translate-y-0.5 lg:bottom-6 lg:right-6"
      >
        {/* The mark with eyes that follow the pointer, glance at a new
            message and look up into the open panel (WatchingMark.tsx). */}
        <WatchingMark className="size-10" looking={open ? "panel" : null} count={total} />
        {total ? (
          <span
            key={total}
            aria-hidden="true"
            className={`absolute -right-1 -top-1 grid min-w-5 place-items-center rounded-full border-2 border-[var(--color-card)] bg-[var(--color-brand-pink)] px-1 text-[11px] font-bold leading-4 text-white ${styles.pop}`}
          >
            {total > 99 ? "99+" : total}
          </span>
        ) : null}
      </button>
    </>
  );
}

function ChatRow({
  chat,
  role,
  heading,
  onOpen,
}: {
  chat: ChatSummary;
  role: Role;
  /** "Today" or "Earlier", above the first row of each. */
  heading: string | null;
  onOpen: (event: React.MouseEvent<HTMLAnchorElement>) => void;
}) {
  const t = useTranslations("FloatingMessages");
  const locale = useLocale();
  const business = role !== "buying";
  const waiting = business && waitsOnYou(chat, role);
  const strong = chat.unread > 0 || waiting;
  const topic = topicTag(chat);
  const last = chat.last;
  const mine = last ? last.sender === (role === "buying" ? "buyer" : "seller") : false;
  const text = !last ? "" : last.kind === "phone" ? t("sharedNumber") : last.body;
  const kind = business ? "person" : chat.kind;
  const KindIcon = kind === "person" ? UserRound : kind === "workshop" ? GraduationCap : Store;
  const tint =
    kind === "person"
      ? "bg-[var(--color-warn-bg)]"
      : kind === "workshop"
        ? "bg-[var(--color-brand-soft)]"
        : "bg-[var(--color-visit-bg)]";
  return (
    <li>
      {heading ? (
        <p className="px-4 pb-0.5 pt-3 text-[10.5px] font-extrabold uppercase tracking-[0.12em] text-[var(--color-muted-foreground)]">
          {heading}
        </p>
      ) : null}
      <Link
        href={chatPath(role, chat.id)}
        onClick={onOpen}
        className={`relative flex items-start gap-3 px-4 py-3 hover:bg-[var(--color-muted)] ${
          strong ? "bg-[var(--color-brand)]/[0.04]" : ""
        }`}
      >
        {strong ? (
          <span aria-hidden="true" className="absolute inset-y-3 left-0 w-[3px] rounded-full bg-[var(--color-brand)]" />
        ) : null}
        <span
          className={`relative grid size-11 shrink-0 place-items-center rounded-full text-sm font-extrabold text-[var(--color-brand-deep)] ${tint}`}
        >
          {initialsOf(chat.with.name) || "?"}
          <span className="absolute -bottom-0.5 -right-0.5 grid size-[19px] place-items-center rounded-full border border-[var(--color-border)] bg-[var(--color-card)]">
            <KindIcon aria-hidden="true" className="size-[11px] text-[var(--color-brand-deep)]" />
            <span className="sr-only">{t(`kind.${kind}`)}</span>
          </span>
        </span>
        <span className="min-w-0 flex-1">
          <span className="flex items-baseline gap-2">
            <span className={`min-w-0 flex-1 truncate text-sm ${strong ? "font-extrabold" : "font-semibold"}`}>
              {chat.with.name}
            </span>
            <span
              className={`shrink-0 text-[11px] ${strong ? "font-bold text-[var(--color-brand)]" : "text-[var(--color-muted-foreground)]"}`}
            >
              {chatTime(chat.last_message_at, locale)}
            </span>
          </span>
          {topic ? (
            <span className="mt-1 flex max-w-full items-center gap-1.5 self-start rounded-md bg-[var(--color-muted)] py-0.5 pl-0.5 pr-1.5 text-[11px] font-semibold">
              {topic.photo ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={topic.photo} alt="" className="size-4 shrink-0 rounded object-cover" />
              ) : topic.course ? (
                <BookOpen aria-hidden="true" className="size-3 shrink-0 text-[var(--color-brand)]" />
              ) : null}
              <span className="truncate">{topic.label}</span>
            </span>
          ) : null}
          <span className="mt-1 flex items-center gap-2">
            <span
              className={`min-w-0 flex-1 truncate text-xs ${
                strong ? "font-semibold text-[var(--color-foreground)]" : "text-[var(--color-muted-foreground)]"
              }`}
            >
              {mine ? t("you", { text }) : text}
            </span>
            {chat.unread ? (
              <span className="grid min-w-5 shrink-0 place-items-center rounded-full bg-[var(--color-brand-pink)] px-1 text-[11px] font-bold leading-5 text-white">
                {chat.unread > 99 ? "99+" : chat.unread}
                <span className="sr-only"> {t("unread")}</span>
              </span>
            ) : null}
          </span>
          {waiting ? (
            <span className="mt-1.5 inline-block rounded-md bg-[var(--color-warn-bg)] px-1.5 py-0.5 text-[11px] font-extrabold text-[var(--color-warn)]">
              {t("waitingTag")}
            </span>
          ) : null}
        </span>
      </Link>
    </li>
  );
}

/** An empty tab: where chats come from, and for a buyer somewhere to start one. */
function EmptyPanel({ role }: { role: Role }) {
  const t = useTranslations("FloatingMessages");
  return (
    <div className="flex flex-col items-center gap-2 px-6 py-8 text-center">
      <span className="grid size-16 place-items-center rounded-full bg-[var(--color-brand-soft)]">
        <WatchingMark className="size-11" looking={null} count={0} />
      </span>
      <p className="mt-1 text-base font-bold">{t(`emptyTitle.${role}`)}</p>
      <p className="text-sm leading-relaxed text-[var(--color-muted-foreground)]">{t(`empty.${role}`)}</p>
      {role === "buying" ? (
        <div className="mt-2 grid w-full gap-2">
          <Link
            href="/training"
            className="inline-flex min-h-11 items-center justify-center rounded-full bg-[var(--color-brand)] px-4 text-sm font-bold text-white"
          >
            {t("findWorkshop")}
          </Link>
          <Link
            href="/marketplace"
            className="inline-flex min-h-11 items-center justify-center rounded-full bg-[var(--color-brand-soft)] px-4 text-sm font-bold text-[var(--color-brand)]"
          >
            {t("browseMarket")}
          </Link>
        </div>
      ) : null}
    </div>
  );
}

/** One chat inside the panel: a buyer's own, or the shop's or workshop's. */
function PanelChat({
  id,
  role,
  onBack,
  backLabel,
}: {
  id: number;
  role: Role;
  onBack: () => void;
  backLabel: string;
}) {
  const business = role !== "buying";
  const load = useCallback(() => (business ? getInboxChat(id) : getChat(id)), [business, id]);
  const send = useCallback((body: string) => (business ? sendInboxChat(id, body) : sendChat(id, body)), [business, id]);
  const share = useCallback(() => (business ? shareInboxNumber(id) : shareMyNumber(id)), [business, id]);
  const report = useCallback(
    (reason: ChatReportReason, details: string) =>
      business ? reportInboxChat(id, reason, details) : reportChat(id, reason, details),
    [business, id],
  );
  const block = useCallback((on: boolean) => (business ? blockInboxChat(id, on) : blockChat(id, on)), [business, id]);
  return (
    <ChatThread
      fill
      side={business ? "seller" : "buyer"}
      load={load}
      send={send}
      share={share}
      report={report}
      block={block}
      header={
        <button
          type="button"
          onClick={onBack}
          aria-label={backLabel}
          className="grid size-10 shrink-0 place-items-center rounded-full hover:bg-[var(--color-muted)]"
        >
          <ArrowLeft aria-hidden="true" className="size-5" />
        </button>
      }
    />
  );
}
