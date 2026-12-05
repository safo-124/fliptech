"use client";

import { Ban, Flag, GraduationCap, Loader2, Phone, Send, Store, TriangleAlert } from "lucide-react";
import Image from "next/image";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useRef, useState } from "react";

import { ChatOrderCard } from "@/components/messages/ChatOrderCard";
import type { ChatMessage, ChatOrder, ChatReportReason, ChatThread as Thread } from "@/lib/account-api";

/** How often an open chat asks for new messages. */
const POLL_MS = 5000;

const REASONS = [
  { value: "scam", label: "reportScam" },
  { value: "money", label: "reportMoney" },
  { value: "abuse", label: "reportAbuse" },
  { value: "other", label: "reportOther" },
] as const satisfies ReadonlyArray<{ value: ChatReportReason; label: string }>;

/**
 * One chat, for the person (their account) or the business (a shop's or a
 * workshop's inbox): the same view with a different side and API. Asks for
 * new messages every few seconds while open and visible; nothing needs a
 * socket. Numbers are hidden until somebody taps "Share my number", which
 * shares only their own.
 *
 * Either side may block the other: nothing more can be sent in the chat from
 * either side, and the box to write in gives way to a note, with Unblock for
 * whoever blocked. The other side is told only that it cannot write here.
 */
