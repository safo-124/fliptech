"use client";

import {Loader2, Plus, ShieldCheck, Trash2, UserRound, Users} from "lucide-react";
import {useTranslations} from "next-intl";
import {useEffect, useState} from "react";

import {Badge} from "@/components/ui/badge";
import {Button} from "@/components/ui/button";
import {Card, CardContent, CardDescription, CardHeader} from "@/components/ui/card";
import {Input} from "@/components/ui/input";
import {Label} from "@/components/ui/label";
import {Separator} from "@/components/ui/separator";
import {
  getTrainerTeam,
  inviteColleague,
  removeTeamMember,
  withdrawInvite,
} from "@/lib/trainer-api";
import type {TrainerTeam as Team} from "@/lib/types";

/**
 * Who is on this workshop.
 *
 * A listing used to hang off one phone number: lose the SIM and the courses,
 * the shop and the enquiries went with it, since the back-office inline is
 * read-only on purpose. This is how a second person gets on.
 *
 * Owner-only, and the server agrees -- every endpoint behind this resolves the
 * workshop the caller OWNS, never one they merely manage. A manager who opens
 * the listing tab sees no People card at all rather than a card that refuses
 * them, which is the honest thing to show.
 *
 * Nothing here sends a code. The invitation waits for that number's next
 * sign-in, which already proves it.
 */
export function TrainerTeam() {
  const t = useTranslations("TrainerTeam");
  const [team, setTeam] = useState<Team | null>(null);
  const [phone, setPhone] = useState("");
  const [adding, setAdding] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    getTrainerTeam()
      .then((data) => {
        if (live) setTeam(data);
      })
      // A manager is refused (403) and somebody mid-sign-up finds nothing
      // (404). Showing no card at all is right either way: it is not theirs.
      // The dashboard also hides it, so this is the second of two answers.
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, []);

  if (!team) return null;

  async function run(work: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await work();
      setTeam(await getTrainerTeam());
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : t("failed"));
    } finally {
      setBusy(false);
    }
  }

  async function send() {
    const typed = phone.trim();
    if (!typed) return;
    await run(async () => {
      await inviteColleague(typed);
      setPhone("");
      setAdding(false);
    });
  }

  return (
    <section aria-labelledby="workshop-people-heading">
      <Card>
        <CardHeader className="flex-row items-center gap-3 pb-4 sm:px-6">
          <div className="grid size-10 shrink-0 place-items-center rounded-xl bg-[var(--color-brand-soft)] text-[var(--color-brand-strong)]">
            <Users aria-hidden="true" className="size-4" />
          </div>
          <div>
            <h2 id="workshop-people-heading" className="font-semibold">
              {t("heading")}
            </h2>
            <CardDescription>{t("lead")}</CardDescription>
          </div>
        </CardHeader>
        <Separator />
        <CardContent className="grid gap-3 pt-4 sm:px-6">
          {team.members.map((member) => (
            <div
              key={member.id}
              className="flex items-center gap-3 rounded-xl border border-[var(--color-border)] p-3"
            >
              <div className="grid size-10 shrink-0 place-items-center rounded-full bg-[var(--color-muted)] text-[var(--color-muted-foreground)]">
                {member.is_owner ? (
                  <ShieldCheck aria-hidden="true" className="size-4" />
                ) : (
                  <UserRound aria-hidden="true" className="size-4" />
                )}
              </div>
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-semibold">
                  {member.name || t("unnamed")}
                </p>
                <p className="truncate text-xs text-[var(--color-muted-foreground)]">
                  {member.phone}
                </p>
              </div>
              <Badge variant={member.is_owner ? "default" : "secondary"}>{member.role_label}</Badge>
              {member.is_owner ? null : (
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label={t("remove", {name: member.name || member.phone})}
                  disabled={busy}
                  onClick={() => void run(() => removeTeamMember(member.id))}
                >
                  <Trash2 aria-hidden="true" />
                </Button>
              )}
            </div>
          ))}

          {team.invites.map((invite) => (
            <div
              key={invite.id}
              className="flex flex-wrap items-center gap-3 rounded-xl border border-dashed border-[var(--color-border)] bg-[var(--color-muted)]/40 p-3"
            >
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-semibold">{invite.phone}</p>
                <p className="text-xs text-[var(--color-muted-foreground)]">
                  {t("waiting", {date: invite.expires_on})}
                </p>
              </div>
              <Button
                variant="outline"
                size="sm"
                disabled={busy}
                onClick={() => void run(() => withdrawInvite(invite.id))}
              >
                {t("withdraw")}
              </Button>
              <p className="w-full text-xs leading-5 text-[var(--color-muted-foreground)]">
                {t("nothingToPassOn")}
              </p>
            </div>
          ))}

          {error ? (
            <p role="alert" className="text-sm text-[var(--color-destructive)]">
              {error}
            </p>
          ) : null}

          {adding ? (
            <div className="grid gap-2 rounded-xl border border-[var(--color-border)] p-3">
              <Label htmlFor="colleague-phone">{t("phoneLabel")}</Label>
              <Input
                id="colleague-phone"
                type="tel"
                inputMode="tel"
                autoComplete="tel"
                placeholder="+233 20 111 2233"
                value={phone}
                onChange={(event) => setPhone(event.target.value)}
              />
              <p className="text-xs leading-5 text-[var(--color-muted-foreground)]">
                {t("checkTwice")}
              </p>
              <div className="flex flex-col gap-2 sm:flex-row">
                <Button variant="brand" disabled={busy || !phone.trim()} onClick={() => void send()}>
                  {busy ? <Loader2 aria-hidden="true" className="animate-spin" /> : null}
                  {t("send")}
                </Button>
                <Button
                  variant="outline"
                  disabled={busy}
                  onClick={() => {
                    setAdding(false);
                    setPhone("");
                    setError(null);
                  }}
                >
                  {t("cancel")}
                </Button>
              </div>
            </div>
          ) : (
            <Button variant="outline" onClick={() => setAdding(true)} className="w-full sm:w-auto">
              <Plus aria-hidden="true" />
              {t("invite")}
            </Button>
          )}

          <p className="text-xs leading-5 text-[var(--color-muted-foreground)]">{t("whatManager")}</p>
        </CardContent>
      </Card>
    </section>
  );
}
