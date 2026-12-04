"use client";

import { Check, Loader2, Lock, ShieldCheck } from "lucide-react";
import Image from "next/image";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useEffect, useId, useRef, useState } from "react";

import type { ChatOrder } from "@/lib/account-api";
import { formatCedis } from "@/lib/format";
import { confirmReceived, reportOrderProblem } from "@/lib/marketplace-api";
import { markOrderHandedOver } from "@/lib/seller-api";

type Step = { label: string; done: boolean; at: string | null };

function shortTime(value: string | null) {
  if (!value) return null;
  return new Date(value).toLocaleString("en-GH", {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function longDate(value: string) {
  return new Date(value).toLocaleDateString("en-GH", { weekday: "short", day: "numeric", month: "short" });
}

/**
 * One order as a card among the chat's messages: where the order and its
 * money stand, and the one next step for whoever is looking. The seller
 * hands it over; only then can the buyer confirm they have it, which pays the
 * seller (a slide, after a warning, so it is never one stray tap), or report
 * a problem, which holds the money for staff. The card is drawn by the site
 * from the order itself, never from a message, so neither side can fake one.
 */
export function ChatOrderCard({
  order,
  side,
  name,
  onChange,
}: {
  order: ChatOrder;
  side: "buyer" | "seller";
  /** The other side: the shop for the buyer, the buyer for the shop. */
  name: string;
  /** The order changed: load the chat again. */
  onChange: () => void;
}) {
  const t = useTranslations("Chat.order");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [releasing, setReleasing] = useState(false);
  const [reporting, setReporting] = useState(false);
  const buyer = side === "buyer";
  const amount = formatCedis(order.paid);

  async function act(run: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await run();
      onChange();
    } catch (problem) {
      setError(problem instanceof Error && problem.message ? problem.message : t("failed"));
    }
    setBusy(false);
  }

  const to = order.to;
  // Each step is done by its time, or by where the order has since got to
  // (older orders may lack a time, and money sent means every step before it).
  const moneyGone = order.status === "paid" || order.status === "failed";
  const received =
    Boolean(order.received_at) || order.stage === "received" || moneyGone || order.status === "sending";
  const handed = Boolean(order.delivered_at) || order.stage === "delivered" || received;
  const steps: Step[] = [
    {
      label: buyer
        ? order.held && !moneyGone
          ? t("stepPaidHeld", { amount })
          : t("stepPaid", { amount })
        : t("stepPaidByBuyer", { name }),
      done: true,
      at: order.paid_at,
    },
    {
      label: buyer ? t("stepHandedTheirs", { name }) : t("stepHandedYours"),
      done: handed,
      at: order.delivered_at,
    },
    {
      label: buyer ? t("stepReceivedYours") : t("stepReceivedTheirs", { name }),
      done: received,
      at: order.received_at,
    },
  ];
  if (order.held) {
    steps.push({
      label: buyer
        ? to
          ? t("stepMoneyTheirsTo", { name, bank: to.bank, last4: to.last4 })
          : t("stepMoneyTheirs", { name })
        : to
          ? t("stepMoneyYoursTo", { bank: to.bank, last4: to.last4 })
          : t("stepMoneyYours"),
      // A failed transfer is the seller's to fix (their own card says so),
      // not a step the buyer is waiting on.
      done: Boolean(order.released_at) || order.status === "paid" || (buyer && order.status === "failed"),
      at: order.released_at,
    });
  }
  const next = steps.findIndex((step) => !step.done);

  const tone =
    order.status === "problem"
      ? { box: "border-red-200", strip: "bg-red-50 text-red-800", tag: t("tagPaused", { reference: order.reference }) }
      : order.status === "paid"
        ? { box: "border-emerald-200", strip: "bg-emerald-50 text-emerald-800", tag: t("tagPaid", { reference: order.reference }) }
        : order.status === "refunded"
          ? {
              box: "border-[var(--color-border)]",
              strip: "bg-[var(--color-muted)] text-[var(--color-muted-foreground)]",
              tag: t("tagRefunded", { reference: order.reference }),
            }
          : {
              box: "border-[var(--color-brand)]/30",
              strip: "bg-[var(--color-brand)]/10 text-[var(--color-brand)]",
              tag: t("tag", { reference: order.reference }),
            };

  return (
    <section
      aria-label={tone.tag}
      className={`overflow-hidden rounded-2xl border-[1.5px] bg-[var(--color-card)] shadow-sm ${tone.box}`}
    >
      <p className={`flex items-center gap-1.5 px-3.5 py-2 text-[11px] font-bold uppercase tracking-wide ${tone.strip}`}>
        {order.status === "problem" ? (
          <Lock aria-hidden="true" className="size-3.5" />
        ) : order.status === "paid" ? (
          <Check aria-hidden="true" className="size-3.5" />
        ) : (
          <ShieldCheck aria-hidden="true" className="size-3.5" />
        )}
        {tone.tag}
      </p>

      <div className="flex items-center gap-3 px-3.5 pt-3">
        {order.photo ? (
          <Image src={order.photo} alt="" width={48} height={48} className="size-12 rounded-xl object-cover" />
        ) : (
          <div aria-hidden="true" className="size-12 rounded-xl bg-[var(--color-muted)]" />
        )}
        <div className="min-w-0 flex-1">
          {order.product_id ? (
            <Link href={`/marketplace/${order.product_id}`} className="block truncate text-sm font-bold hover:underline">
              {order.product}
            </Link>
          ) : (
            <p className="truncate text-sm font-bold">{order.product}</p>
          )}
          <p className="text-xs text-[var(--color-muted-foreground)]">
            {t("quantity", { count: order.quantity })} · {order.fulfilment === "delivery" ? t("delivery") : t("pickup")}
          </p>
        </div>
        <p className="text-base font-extrabold tabular-nums">{amount}</p>
      </div>

      <ol className="space-y-1.5 px-3.5 py-3 text-[13px]">
        {steps.map((step, index) => (
          <li
            key={step.label}
            className={`flex items-center gap-2 ${
              step.done
                ? "text-emerald-700"
                : index === next && order.status !== "problem" && order.status !== "refunded"
                  ? "font-bold"
                  : "text-[var(--color-muted-foreground)]"
            }`}
          >
            {step.done ? (
              <span aria-hidden="true" className="grid size-[18px] shrink-0 place-items-center rounded-full bg-emerald-700 text-white">
                <Check className="size-3" />
              </span>
            ) : (
              <span
                aria-hidden="true"
                className={`size-[18px] shrink-0 rounded-full border-2 ${
                  index === next && order.status !== "problem" && order.status !== "refunded"
                    ? "border-[var(--color-brand)]"
                    : "border-[var(--color-border)]"
                }`}
              />
            )}
            <span className="min-w-0 flex-1">{step.label}</span>
            {step.done && step.at ? (
              <span className="shrink-0 text-[11px] font-normal text-[var(--color-muted-foreground)]">{shortTime(step.at)}</span>
            ) : null}
          </li>
        ))}
      </ol>

      <div className="space-y-2 px-3.5 pb-3.5 text-xs text-[var(--color-muted-foreground)]">
        {!buyer && order.yours && Number(order.buyer_fee ?? 0) > 0 ? (
          <p>{t("yoursFull", { amount: formatCedis(order.yours), fee: formatCedis(order.buyer_fee ?? "0") })}</p>
        ) : !buyer && order.yours && order.commission ? (
          <p>{t("yours", { amount: formatCedis(order.yours), commission: formatCedis(order.commission) })}</p>
        ) : null}
        {buyer && Number(order.buyer_fee ?? 0) > 0 ? (
          <p>{t("buyerFee", { fee: formatCedis(order.buyer_fee ?? "0") })}</p>
        ) : null}
        {order.status === "handover" && buyer ? <p>{t("waitingHandover", { name })}</p> : null}
        {order.status === "handover" && !buyer && order.balance_due ? <p>{t("waitingBalance")}</p> : null}
        {order.status === "with_buyer" && order.release_on ? (
          <p>
            {buyer
              ? t("autoRelease", { name, date: longDate(order.release_on) })
              : t("autoReleaseSeller", { date: longDate(order.release_on) })}
          </p>
        ) : null}
        {order.status === "problem" ? (
          <p className="rounded-xl bg-red-50 px-3 py-2 text-red-800">
            {buyer ? t("problemBuyer", { amount, name }) : t("problemSeller", { name })}
            {!buyer ? (
              <>
                {" "}
                <Link href="/sell/shop?tab=orders" className="font-semibold underline">
                  {t("ordersPage")}
                </Link>
              </>
            ) : null}
          </p>
        ) : null}
        {order.status === "failed" && !buyer ? (
          <p className="rounded-xl bg-amber-50 px-3 py-2 text-amber-900">
            {t("failedSeller")}{" "}
            <Link href="/sell/shop?tab=orders" className="font-semibold underline">
              {t("ordersPage")}
            </Link>
          </p>
        ) : null}
        {order.status === "sending" ? <p>{t("sending")}</p> : null}
        {order.status === "refunded" ? <p>{t("refunded")}</p> : null}

        {order.can.handover ? (
          <button
            type="button"
            disabled={busy}
            onClick={() => {
              if (!window.confirm(t("handoverConfirm", { name }))) return;
              void act(() => markOrderHandedOver(order.reference));
            }}
            className="flex min-h-11 w-full items-center justify-center gap-2 rounded-xl bg-[var(--color-brand)] text-sm font-bold text-white disabled:opacity-50"
          >
            {busy ? <Loader2 aria-hidden="true" className="size-4 animate-spin" /> : null}
            {t("handover")}
          </button>
        ) : null}

        {order.can.received ? (
          <button
            type="button"
            disabled={busy}
            onClick={() => setReleasing(true)}
            className="flex min-h-11 w-full items-center justify-center rounded-xl bg-[var(--color-brand)] text-sm font-bold text-white disabled:opacity-50"
          >
            {t("received")}
          </button>
        ) : null}
        {order.can.problem && !reporting ? (
          <button
            type="button"
            disabled={busy}
            onClick={() => setReporting(true)}
            className="flex min-h-11 w-full items-center justify-center rounded-xl border border-[var(--color-border)] text-sm font-semibold text-[var(--color-foreground)] hover:border-[var(--color-brand)] disabled:opacity-50"
          >
            {t("reportProblem")}
          </button>
        ) : null}
        {order.can.received ? <p className="text-center">{t("onlyConfirm")}</p> : null}

        {reporting ? (
          <ProblemForm
            busy={busy}
            onCancel={() => setReporting(false)}
            onSend={(problem) =>
              void act(async () => {
                await reportOrderProblem(order.reference, problem);
                setReporting(false);
              })
            }
          />
        ) : null}

        {error ? (
          <p role="alert" className="font-semibold text-[var(--color-destructive)]">
            {error}
          </p>
        ) : null}
      </div>

      {releasing ? (
        <ReleaseSheet
          order={order}
          name={name}
          amount={amount}
          busy={busy}
          onCancel={() => setReleasing(false)}
          onRelease={() =>
            void act(async () => {
              await confirmReceived(order.reference);
              setReleasing(false);
            })
          }
        />
      ) : null}
    </section>
  );
}

function ProblemForm({
  busy,
  onCancel,
  onSend,
}: {
  busy: boolean;
  onCancel: () => void;
  onSend: (problem: string) => void;
}) {
  const t = useTranslations("Chat.order");
  const [text, setText] = useState("");
  const id = useId();
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        if (text.trim()) onSend(text.trim());
      }}
      className="space-y-2 rounded-xl bg-[var(--color-muted)] p-3"
    >
      <label htmlFor={id} className="block text-xs font-semibold text-[var(--color-foreground)]">
        {t("problemLabel")}
      </label>
      <textarea
        id={id}
        value={text}
        onChange={(event) => setText(event.target.value)}
        placeholder={t("problemPlaceholder")}
        maxLength={1000}
        rows={2}
        className="block w-full rounded-xl border border-[var(--color-border)] bg-[var(--color-card)] px-3 py-2 text-sm text-[var(--color-foreground)]"
      />
      <div className="flex gap-2">
        <button
          type="submit"
          disabled={busy || !text.trim()}
          className="min-h-10 rounded-full bg-[var(--color-brand)] px-4 text-sm font-semibold text-white disabled:opacity-50"
        >
          {t("problemSend")}
        </button>
        <button type="button" onClick={onCancel} className="min-h-10 rounded-full px-4 text-sm font-semibold text-[var(--color-foreground)]">
          {t("cancel")}
        </button>
      </div>
    </form>
  );
}

