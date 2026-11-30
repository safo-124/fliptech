"use client";

import { Flag, Loader2, MessageSquareQuote, Star } from "lucide-react";
import { useFormatter, useTranslations } from "next-intl";
import { useEffect, useState } from "react";

import { Stars } from "@/components/learn/Stars";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  getTrainerReviews,
  replyToReview,
  reportReview,
  type CentreReview,
  type CentreReviewSummary,
} from "@/lib/centre-reviews";
import { TrainerApiError } from "@/lib/trainer-fetch";

/**
 * "Your reviews" on the trainer's overview: what trainees said about the
 * centre, one public reply to each, and asking staff to look at a review
 * that breaks the rules. A review cannot be deleted from here.
 */
export function TrainerReviews() {
  const t = useTranslations("TrainerReviews");
  const [summary, setSummary] = useState<CentreReviewSummary | null>(null);
  const [reviews, setReviews] = useState<CentreReview[] | null>(null);

  useEffect(() => {
    getTrainerReviews()
      .then((found) => {
        setSummary(found.summary);
        setReviews(found.results);
      })
      .catch(() => setReviews([]));
  }, []);

  function changed(next: CentreReview) {
    setReviews((list) => (list ?? []).map((review) => (review.id === next.id ? next : review)));
  }

  return (
    <Card>
      <CardHeader className="flex-row items-center gap-3 space-y-0">
        <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-[var(--color-brand-soft)] text-[var(--color-brand-strong)]">
          <Star aria-hidden="true" className="size-4" />
        </span>
        <div>
          <CardTitle>{t("title")}</CardTitle>
          {summary?.count ? (
            <p className="mt-1 flex items-center gap-1.5 text-sm">
              <Stars value={summary.average ?? 0} size="size-3.5" />
              <b>{summary.average?.toFixed(1)}</b>
              <span className="text-[var(--color-muted-foreground)]">{t("count", { count: summary.count })}</span>
            </p>
          ) : null}
        </div>
      </CardHeader>
      <CardContent className="space-y-3">
        {reviews === null ? (
          <div className="h-20 animate-pulse rounded-xl bg-[var(--color-muted)]" aria-busy="true" />
        ) : reviews.length === 0 ? (
          <div className="rounded-xl bg-[var(--color-muted)]/60 p-5 text-center text-sm">
            <MessageSquareQuote aria-hidden="true" className="mx-auto size-7 text-[var(--color-muted-foreground)]" />
            <p className="mt-2">{t("none")}</p>
          </div>
        ) : (
          <ul className="space-y-3">
            {reviews.map((review) => (
              <Item key={review.id} review={review} onChange={changed} />
            ))}
          </ul>
        )}
        <p className="text-xs text-[var(--color-muted-foreground)]">{t("rules")}</p>
      </CardContent>
    </Card>
  );
}

function Item({ review, onChange }: { review: CentreReview; onChange: (next: CentreReview) => void }) {
  const t = useTranslations("TrainerReviews");
  const format = useFormatter();
  const [mode, setMode] = useState<"" | "reply" | "report">("");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  async function send() {
    setBusy(true);
    setProblem(null);
    try {
      onChange(mode === "reply" ? await replyToReview(review.id, text) : await reportReview(review.id, text));
      setMode("");
    } catch (error) {
      setProblem(error instanceof TrainerApiError ? error.message : t("tryAgain"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <li className="rounded-xl border border-[var(--color-border)] p-3 text-sm">
      <div className="flex items-center justify-between gap-2">
        <span className="flex items-center gap-2">
          <Stars value={review.rating} size="size-3.5" />
          <b>{review.name}</b>
        </span>
        <time dateTime={review.created_at} className="text-xs text-[var(--color-muted-foreground)]">
          {format.relativeTime(new Date(review.created_at))}
        </time>
      </div>
      {review.praise.length ? (
        <p className="mt-1.5 text-xs font-semibold text-[var(--color-muted-foreground)]">
          {review.praise.map((item) => item.label).join(" · ")}
        </p>
      ) : null}
      {review.body ? <p className="mt-1.5 whitespace-pre-line">{review.body}</p> : null}
      {review.reply && mode !== "reply" ? (
        <div className="mt-2 rounded-lg bg-[var(--color-brand-soft)]/60 p-2.5">
          <p className="text-xs font-bold text-[var(--color-brand-strong)]">{t("yourReply")}</p>
          <p className="mt-0.5 whitespace-pre-line">{review.reply}</p>
        </div>
      ) : null}
      {review.reported ? (
        <p className="mt-2 flex items-center gap-1.5 text-xs text-[var(--color-warn)]">
          <Flag aria-hidden="true" className="size-3.5" />
          {t("reported")}
        </p>
      ) : null}

      {mode ? (
        <div className="mt-2 space-y-2">
          <label htmlFor={`review-${review.id}-${mode}`} className="sr-only">
            {mode === "reply" ? t("replyLabel") : t("reportLabel")}
          </label>
          <textarea
            id={`review-${review.id}-${mode}`}
            value={text}
            onChange={(event) => setText(event.target.value)}
            rows={3}
            maxLength={mode === "reply" ? 1000 : 300}
            placeholder={mode === "reply" ? t("replyPlaceholder") : t("reportPlaceholder")}
            className="w-full rounded-lg border border-[var(--color-border)] bg-[var(--color-card)] p-2.5 text-base outline-none focus:border-[var(--color-brand)]/50"
          />
          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => void send()}
              disabled={busy || (mode === "report" && !text.trim())}
              className="inline-flex min-h-10 items-center gap-2 rounded-lg bg-[var(--color-brand)] px-4 font-bold text-white disabled:opacity-50"
            >
              {busy ? <Loader2 aria-hidden="true" className="size-4 animate-spin" /> : null}
              {mode === "reply" ? t("sendReply") : t("sendReport")}
            </button>
            <button type="button" onClick={() => setMode("")} className="min-h-10 px-3 font-semibold">
              {t("cancel")}
            </button>
          </div>
          {problem ? (
            <p role="alert" className="text-[var(--color-destructive)]">
              {problem}
            </p>
          ) : null}
        </div>
      ) : (
        <div className="mt-2 flex gap-4">
          <button
            type="button"
            onClick={() => {
              setText(review.reply);
              setMode("reply");
            }}
            className="min-h-10 font-bold text-[var(--color-brand)]"
          >
            {review.reply ? t("changeReply") : t("reply")}
          </button>
          {review.reported ? null : (
            <button
              type="button"
              onClick={() => {
                setText("");
                setMode("report");
              }}
              className="min-h-10 text-[var(--color-muted-foreground)]"
            >
              {t("report")}
            </button>
          )}
        </div>
      )}
    </li>
  );
}
