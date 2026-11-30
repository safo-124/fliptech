"use client";

import { BadgeCheck, Loader2, LogIn, MessageSquareQuote, Star } from "lucide-react";
import { useFormatter, useTranslations } from "next-intl";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { StarPicker, Stars } from "@/components/learn/Stars";
import {
  getCentreReviews,
  sendCentreReview,
  type CentreReview,
  type CentreReviewPage,
} from "@/lib/centre-reviews";
import { openSignIn, SESSION_CHANGED } from "@/lib/sign-in";
import { TrainerApiError } from "@/lib/trainer-fetch";
import { cn } from "@/lib/utils";

/**
 * "What trainees say" on a training centre's page: the average, how the
 * stars spread, what trainees mention most, the reviews with the centre's
 * replies, and writing your own once you contacted the centre through
 * Fliiptech a week ago (the server decides; see providers/centre_reviews.py).
 */
export function CentreReviews({ providerId, centreName }: { providerId: number; centreName: string }) {
  const t = useTranslations("CentreReviews");
  const [page, setPage] = useState<CentreReviewPage | null>(null);
  const [failed, setFailed] = useState(false);
  const [more, setMore] = useState(false);

  const load = useCallback(() => {
    getCentreReviews(providerId)
      .then((found) => {
        setPage(found);
        setFailed(false);
      })
      .catch(() => setFailed(true));
  }, [providerId]);

  useEffect(() => {
    load();
    window.addEventListener(SESSION_CHANGED, load);
    return () => window.removeEventListener(SESSION_CHANGED, load);
  }, [load]);

  async function loadMore() {
    if (!page?.next_offset) return;
    setMore(true);
    try {
      const next = await getCentreReviews(providerId, page.next_offset);
      setPage({ ...page, results: [...page.results, ...next.results], next_offset: next.next_offset });
    } finally {
      setMore(false);
    }
  }

  return (
    <section id="reviews" aria-labelledby="reviews-heading" className="scroll-mt-28 lg:order-1">
      <h2 id="reviews-heading" className="text-2xl font-bold tracking-tight">
        {t("title")}
      </h2>
      {page === null ? (
        failed ? (
          <p className="mt-3 text-sm text-[var(--color-muted-foreground)]">{t("loadFailed")}</p>
        ) : (
          <div className="mt-4 h-32 animate-pulse rounded-2xl bg-[var(--color-muted)]" aria-busy="true" />
        )
      ) : (
        <div className="mt-4 space-y-5">
          <Summary page={page} />
          <Write page={page} providerId={providerId} centreName={centreName} onSaved={load} />
          {page.results.length === 0 ? (
            <div className="rounded-2xl bg-[var(--color-muted)]/60 p-6 text-center">
              <MessageSquareQuote aria-hidden="true" className="mx-auto size-8 text-[var(--color-muted-foreground)]" />
              <p className="mt-2 text-sm font-semibold">{t("none")}</p>
            </div>
          ) : (
            <ul className="space-y-3">
              {page.results.map((review) => (
                <ReviewItem key={review.id} review={review} />
              ))}
            </ul>
          )}
          {page.next_offset ? (
            <button
              type="button"
              onClick={() => void loadMore()}
              disabled={more}
              className="mx-auto flex min-h-11 items-center gap-2 rounded-xl border border-[var(--color-border)] bg-[var(--color-card)] px-5 text-sm font-bold"
            >
              {more ? <Loader2 aria-hidden="true" className="size-4 animate-spin" /> : null}
              {t("seeMore")}
            </button>
          ) : null}
        </div>
      )}
    </section>
  );
}