export function ChatThread({
  side,
  load,
  send,
  share,
  report,
  block,
  header,
  fill = false,
}: {
  side: "buyer" | "seller";
  load: () => Promise<Thread>;
  send: (body: string) => Promise<Thread>;
  share?: () => Promise<Thread>;
  report?: (reason: ChatReportReason, details: string) => Promise<{ detail: string }>;
  /** Block the other side (true) or unblock them (false). */
  block?: (on: boolean) => Promise<Thread>;
  header?: React.ReactNode;
  /** Fill the floating messages panel rather than stand as a page's card. */
  fill?: boolean;
}) {
  const t = useTranslations("Chat");
  const [thread, setThread] = useState<Thread | null>(null);
  const [body, setBody] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [reporting, setReporting] = useState(false);
  const [reported, setReported] = useState(false);
  // The chat would not open (not theirs, gone, or never was): say so, and
  // offer nothing to type into, since there is nobody to send it to.
  const [unavailable, setUnavailable] = useState<string | null>(null);
  const end = useRef<HTMLDivElement>(null);
  const count = (thread?.messages.length ?? 0) + (thread?.orders?.length ?? 0);
  // Messages and a shop chat's order cards, in time order: each order where
  // it was paid for.
  const timeline: Array<{ at: string; message?: ChatMessage; order?: ChatOrder }> = thread
    ? [
        ...thread.messages.map((message) => ({ at: message.created_at, message })),
        ...(thread.orders ?? []).map((order) => ({ at: order.paid_at ?? "", order })),
      ].sort((a, b) => (Date.parse(a.at) || 0) - (Date.parse(b.at) || 0))
    : [];

  const refresh = useCallback(() => {
    if (document.visibilityState !== "visible") return;
    load()
      .then(setThread)
      .catch(() => undefined);
  }, [load]);

  useEffect(() => {
    load()
      .then(setThread)
      .catch((error: Error) => setUnavailable(error.message || t("failed")));
    const timer = window.setInterval(refresh, POLL_MS);
    return () => window.clearInterval(timer);
  }, [load, refresh, t]);

  useEffect(() => {
    end.current?.scrollIntoView({ block: "end" });
  }, [count]);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (!body.trim()) return;
    setBusy(true);
    setProblem(null);
    try {
      setThread(await send(body.trim()));
      setBody("");
    } catch (error) {
      setProblem(error instanceof Error ? error.message : t("failed"));
    }
    setBusy(false);
  }

  async function shareNumber() {
    if (!share || !thread) return;
    if (!window.confirm(t("shareConfirm", { name: thread.with.name }))) return;
    setBusy(true);
    setProblem(null);
    try {
      setThread(await share());
    } catch (error) {
      setProblem(error instanceof Error ? error.message : t("failed"));
    }
    setBusy(false);
  }

  async function setBlocked(on: boolean) {
    if (!block || !thread) return;
    if (on && !window.confirm(t("blockConfirm", { name: thread.with.name }))) return;
    setBusy(true);
    setProblem(null);
    try {
      setThread(await block(on));
    } catch (error) {
      setProblem(error instanceof Error ? error.message : t("failed"));
    }
    setBusy(false);
  }

  const kindLabel = thread ? (thread.kind === "workshop" ? t("kindWorkshop") : t("kindShop")) : null;
  // Older servers say only "closed"; newer ones say can_write, which a block
  // turns off too.
  const canWrite = thread ? (thread.can_write ?? !thread.closed) : false;
  const blockedByYou = thread?.blocked_by_you ?? false;

  // Inside the floating messages panel: its height, its frame, and a heading
  // under the page's own.
  const Heading = fill ? "h2" : "h1";

  return (
    <div
      className={`flex flex-col bg-[var(--color-card)] ${
        fill ? "h-full min-h-0" : "min-h-[60vh] rounded-2xl border border-[var(--color-border)]"
      }`}
    >
      <div className="flex items-center gap-3 border-b border-[var(--color-border)] px-4 py-3">
        {header}
        <div className="min-w-0 flex-1">
          <Heading className={`truncate font-bold ${fill ? "text-base" : "text-lg"}`}>{thread?.with.name ?? "…"}</Heading>
          {thread ? (
            <p className="flex items-center gap-1.5 text-xs text-[var(--color-muted-foreground)]">
              {thread.kind === "workshop" ? (
                <GraduationCap aria-hidden="true" className="size-3.5" />
              ) : (
                <Store aria-hidden="true" className="size-3.5" />
              )}
              {side === "buyer" ? (
                <Link href={thread.business.path} className="hover:underline">
                  {kindLabel} · {t("viewPage")}
                </Link>
              ) : (
                <span>
                  {kindLabel} · {thread.business.name}
                </span>
              )}
            </p>
          ) : null}
        </div>
        {block && thread && !blockedByYou && !thread.closed ? (
          <button
            type="button"
            onClick={() => void setBlocked(true)}
            disabled={busy}
            className="inline-flex min-h-10 items-center gap-1.5 rounded-full px-3 text-xs font-semibold text-[var(--color-muted-foreground)] hover:bg-[var(--color-muted)] disabled:opacity-50"
          >
            <Ban aria-hidden="true" className="size-3.5" />
            {t("block")}
          </button>
        ) : null}
        {report && thread ? (
          <button
            type="button"
            onClick={() => setReporting((open) => !open)}
            className="inline-flex min-h-10 items-center gap-1.5 rounded-full px-3 text-xs font-semibold text-[var(--color-muted-foreground)] hover:bg-[var(--color-muted)]"
          >
            <Flag aria-hidden="true" className="size-3.5" />
            {t("report")}
          </button>
        ) : null}
      </div>

      {reporting && report ? (
        <ReportForm
          onCancel={() => setReporting(false)}
          onSend={async (reason, details) => {
            await report(reason, details);
            setReporting(false);
            setReported(true);
          }}
        />
      ) : null}
      {reported ? (
        <p role="status" className="border-b border-[var(--color-border)] px-4 py-2 text-sm font-semibold text-[var(--color-visit)]">
          {t("reportSent")}
        </p>
      ) : null}

      <div className="flex-1 space-y-2 overflow-y-auto px-4 py-4" aria-live="polite">
        {thread === null && !unavailable ? (
          <Loader2 aria-hidden="true" className="mx-auto size-5 animate-spin text-[var(--color-muted-foreground)]" />
        ) : null}
        {thread === null && unavailable ? (
          <p role="alert" className="py-10 text-center text-sm text-[var(--color-muted-foreground)]">
            {unavailable}
          </p>
        ) : null}
        {timeline.map(({ message, order }) => {
          if (order) {
            return (
              <ChatOrderCard
                key={`order-${order.reference}`}
                order={order}
                side={side}
                name={thread?.with.name ?? ""}
                onChange={() => {
                  load()
                    .then(setThread)
                    .catch(() => undefined);
                }}
              />
            );
          }
          if (!message) return null;
          const mine = message.sender === side;
          const tint = mine ? "bg-white/15" : "bg-[var(--color-card)]";
          return (
            <div key={message.id} className={`flex ${mine ? "justify-end" : "justify-start"}`}>
              <div
                className={`max-w-[80%] rounded-2xl px-3.5 py-2 text-sm leading-relaxed ${
                  mine
                    ? "rounded-br-md bg-[var(--color-brand)] text-white"
                    : "rounded-bl-md bg-[var(--color-muted)] text-[var(--color-foreground)]"
                }`}
              >
                {message.product ? (
                  <Link
                    href={`/marketplace/${message.product.id}`}
                    className={`mb-1.5 flex items-center gap-2 rounded-xl p-1.5 text-xs font-semibold ${tint}`}
                  >
                    {message.product.photo ? (
                      <Image
                        src={message.product.photo}
                        alt=""
                        width={36}
                        height={36}
                        className="size-9 rounded-lg object-cover"
                      />
                    ) : null}
                    {t("about", { name: message.product.name })}
                  </Link>
                ) : null}
                {message.course ? (
                  <div className={`mb-1.5 rounded-xl p-2 text-xs ${tint}`}>
                    <p className="font-semibold">{t("enquiry", { title: message.course.title })}</p>
                    <p className={mine ? "text-white/80" : "text-[var(--color-muted-foreground)]"}>
                      {message.course.listed === false ? `${t("courseGone")} · ` : ""}
                      {message.course.starts
                        ? `${t("enquiryStarts", {
                            date: new Date(message.course.starts).toLocaleDateString("en-GH", {
                              day: "numeric",
                              month: "short",
                            }),
                          })} · `
                        : ""}
                      {t("enquiryReference", { reference: message.course.reference })}
                    </p>
                  </div>
                ) : null}
                {message.kind === "phone" ? (
                  <p>
                    <span className="block text-xs font-semibold">
                      {mine ? t("phoneYours") : t("phoneShared")}
                    </span>
                    <a
                      href={`tel:${message.body}`}
                      className="mt-1 inline-flex items-center gap-1.5 font-bold underline underline-offset-2"
                    >
                      <Phone aria-hidden="true" className="size-3.5" />
                      {mine ? message.body : t("call", { phone: message.body })}
                    </a>
                  </p>
                ) : (
                  <p className="whitespace-pre-line">{message.body}</p>
                )}
                {message.warning === "outside_payment" ? (
                  <p
                    role="note"
                    className="mt-1.5 flex items-start gap-1.5 rounded-lg bg-[var(--color-warn-bg)] px-2 py-1.5 text-xs font-medium text-[var(--color-warn)]"
                  >
                    <TriangleAlert aria-hidden="true" className="mt-px size-3.5 shrink-0" />
                    <span>{side === "buyer" ? t("outsidePaymentBuyer") : t("outsidePaymentSeller")}</span>
                  </p>
                ) : null}
                <p className={`mt-0.5 text-[10px] ${mine ? "text-white/70" : "text-[var(--color-muted-foreground)]"}`}>
                  {new Date(message.created_at).toLocaleString("en-GH", {
                    day: "numeric",
                    month: "short",
                    hour: "2-digit",
                    minute: "2-digit",
                  })}
                </p>
              </div>
            </div>
          );
        })}
        <div ref={end} />
      </div>

      {thread?.closed ? (
        <p role="status" className="border-t border-[var(--color-border)] px-4 py-3 text-sm text-[var(--color-muted-foreground)]">
          {t("closedAccount")}
        </p>
      ) : thread && !canWrite ? (
        <div role="status" className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--color-border)] bg-[var(--color-muted)] px-4 py-3">
          <p className="text-sm text-[var(--color-muted-foreground)]">
            {blockedByYou ? t("blockedByYou", { name: thread.with.name }) : t("blockedByThem")}
          </p>
          {blockedByYou && block ? (
            <button
              type="button"
              onClick={() => void setBlocked(false)}
              disabled={busy}
              className="inline-flex min-h-9 items-center rounded-full border border-[var(--color-border)] bg-[var(--color-card)] px-3 text-xs font-semibold hover:border-[var(--color-brand)] disabled:opacity-50"
            >
              {t("unblock")}
            </button>
          ) : null}
        </div>
      ) : null}

      {/* A shop chat keeps both numbers private (backend NumbersPrivate):
          no button, and a word on why. */}
      {thread && canWrite && thread.can_share_number === false ? (
        <p className="border-t border-[var(--color-border)] px-4 py-2 text-xs text-[var(--color-muted-foreground)]">
          {t("numbersPrivate")}
        </p>
      ) : null}
      {share && thread && canWrite && thread.can_share_number !== false ? (
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--color-border)] px-4 py-2">
          <p className="text-xs text-[var(--color-muted-foreground)]">{t("privacy")}</p>
          <button
            type="button"
            onClick={() => void shareNumber()}
            disabled={busy}
            className="inline-flex min-h-9 items-center gap-1.5 rounded-full border border-[var(--color-border)] px-3 text-xs font-semibold hover:border-[var(--color-brand)] disabled:opacity-50"
          >
            <Phone aria-hidden="true" className="size-3.5" />
            {t("shareNumber")}
          </button>
        </div>
      ) : null}

      {thread && canWrite ? (
        <form onSubmit={(event) => void submit(event)} className="flex items-end gap-2 border-t border-[var(--color-border)] p-3">
          <label htmlFor="chat-body" className="sr-only">
            {t("placeholder")}
          </label>
          <textarea
            id="chat-body"
            value={body}
            onChange={(event) => setBody(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey) {
                event.preventDefault();
                event.currentTarget.form?.requestSubmit();
              }
            }}
            placeholder={t("placeholder")}
            maxLength={1000}
            rows={1}
            className="max-h-32 min-h-11 flex-1 resize-none rounded-xl border border-[var(--color-border)] bg-[var(--color-muted)] px-3 py-2.5 text-sm outline-none focus:border-[var(--color-brand)]"
          />
          <button
            type="submit"
            disabled={busy || !body.trim()}
            aria-label={t("send")}
            className="grid size-11 shrink-0 place-items-center rounded-full bg-[var(--color-brand)] text-white disabled:opacity-50"
          >
            {busy ? <Loader2 aria-hidden="true" className="size-4 animate-spin" /> : <Send aria-hidden="true" className="size-4" />}
          </button>
        </form>
      ) : null}
      {problem ? (
        <p role="alert" className="px-4 pb-3 text-sm font-semibold text-[var(--color-destructive)]">
          {problem}
        </p>
      ) : null}
    </div>
  );
}

