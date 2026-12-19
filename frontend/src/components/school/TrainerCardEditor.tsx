"use client";

import {Camera, IdCard, Loader2, Trash2, UserRound} from "lucide-react";
import {useTranslations} from "next-intl";
import {useEffect, useRef, useState} from "react";

import {SectionCard} from "@/components/school/SchoolParts";
import {Button} from "@/components/ui/button";
import {Input} from "@/components/ui/input";
import {Label} from "@/components/ui/label";
import {Skeleton} from "@/components/ui/skeleton";
import {Textarea} from "@/components/ui/textarea";
import {
  deleteTrainerCardPhoto,
  getTrainerCard,
  saveTrainerCard,
  uploadTrainerCardPhoto,
} from "@/lib/trainer-api";
import type {TrainerCard} from "@/lib/types";

const BIO_LIMIT = 300;

/** The small card shown on a school's course page: "Taught by". */
export function TrainerCardPreview({card}: {card: Pick<TrainerCard, "name" | "bio" | "photo_url">}) {
  const t = useTranslations("SchoolDashboard.card");
  return (
    <div className="flex items-start gap-3 rounded-2xl border border-[var(--color-border)] bg-[var(--color-card)] p-4">
      {card.photo_url ? (
        // eslint-disable-next-line @next/next/no-img-element -- a user upload on the API origin
        <img src={card.photo_url} alt="" className="size-14 shrink-0 rounded-full object-cover" />
      ) : (
        <div className="grid size-14 shrink-0 place-items-center rounded-full bg-[var(--color-muted)] text-[var(--color-muted-foreground)]">
          <UserRound aria-hidden="true" className="size-6" />
        </div>
      )}
      <div className="min-w-0">
        <p className="text-xs font-semibold uppercase tracking-[0.08em] text-[var(--color-muted-foreground)]">
          {t("taughtBy")}
        </p>
        <p className="font-semibold">{card.name || "—"}</p>
        {card.bio ? <p className="mt-0.5 text-sm leading-6 text-[var(--color-muted-foreground)]">{card.bio}</p> : null}
      </div>
    </div>
  );
}

/**
 * A trainer's own card: their name, a line about them and a photo.
 *
 * The person's, not the school's -- it goes with them to the next school. The
 * school decides only whether it is shown on its courses.
 */
export function TrainerCardEditor() {
  const t = useTranslations("SchoolDashboard.card");
  const [card, setCard] = useState<TrainerCard | null>(null);
  const [name, setName] = useState("");
  const [bio, setBio] = useState("");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    let live = true;
    getTrainerCard()
      .then((loaded) => {
        if (!live) return;
        setCard(loaded);
        setName(loaded.name);
        setBio(loaded.bio);
      })
      .catch((problem) => {
        if (live) setError(problem instanceof Error ? problem.message : t("failed"));
      });
    return () => {
      live = false;
    };
  }, [t]);

  async function run(work: () => Promise<TrainerCard>, done?: string) {
    setBusy(true);
    setError(null);
    setNote(null);
    try {
      const saved = await work();
      setCard(saved);
      setName(saved.name);
      setBio(saved.bio);
      if (done) setNote(done);
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : t("failed"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <SectionCard id="trainer-card-heading" icon={IdCard} title={t("heading")} lead={t("lead")}>
      {!card ? (
        error ? (
          <p role="alert" className="text-sm text-[var(--color-destructive)]">{error}</p>
        ) : (
          <Skeleton className="h-40 w-full rounded-xl" />
        )
      ) : (
        <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_18rem]">
          <form
            className="grid gap-4"
            onSubmit={(event) => {
              event.preventDefault();
              const body: {full_name?: string; bio: string} = {bio};
              if (card.name_editable && name.trim()) body.full_name = name.trim();
              void run(() => saveTrainerCard(body), t("saved"));
            }}
          >
            <div className="grid gap-1.5">
              <Label htmlFor="trainer-card-name">{t("name")}</Label>
              <Input
                id="trainer-card-name"
                value={name}
                maxLength={200}
                autoComplete="name"
                disabled={!card.name_editable}
                onChange={(event) => setName(event.target.value)}
              />
              {card.name_editable ? null : (
                <p className="text-xs text-[var(--color-muted-foreground)]">{t("nameLocked")}</p>
              )}
            </div>
            <div className="grid gap-1.5">
              <Label htmlFor="trainer-card-bio">{t("bio")}</Label>
              <Textarea
                id="trainer-card-bio"
                value={bio}
                maxLength={BIO_LIMIT}
                rows={3}
                placeholder={t("bioPlaceholder")}
                onChange={(event) => setBio(event.target.value)}
              />
              <p className="flex justify-between gap-3 text-xs text-[var(--color-muted-foreground)]">
                <span>{t("bioHint")}</span>
                <span className="tabular-nums">{bio.length}/{BIO_LIMIT}</span>
              </p>
            </div>
            <div className="grid gap-1.5">
              <span className="text-sm font-medium">{t("photo")}</span>
              <p className="text-xs text-[var(--color-muted-foreground)]">{t("photoHint")}</p>
              <input
                ref={fileInput}
                type="file"
                accept="image/*"
                className="sr-only"
                aria-label={t("choosePhoto")}
                onChange={(event) => {
                  const file = event.target.files?.[0];
                  event.target.value = "";
                  if (file) void run(() => uploadTrainerCardPhoto(file));
                }}
              />
              <div className="flex flex-wrap gap-2">
                <Button type="button" variant="outline" disabled={busy} onClick={() => fileInput.current?.click()}>
                  <Camera aria-hidden="true" />
                  {t("choosePhoto")}
                </Button>
                {card.photo_url ? (
                  <Button type="button" variant="ghost" disabled={busy} onClick={() => void run(deleteTrainerCardPhoto)}>
                    <Trash2 aria-hidden="true" />
                    {t("removePhoto")}
                  </Button>
                ) : null}
              </div>
            </div>
            {error ? (
              <p role="alert" className="text-sm text-[var(--color-destructive)]">{error}</p>
            ) : null}
            {note ? <p className="text-sm text-[var(--color-visit)]">{note}</p> : null}
            <Button type="submit" variant="brand" disabled={busy} className="w-full sm:w-auto sm:justify-self-start">
              {busy ? <Loader2 aria-hidden="true" className="animate-spin" /> : null}
              {t("save")}
            </Button>
          </form>
          <div className="grid content-start gap-2">
            <p className="text-xs font-semibold uppercase tracking-[0.08em] text-[var(--color-muted-foreground)]">
              {t("preview")}
            </p>
            <TrainerCardPreview card={{name, bio, photo_url: card.photo_url}} />
          </div>
        </div>
      )}
    </SectionCard>
  );
}