function Summary({ page }: { page: CentreReviewPage }) {
  const t = useTranslations("CentreReviews");
  const { summary } = page;
  if (!summary.count) return null;
  return (
    <div className="grid gap-5 rounded-2xl border border-[var(--color-border)] bg-[var(--color-card)] p-5 sm:grid-cols-[auto_1fr] sm:items-center">
      <div className="text-center sm:pr-6 sm:text-left">
        <p className="text-5xl font-extrabold tracking-tight">{summary.average?.toFixed(1)}</p>
        <Stars value={summary.average ?? 0} label={t("ratingLabel", { rating: summary.average ?? 0 })} />
        <p className="mt-1 text-xs text-[var(--color-muted-foreground)]">{t("count", { count: summary.count })}</p>
      </div>
      <div className="space-y-4">
        <ul className="space-y-1.5">
          {["5", "4", "3", "2", "1"].map((stars) => {
            const n = summary.spread[stars] ?? 0;
            return (
              <li key={stars} className="flex items-center gap-2 text-xs">
                <span className="w-3 font-bold tabular-nums">{stars}</span>
                <Star aria-hidden="true" className="size-3 text-[var(--color-muted-foreground)]" />
                <span className="h-2 flex-1 overflow-hidden rounded-full bg-[var(--color-muted)]">
                  <span
                    className="block h-full rounded-full bg-[var(--color-warn)]"
                    style={{ width: `${(n / summary.count) * 100}%` }}
                  />
                </span>
                <span className="w-6 text-right tabular-nums text-[var(--color-muted-foreground)]">{n}</span>
              </li>
            );
          })}
        </ul>
        {summary.praise.length ? (
          <div>
            <p className="text-xs font-bold">{t("oftenMention")}</p>
            <ul className="mt-1.5 flex flex-wrap gap-1.5">
              {summary.praise.map((item) => (
                <li
                  key={item.key}
                  className="rounded-full border border-[var(--color-border)] px-2.5 py-1 text-xs font-semibold"
                >
                  {item.label} · {item.count}
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </div>
    </div>
  );
}

function Write({
  page,
  providerId,
  centreName,
  onSaved,
}: {
  page: CentreReviewPage;
  providerId: number;
  centreName: string;
  onSaved: () => void;
}) {
  const t = useTranslations("CentreReviews");
  const format = useFormatter();
  const mine = page.mine;
  const [open, setOpen] = useState(false);
  const [rating, setRating] = useState(mine?.rating ?? 0);
  const [praise, setPraise] = useState<string[]>(mine?.praise.map((item) => item.key) ?? []);
  const [body, setBody] = useState(mine?.body ?? "");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [thanks, setThanks] = useState(false);
  const names = [t("star1"), t("star2"), t("star3"), t("star4"), t("star5")];

  if (!page.may_review) {
    if (page.reason === "sign_in") {
      return (
        <button
          type="button"
          onClick={() => void openSignIn({ reason: t("signInReason") })}
          className="inline-flex min-h-11 items-center gap-2 rounded-xl border border-[var(--color-border)] bg-[var(--color-card)] px-4 text-sm font-bold"
        >
          <LogIn aria-hidden="true" className="size-4" />
          {t("signInToReview")}
        </button>
      );
    }
    return (
      <p className="rounded-xl bg-[var(--color-muted)]/60 px-4 py-3 text-sm text-[var(--color-muted-foreground)]">
        {page.reason === "too_soon" && page.ready_on
          ? t("readyOn", { date: format.dateTime(new Date(page.ready_on), { day: "numeric", month: "long" }) })
          : page.reason_text}
      </p>
    );
  }

  if (!open) {
    return (
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="inline-flex min-h-11 items-center gap-2 rounded-xl border border-[var(--color-border)] bg-[var(--color-card)] px-4 text-sm font-bold"
      >
        <Star aria-hidden="true" className="size-4 fill-[var(--color-warn)] text-[var(--color-warn)]" />
        {mine ? t("editReview") : t("writeReview")}
      </button>
    );
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!rating) return;
    setBusy(true);
    setProblem(null);
    try {
      await sendCentreReview(providerId, { rating, praise, body });
      setThanks(true);
      setOpen(false);
      onSaved();
    } catch (error) {
      setProblem(error instanceof TrainerApiError ? error.message : t("tryAgain"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="rounded-2xl border border-[var(--color-brand)]/20 bg-[var(--color-brand-soft)]/50 p-4">
      <p className="text-sm text-[var(--color-muted-foreground)]">{centreName}</p>
      <p className="text-lg font-bold">{t("howWas")}</p>
      <div className="mt-2">
        <StarPicker value={rating} onChange={setRating} label={t("yourRating")} names={names} />
      </div>
      <fieldset className="mt-3">
        <legend className="text-sm font-bold">
          {t("whatGood")} <span className="font-normal text-[var(--color-muted-foreground)]">{t("tapAny")}</span>
        </legend>
        <div className="mt-2 flex flex-wrap gap-2">
          {page.praise_options.map((option) => {
            const on = praise.includes(option.key);
            return (
              <button
                key={option.key}
                type="button"
                aria-pressed={on}
                onClick={() =>
                  setPraise((now) => (on ? now.filter((key) => key !== option.key) : [...now, option.key]))
                }
                className={cn(
                  "min-h-10 rounded-full border-2 px-3 text-sm font-semibold",
                  on
                    ? "border-[var(--color-brand)] bg-[var(--color-brand-soft)] text-[var(--color-brand-strong)]"
                    : "border-[var(--color-border)] bg-[var(--color-card)]",
                )}
              >
                {option.label}
              </button>
            );
          })}
        </div>
      </fieldset>
      <label htmlFor="centre-review-body" className="mt-3 block text-sm font-bold">
        {t("tellMore")} <span className="font-normal text-[var(--color-muted-foreground)]">{t("optional")}</span>
      </label>
      <textarea
        id="centre-review-body"
        value={body}
        onChange={(event) => setBody(event.target.value)}
        rows={3}
        maxLength={1000}
        className="mt-1.5 w-full rounded-xl border border-[var(--color-border)] bg-[var(--color-card)] p-3 text-base outline-none focus:border-[var(--color-brand)]/50"
      />
      <p className="mt-1 text-xs text-[var(--color-muted-foreground)]">{t("privacy")}</p>
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <button
          type="submit"
          disabled={busy || !rating}
          className="inline-flex min-h-11 items-center gap-2 rounded-xl bg-[var(--color-brand)] px-5 text-sm font-bold text-white hover:bg-[var(--color-brand-strong)] disabled:opacity-50"
        >
          {busy ? <Loader2 aria-hidden="true" className="size-4 animate-spin" /> : null}
          {t("post")}
        </button>
        <button type="button" onClick={() => setOpen(false)} className="min-h-11 px-3 text-sm font-semibold">
          {t("cancel")}
        </button>
        {thanks ? (
          <span role="status" className="text-sm font-semibold text-[var(--color-visit)]">
            {t("thanks")}
          </span>
        ) : null}
      </div>
      {problem ? (
        <p role="alert" className="mt-2 text-sm text-[var(--color-destructive)]">
          {problem}
        </p>
      ) : null}
    </form>
  );
}

function ReviewItem({ review }: { review: CentreReview }) {
  const t = useTranslations("CentreReviews");
  const format = useFormatter();
  return (
    <li className="rounded-2xl border border-[var(--color-border)] bg-[var(--color-card)] p-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-sm font-bold">{review.name}</p>
          <div className="mt-1 flex flex-wrap items-center gap-2">
            <Stars value={review.rating} size="size-3.5" label={t("ratingLabel", { rating: review.rating })} />
            {review.via_fliiptech ? (
              <span className="inline-flex items-center gap-1 rounded-full bg-[var(--color-brand-soft)] px-2 py-0.5 text-xs font-semibold text-[var(--color-brand-strong)]">
                <BadgeCheck aria-hidden="true" className="size-3.5" />
                {t("viaFliiptech")}
              </span>
            ) : null}
          </div>
        </div>
        <time dateTime={review.created_at} className="shrink-0 text-xs text-[var(--color-muted-foreground)]">
          {format.relativeTime(new Date(review.created_at))}
        </time>
      </div>
      {review.praise.length ? (
        <p className="mt-2 text-xs font-semibold text-[var(--color-muted-foreground)]">
          {review.praise.map((item) => item.label).join(" · ")}
        </p>
      ) : null}
      {review.body ? <p className="mt-2 whitespace-pre-line break-words text-sm leading-relaxed">{review.body}</p> : null}
      {review.reply ? (
        <div className="mt-3 rounded-xl bg-[var(--color-brand-soft)]/60 p-3">
          <p className="text-xs font-bold text-[var(--color-brand-strong)]">{t("replyFromCentre")}</p>
          <p className="mt-1 whitespace-pre-line text-sm">{review.reply}</p>
        </div>
      ) : null}
    </li>
  );
}