/** Why this chat is being reported, and anything else staff should know. */
function ReportForm({
  onCancel,
  onSend,
}: {
  onCancel: () => void;
  onSend: (reason: ChatReportReason, details: string) => Promise<void>;
}) {
  const t = useTranslations("Chat");
  const [reason, setReason] = useState<ChatReportReason | null>(null);
  const [details, setDetails] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        if (!reason) return;
        setBusy(true);
        setProblem(null);
        onSend(reason, details.trim())
          .catch((error: Error) => setProblem(error.message))
          .finally(() => setBusy(false));
      }}
      className="space-y-3 border-b border-[var(--color-border)] bg-[var(--color-muted)] px-4 py-3"
    >
      <p className="text-sm font-bold">{t("reportTitle")}</p>
      <p className="text-xs text-[var(--color-muted-foreground)]">{t("reportLead")}</p>
      <fieldset className="space-y-1.5">
        <legend className="text-xs font-semibold">{t("reportReason")}</legend>
        {REASONS.map((option) => (
          <label key={option.value} className="flex min-h-9 items-center gap-2 text-sm">
            <input
              type="radio"
              name="chat-report-reason"
              value={option.value}
              checked={reason === option.value}
              onChange={() => setReason(option.value)}
            />
            {t(option.label)}
          </label>
        ))}
      </fieldset>
      <label className="block text-xs font-semibold">
        {t("reportDetails")}
        <textarea
          value={details}
          onChange={(event) => setDetails(event.target.value)}
          maxLength={1000}
          rows={2}
          className="mt-1 block w-full rounded-xl border border-[var(--color-border)] bg-[var(--color-card)] px-3 py-2 text-sm font-normal"
        />
      </label>
      {problem ? (
        <p role="alert" className="text-sm font-semibold text-[var(--color-destructive)]">
          {problem}
        </p>
      ) : null}
      <div className="flex gap-2">
        <button
          type="submit"
          disabled={!reason || busy}
          className="min-h-10 rounded-full bg-[var(--color-brand)] px-4 text-sm font-semibold text-white disabled:opacity-50"
        >
          {t("reportSend")}
        </button>
        <button type="button" onClick={onCancel} className="min-h-10 rounded-full px-4 text-sm font-semibold">
          {t("reportCancel")}
        </button>
      </div>
    </form>
  );
}