/**
 * "Release GH₵500 to Kofi?" A warning, where the money goes, and a slide to
 * confirm: a range input, so it works by finger, mouse and keyboard alike,
 * and releases only when pushed all the way across.
 */
function ReleaseSheet({
  order,
  name,
  amount,
  busy,
  onCancel,
  onRelease,
}: {
  order: ChatOrder;
  name: string;
  amount: string;
  busy: boolean;
  onCancel: () => void;
  onRelease: () => void;
}) {
  const t = useTranslations("Chat.order");
  const [slide, setSlide] = useState(0);
  const dialog = useRef<HTMLDialogElement>(null);
  const title = useId();

  useEffect(() => {
    const element = dialog.current;
    if (element && !element.open) element.showModal();
    return () => element?.close();
  }, []);

  return (
    <dialog
      ref={dialog}
      aria-labelledby={title}
      onCancel={(event) => {
        event.preventDefault();
        onCancel();
      }}
      className="m-auto w-[min(26rem,calc(100vw-2rem))] rounded-3xl bg-[var(--color-card)] p-0 text-[var(--color-foreground)] backdrop:bg-black/50"
    >
      <div className="space-y-4 p-5">
        <div className="text-center">
          <h2 id={title} className="text-xl font-extrabold">
            {t("releaseTitle", { amount, name })}
          </h2>
          <p className="mt-1 text-sm text-[var(--color-muted-foreground)]">
            {t("releaseLead", { name, product: order.product })}
          </p>
        </div>
        <dl className="divide-y divide-[var(--color-border)] rounded-2xl border border-[var(--color-border)] px-3.5 text-sm">
          <div className="flex justify-between gap-3 py-2.5">
            <dt className="text-[var(--color-muted-foreground)]">{t("releaseOrder")}</dt>
            <dd className="truncate font-semibold">
              {order.reference} · {order.product}
            </dd>
          </div>
          {order.to ? (
            <div className="flex justify-between gap-3 py-2.5">
              <dt className="text-[var(--color-muted-foreground)]">{t("releaseTo")}</dt>
              <dd className="font-semibold">
                {order.to.bank} …{order.to.last4}
              </dd>
            </div>
          ) : null}
        </dl>
        <p className="rounded-xl bg-amber-50 px-3 py-2.5 text-xs leading-relaxed text-amber-900">{t("releaseWarning")}</p>
        <label className="relative block">
          <span className="sr-only">{t("slide", { amount })}</span>
          <span
            aria-hidden="true"
            className="pointer-events-none absolute inset-0 grid place-items-center rounded-full bg-[var(--color-brand)]/10 text-sm font-bold text-[var(--color-brand)]"
          >
            {busy ? <Loader2 className="size-4 animate-spin" /> : t("slide", { amount })}
          </span>
          <input
            type="range"
            min={0}
            max={100}
            value={slide}
            disabled={busy}
            onChange={(event) => {
              const value = Number(event.target.value);
              setSlide(value);
              if (value >= 100) onRelease();
            }}
            onPointerUp={() => {
              if (slide < 100) setSlide(0);
            }}
            className="release-slider relative h-14 w-full cursor-grab appearance-none rounded-full bg-transparent"
          />
        </label>
        <button type="button" onClick={onCancel} className="block w-full py-1 text-sm font-semibold text-[var(--color-muted-foreground)]">
          {t("notYet")}
        </button>
      </div>
    </dialog>
  );
}
