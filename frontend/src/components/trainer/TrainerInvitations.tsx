"use client";

import {ArrowRight, Loader2, UserPlus} from "lucide-react";
import {useTranslations} from "next-intl";
import {useEffect, useState} from "react";

import {Badge} from "@/components/ui/badge";
import {Button} from "@/components/ui/button";
import {Card, CardContent, CardDescription, CardHeader, CardTitle} from "@/components/ui/card";
import {acceptInvitation, getWaitingInvitations} from "@/lib/trainer-api";
import type {WaitingInvitation} from "@/lib/types";

/**
 * An invitation waiting for this account's number.
 *
 * Rendered above everything else in the trainer area, including the "create
 * your workshop" empty state. That placement is the whole point: somebody
 * invited to help at a relative's yard arrives with no listing of their own,
 * and meeting the sign-up wizard before they can accept would be the wrong way
 * round -- they would reasonably conclude the invitation never arrived.
 *
 * There is no code to type. The sign-in they have just completed already
 * proved the number, which is the only thing an invitation asks for. What it
 * does ask is that accepting be deliberate, so this is a card with a button
 * rather than something that happens to them.
 */
export function TrainerInvitations({onAccepted}: {onAccepted?: () => void}) {
  const t = useTranslations("TrainerInvitations");
  const [waiting, setWaiting] = useState<WaitingInvitation[]>([]);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    getWaitingInvitations()
      .then((data) => {
        if (live) setWaiting(data.results);
      })
      // Silent: an invitation nobody has is the ordinary case, and a failure
      // here must never stand between a trainer and their own dashboard.
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, []);

  if (waiting.length === 0) return null;

  async function accept(invite: WaitingInvitation) {
    setBusyId(invite.id);
    setError(null);
    try {
      await acceptInvitation(invite.id);
      setWaiting((rest) => rest.filter((one) => one.id !== invite.id));
      onAccepted?.();
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : t("failed"));
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="mb-6 grid gap-4">
      {waiting.map((invite) => (
        <Card key={invite.id} className="border-[var(--color-brand)] bg-[var(--color-brand-soft)]">
          <CardHeader className="gap-2">
            <Badge variant="secondary" className="w-fit">
              <UserPlus aria-hidden="true" />
              {t("label")}
            </Badge>
            <CardTitle className="text-lg leading-snug sm:text-xl">
              {t("heading", {who: invite.invited_by || t("someone"), workshop: invite.workshop})}
            </CardTitle>
            <CardDescription>
              {t("terms", {role: invite.role_label, date: invite.expires_on})}
            </CardDescription>
          </CardHeader>
          <CardContent className="grid gap-3">
            <p className="text-sm leading-6 text-[var(--color-muted-foreground)]">{t("can")}</p>
            <p className="text-sm leading-6 text-[var(--color-muted-foreground)]">{t("cannot")}</p>
            {error ? (
              <p role="alert" className="text-sm text-[var(--color-destructive)]">
                {error}
              </p>
            ) : null}
            <div className="flex flex-col gap-2 sm:flex-row">
              <Button
                variant="brand"
                onClick={() => void accept(invite)}
                disabled={busyId !== null}
                className="w-full sm:w-auto"
              >
                {busyId === invite.id ? (
                  <Loader2 aria-hidden="true" className="animate-spin" />
                ) : null}
                {t("accept")}
              </Button>
              <Button
                variant="outline"
                onClick={() => setWaiting((rest) => rest.filter((one) => one.id !== invite.id))}
                disabled={busyId !== null}
                className="w-full sm:w-auto"
              >
                {t("notNow")}
                <ArrowRight aria-hidden="true" />
              </Button>
            </div>
            {/* Kept in sight on purpose. Helping here and having a workshop of
                your own are both real, and the model allows both at once --
                somebody who cannot see this door will think accepting used up
                their chance. */}
            <p className="text-xs leading-5 text-[var(--color-muted-foreground)]">{t("ownToo")}</p>
          </CardContent>
        </Card>
      ))}
    </div>
  );
}
