"use client";

import {Check, Clock3, Loader2, LockKeyhole, MessageCircle, Phone, RotateCcw, Search, Send} from "lucide-react";
import Link from "next/link";
import {useTranslations} from "next-intl";
import {useState} from "react";

import {Badge} from "@/components/ui/badge";
import {Button} from "@/components/ui/button";
import {Card, CardContent, CardHeader, CardTitle} from "@/components/ui/card";
import {Input} from "@/components/ui/input";
import {Skeleton} from "@/components/ui/skeleton";
import {formatDate} from "@/lib/format";
import {matchesQuery} from "@/lib/trainee-progress";
import {cn} from "@/lib/utils";
import type {TrainerEnquiry} from "@/lib/types";

type Filter = "all" | "waiting" | "replied";

/** Needs-a-reply first: answering is the job. Words in "TrainerEnquiries.filters". */
const FILTERS: ReadonlyArray<Filter> = ["waiting", "all", "replied"];

/**
 * The people who asked, and a way to answer them.
 *
 * The dashboard has always counted enquiries. It never showed them: the API
 * endpoint existed and nothing called it, so an owner was told "seven people
 * asked about your courses" and given no way to find out who, or to reply.
 * That is most of the product loop missing from the one screen the workshop
 * owner actually opens.
 *
 * Replying happens in the site's own chat (/inbox/<id>): the trainee's number
 * stays theirs unless they share it, and an answer there marks the enquiry
 * replied, so the response rate is measured rather than guessed. Enquiries
 * from before the chat keep their wa.me link.
 */
