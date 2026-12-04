"use client";

import { ShieldCheck } from "lucide-react";
import { useTranslations } from "next-intl";
import { useSyncExternalStore } from "react";

import { Button } from "@/components/ui/button";
import { feeSplit } from "@/lib/fee-split";
import { formatCedis } from "@/lib/format";

const KEY = "fliiptech:fee-notice-seen";

function seen(): boolean {
  try {
    return window.localStorage.getItem(KEY) === "1";
  } catch {
    return false;
  }
}

const listeners = new Set<() => void>();
function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/**
 * Under the price field: what the seller receives, the buyer protection on
 * top and what buyers see. Only where buyers pay the fee.
 */
export function FeePreview({ price, percent }: { price: string; percent: number }) {
  const t = useTranslations("SellerDashboard");
  const split = feeSplit(price, percent);
  if (!split) return null;
  return (
    <dl className="mt-2 space-y-1 rounded-xl bg-[var(--color-muted)] p-3 text-sm">
      <div className="flex justify-between gap-3 font-semibold">
        <dt>{t("feeYouReceive")}</dt>
        <dd className="tabular-nums text-[var(--color-visit)]">{formatCedis(split.yours)}</dd>
      </div>
      <div className="flex justify-between gap-3 text-[var(--color-muted-foreground)]">
        <dt>{t("feeBuyerProtection", { percent })}</dt>
        <dd className="shrink-0 whitespace-nowrap tabular-nums">+ {formatCedis(split.fee)}</dd>
      </div>
      <div className="flex justify-between gap-3 border-t border-[var(--color-border)] pt-1">
        <dt>{t("feeBuyersSee")}</dt>
        <dd className="tabular-nums font-semibold">{formatCedis(split.shown)}</dd>
      </div>
    </dl>
  );
}

/**
 * Told once: the shop keeps its full price and buyers pay buyer protection on
 * top. Dismissed for good on this browser with "Got it".
 */
export function FeeNotice({ percent, onCheck }: { percent: number; onCheck: () => void }) {
  const t = useTranslations("SellerDashboard");
  const hidden = useSyncExternalStore(subscribe, seen, () => true);
  if (hidden) return null;

  function dismiss() {
    try {
      window.localStorage.setItem(KEY, "1");
    } catch {
      // Private browsing: it shows again next visit, which is harmless.
    }
    listeners.forEach((listener) => listener());
  }

  const example = formatCedis((100 + percent).toFixed(2));
  return (
    <section className="mb-4 space-y-2.5 rounded-2xl border-2 border-[var(--color-brand)] bg-[var(--color-card)] p-4">
      <h2 className="flex items-center gap-2 text-base font-extrabold">
        <ShieldCheck aria-hidden="true" className="size-5 shrink-0 text-[var(--color-brand)]" />
        {t("feeNoticeTitle")}
      </h2>
      <p className="text-sm leading-relaxed text-[var(--color-muted-foreground)]">
        {t("feeNoticeBody", { percent, example })}
      </p>
      <div className="flex flex-wrap gap-2">
        <Button
          type="button"
          variant="brand"
          className="min-h-11"
          onClick={() => {
            onCheck();
            dismiss();
          }}
        >
          {t("feeNoticeCheck")}
        </Button>
        <Button type="button" variant="outline" className="min-h-11" onClick={dismiss}>
          {t("feeNoticeDismiss")}
        </Button>
      </div>
    </section>
  );
}
