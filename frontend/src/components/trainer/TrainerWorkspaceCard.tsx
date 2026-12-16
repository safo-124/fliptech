"use client";

import {Building2, Loader2} from "lucide-react";
import {useTranslations} from "next-intl";
import {useState} from "react";

import {NativeSelect} from "@/components/ui/native-select";
import {chooseWorkspace} from "@/lib/trainer-api";
import type {TrainerSeat, TrainerWorkspace} from "@/lib/types";

/**
 * Which workshop this dashboard is showing.
 *
 * Almost always one, and then this is the plain name-and-status card that has
 * always sat at the top of the sidebar. The picker appears only for somebody
 * on two or more -- a trainer who runs their own yard and helps at a
 * relative's, which the membership model has always allowed and which nothing
 * could previously show.
 *
 * Switching reloads the page rather than threading new data through. Every
 * panel below fetches its own -- courses, videos, enquiries, the shop, the
 * people -- and a half-switched dashboard showing one workshop's courses under
 * another's name would be worse than a reload.
 */
export function TrainerWorkspaceCard({
  workspaces,
  currentId,
  name,
  statusLabel,
  role,
}: {
  workspaces: TrainerWorkspace[];
  /** The listing on screen, so the picker shows what the server resolved
   *  rather than what this component guessed. */
  currentId: number;
  name: string;
  statusLabel: string;
  role: TrainerSeat | null;
}) {
  const t = useTranslations("TrainerWorkspace");
  const [busy, setBusy] = useState(false);

  async function switchTo(id: number) {
    setBusy(true);
    try {
      await chooseWorkspace(id);
      window.location.reload();
    } catch {
      setBusy(false);
    }
  }

  return (
    <div className="grid gap-3 rounded-2xl border border-[var(--color-border)] bg-[var(--color-card)] p-4 shadow-[var(--shadow-card)]">
      <div className="flex items-center gap-3">
        <span className="grid size-11 shrink-0 place-items-center rounded-xl bg-[var(--color-brand-soft)] text-[var(--color-brand-strong)]">
          {busy ? (
            <Loader2 aria-hidden="true" className="size-5 animate-spin" />
          ) : (
            <Building2 aria-hidden="true" className="size-5" />
          )}
        </span>
        <div className="min-w-0">
          <p className="truncate text-sm font-bold leading-5">{name}</p>
          <p className="truncate text-xs text-[var(--color-muted-foreground)]">
            {/* A manager still wants to know whether the listing is live;
                what they also need is that this one is not theirs. */}
            {role === "manager" ? `${t("asManager")} · ${statusLabel}` : statusLabel}
          </p>
        </div>
      </div>

      {workspaces.length > 1 ? (
        <>
          <label className="sr-only" htmlFor="trainer-workspace">
            {t("label")}
          </label>
          <NativeSelect
            id="trainer-workspace"
            className="h-10"
            value={String(currentId)}
            disabled={busy}
            onChange={(event) => void switchTo(Number(event.target.value))}
          >
            {workspaces.map((space) => (
              <option key={space.id} value={space.id}>
                {space.role === "manager" ? t("managedOption", {name: space.name}) : space.name}
              </option>
            ))}
          </NativeSelect>
        </>
      ) : null}
    </div>
  );
}