export function TrainerEnquiries({
  enquiries,
  loading,
  onToggleReplied,
  chatLinks = true,
}: {
  enquiries: TrainerEnquiry[];
  loading: boolean;
  onToggleReplied: (referenceCode: string, replied: boolean) => Promise<void>;
  /** False for a school's trainer: the school's chats are the office's, and
   *  the link would open a chat they cannot read. */
  chatLinks?: boolean;
}) {
  const t = useTranslations("TrainerEnquiries");
  const [filter, setFilter] = useState<Filter>("all");
  const [query, setQuery] = useState("");
  // Per row, not one flag for the list: marking one enquiry should not freeze
  // the buttons on every other one.
  const [busy, setBusy] = useState<string | null>(null);
  const [failed, setFailed] = useState<string | null>(null);

  async function toggle(enquiry: TrainerEnquiry) {
    setBusy(enquiry.reference_code);
    setFailed(null);
    try {
      await onToggleReplied(enquiry.reference_code, !enquiry.replied);
    } catch {
      setFailed(enquiry.reference_code);
    } finally {
      setBusy(null);
    }
  }

  if (loading) {
    return (
      <div className="space-y-3" role="status" aria-busy="true">
        <span className="sr-only">{t("loading")}</span>
        {[0, 1, 2].map((n) => (
          <Skeleton key={n} className="h-36 w-full rounded-2xl" />
        ))}
      </div>
    );
  }

  if (enquiries.length === 0) {
    return (
      <Card className="border-dashed p-8 text-center">
        <span className="mx-auto grid size-12 place-items-center rounded-2xl bg-[var(--color-muted)] text-[var(--color-muted-foreground)]">
          <Send aria-hidden="true" className="size-5" />
        </span>
        <p className="mt-4 text-lg font-semibold">{t("emptyTitle")}</p>
        <p className="mx-auto mt-1 max-w-md text-sm leading-6 text-[var(--color-muted-foreground)]">
          {t("emptyBody")}
        </p>
      </Card>
    );
  }

  const waiting = enquiries.filter((enquiry) => !enquiry.replied).length;
  const counts: Record<Filter, number> = {
    all: enquiries.length,
    waiting,
    replied: enquiries.length - waiting,
  };
  const visible = enquiries.filter(
    (enquiry) =>
      (filter === "all" ||
        (filter === "waiting" && !enquiry.replied) ||
        (filter === "replied" && enquiry.replied)) &&
      matchesQuery(
        query,
        enquiry.trainee_name,
        enquiry.trainee_phone,
        enquiry.programme,
        enquiry.reference_code,
        enquiry.message,
      ),
  );

  return (
    <div className="space-y-4">
      <div className="relative">
        <Search
          aria-hidden="true"
          className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-[var(--color-muted-foreground)]"
        />
        <Input
          type="search"
          aria-label={t("searchLabel")}
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder={t("searchPlaceholder")}
          className="pl-9"
        />
      </div>

      <div className="flex gap-1.5" role="group" aria-label={t("filterLabel")}>
        {FILTERS.map((key) => (
          <button
            key={key}
            type="button"
            onClick={() => setFilter(key)}
            aria-pressed={filter === key}
            className={cn(
              "shrink-0 rounded-full border px-3 py-1.5 text-xs font-semibold transition-colors",
              filter === key
                ? "border-transparent bg-[var(--color-brand)] text-white"
                : "border-[var(--color-border)] bg-[var(--color-card)] text-[var(--color-muted-foreground)] hover:border-[var(--color-border-strong)]",
            )}
          >
            {t(`filters.${key}`)}
            <span className="ml-1.5 tabular-nums opacity-70">{counts[key]}</span>
          </button>
        ))}
      </div>

      {visible.length === 0 ? (
        <Card className="border-dashed p-6 text-center">
          <p className="font-semibold">{t("noMatchesTitle")}</p>
          <p className="mt-1 text-sm text-[var(--color-muted-foreground)]">{t("noMatchesBody")}</p>
          <Button
            type="button"
            variant="outline"
            className="mx-auto mt-4"
            onClick={() => {
              setFilter("all");
              setQuery("");
            }}
          >
            {t("clearFilters")}
          </Button>
        </Card>
      ) : (
        <ul className="grid gap-4 xl:grid-cols-2">
          {visible.map((enquiry) => (
            <li key={enquiry.reference_code}>
              <Card className="h-full">
                <CardHeader className="pb-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    {enquiry.replied ? (
                      <Badge variant="secondary">{t("filters.replied")}</Badge>
                    ) : (
                      <Badge variant="warning">
                        <Clock3 aria-hidden="true" />
                        {t("filters.waiting")}
                      </Badge>
                    )}
                    <span className="font-mono text-xs text-[var(--color-muted-foreground)]">
                      {enquiry.reference_code}
                    </span>
                  </div>
                  <CardTitle className="text-lg">
                    {enquiry.trainee_name || t("someone")}
                  </CardTitle>
                  <p className="text-sm text-[var(--color-muted-foreground)]">
                    {t("askedAbout", {
                      programme: enquiry.programme ?? t("generalEnquiry"),
                      date: formatDate(enquiry.created_at),
                    })}
                  </p>
                </CardHeader>
                <CardContent className="space-y-3 text-sm">
                  {enquiry.message ? (
                    <p className="rounded-xl bg-[var(--color-muted)]/70 p-3 leading-6">
                      “{enquiry.message}”
                    </p>
                  ) : (
                    <p className="text-[var(--color-muted-foreground)]">
                      {t("noMessage")}
                    </p>
                  )}
                  <p className="flex items-center gap-2 text-[var(--color-muted-foreground)]">
                    {enquiry.trainee_phone ? (
                      <>
                        <Phone aria-hidden="true" className="size-4" />
                        {enquiry.trainee_phone}
                      </>
                    ) : (
                      <>
                        <LockKeyhole aria-hidden="true" className="size-4" />
                        {t("numberHidden")}
                      </>
                    )}
                  </p>
                  <div className="flex flex-col gap-2 sm:flex-row">
                    {enquiry.conversation_id && !chatLinks ? (
                      <p className="flex-1 self-center text-xs leading-5 text-[var(--color-muted-foreground)]">
                        {t("officeReplies")}
                      </p>
                    ) : enquiry.conversation_id ? (
                      // Replying in the chat marks the enquiry replied by
                      // itself, at the time of the first answer.
                      <Button asChild variant="brand" className="flex-1">
                        <Link href={`/inbox/${enquiry.conversation_id}`}>
                          <MessageCircle aria-hidden="true" />
                          {t("replyInChat")}
                        </Link>
                      </Button>
                    ) : enquiry.whatsapp_url ? (
                      <Button asChild variant="brand" className="flex-1">
                        <a href={enquiry.whatsapp_url} target="_blank" rel="noopener noreferrer">
                          <MessageCircle aria-hidden="true" />
                          {t("replyWhatsApp")}
                        </a>
                      </Button>
                    ) : null}
                    {/* Separate from the reply on purpose. Opening WhatsApp
                        is not evidence of having answered, and a button that
                        marked it for you would quietly make the figure a
                        count of clicks. (An answer in the chat is evidence,
                        and marks it by itself.) */}
                    <Button
                      type="button"
                      variant="outline"
                      className="flex-1"
                      disabled={busy === enquiry.reference_code}
                      aria-pressed={enquiry.replied}
                      onClick={() => toggle(enquiry)}
                    >
                      {busy === enquiry.reference_code ? (
                        <Loader2 aria-hidden="true" className="animate-spin" />
                      ) : enquiry.replied ? (
                        <RotateCcw aria-hidden="true" />
                      ) : (
                        <Check aria-hidden="true" />
                      )}
                      {enquiry.replied ? t("markNotReplied") : t("markReplied")}
                    </Button>
                  </div>
                  {failed === enquiry.reference_code ? (
                    <p role="alert" className="text-sm text-[var(--color-warn)]">
                      {t("saveFailed")}
                    </p>
                  ) : null}
                </CardContent>
              </Card>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
