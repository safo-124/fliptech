"use client";

import { BookOpen, Copy, Eye, EyeOff, Loader2, Pencil, Plus, PlayCircle, Store, X } from "lucide-react";
import { useFormatter, useTranslations } from "next-intl";
import { useEffect, useState, type FormEvent } from "react";

import { OTHER_TRADE, TradeOptions } from "@/components/TradeOptions";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/native-select";
import { formatDuration, formatFee } from "@/lib/format";
import { choicesWith } from "@/lib/trade-choices";
import { getTrainerReferenceData } from "@/lib/trainer-api";
import {
  addCourse,
  copyCourse,
  getTrainerCourses,
  saveCourse,
  showCourse,
  type CourseInput,
  type TrainerCourse,
  type TrainerCourses as CourseList,
  type OnlineCourse,
  addOnlineCourse,
  showOnlineCourse,
} from "@/lib/trainer-courses";
import { TrainerApiError } from "@/lib/trainer-fetch";
import type { Trade } from "@/lib/types";
import { cn } from "@/lib/utils";

const WEEKS_PER_MONTH = 4;

/**
 * "Your courses" on the trainer's Listing tab: every course the centre
 * teaches, each with its fee, length and start dates; Edit, Copy (an evening
 * or weekend group) and Pause (hidden from trainees, enquiries and reviews
 * kept). "Add a course" asks how it is taught: at the workshop here, online
 * on the Videos tab.
 */
export function TrainerCourses({ onVideos }: { onVideos: () => void }) {
  const t = useTranslations("TrainerCourses");
  const [list, setList] = useState<CourseList | null>(null);
  const [trades, setTrades] = useState<{ choices: Trade[]; all: Trade[] }>({ choices: [], all: [] });
  const [editing, setEditing] = useState<TrainerCourse | "new" | "choose" | "online" | null>(null);
  const [busy, setBusy] = useState<number | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  // A copy is made paused; saving it from the form puts it on show.
  const [copyId, setCopyId] = useState<number | null>(null);

  useEffect(() => {
    getTrainerCourses()
      .then(setList)
      .catch((reason) => setProblem(reason instanceof Error ? reason.message : t("loadFailed")));
    getTrainerReferenceData()
      .then((reference) => setTrades({ choices: reference.trades, all: reference.allTrades }))
      .catch(() => {});
  }, [t]);

  function replace(course: TrainerCourse) {
    setList((now) => {
      if (!now) return now;
      const found = now.results.some((item) => item.id === course.id);
      return {
        ...now,
        results: found ? now.results.map((item) => (item.id === course.id ? course : item)) : [...now.results, course],
      };
    });
  }

  async function act(id: number, action: () => Promise<TrainerCourse>, then?: (course: TrainerCourse) => void) {
    setBusy(id);
    setProblem(null);
    try {
      const course = await action();
      replace(course);
      then?.(course);
    } catch (reason) {
      setProblem(reason instanceof Error ? reason.message : t("failed"));
    }
    setBusy(null);
  }

  const editable = list?.editable ?? false;
  const active = list?.results.filter((course) => course.is_active) ?? [];
  const paused = list?.results.filter((course) => !course.is_active) ?? [];

  return (
    <section aria-labelledby="your-courses-heading" id="courses" className="scroll-mt-28">
      <Card>
        <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-3 space-y-0 sm:px-6">
          <div className="flex items-start gap-3">
            <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-[var(--color-brand-soft)] text-[var(--color-brand-strong)]">
              <BookOpen aria-hidden="true" className="size-4" />
            </span>
            <div>
              <CardTitle id="your-courses-heading">{t("title")}</CardTitle>
              <p className="mt-1 text-sm text-[var(--color-muted-foreground)]">{t("lead")}</p>
            </div>
          </div>
          {editable && editing === null ? (
            <Button type="button" variant="brand" className="min-h-11 w-auto justify-self-start" onClick={() => setEditing("choose")}>
              <Plus aria-hidden="true" />
              {t("add")}
            </Button>
          ) : null}
        </CardHeader>
        <CardContent className="space-y-3 sm:px-6">
          {problem ? (
            <p role="alert" className="rounded-lg bg-[var(--color-destructive)]/10 px-3 py-2 text-sm text-[var(--color-destructive)]">
              {problem}
            </p>
          ) : null}
          {list && !editable ? (
            <p className="rounded-lg bg-[var(--color-muted)] px-3 py-2 text-sm">{t("locked")}</p>
          ) : null}

          {editing === "choose" ? (
            <HowTaught
              onWorkshop={() => setEditing("new")}
              onVideos={() => setEditing("online")}
              onCancel={() => setEditing(null)}
            />
          ) : null}
          {editing === "online" ? <OnlineCourseForm onCancel={() => setEditing(null)} /> : null}
          {editing === "new" || (editing && typeof editing === "object") ? (
            <CourseForm
              course={editing === "new" ? null : editing}
              showOnSave={editing !== "new" && editing.id === copyId}
              trades={trades}
              onCancel={() => setEditing(null)}
              onSaved={(course) => {
                replace(course);
                setEditing(null);
              }}
            />
          ) : null}

          {list?.online.length ? (
            <ul className="space-y-3">
              {list.online.map((course) => (
                <OnlineCard
                  key={course.id}
                  course={course}
                  editable={editable}
                  onChanged={(next) =>
                    setList((now) =>
                      now ? { ...now, online: now.online.map((item) => (item.id === next.id ? next : item)) } : now,
                    )
                  }
                  onVideos={onVideos}
                />
              ))}
            </ul>
          ) : null}
          {list === null ? (
            problem ? null : <div className="h-24 animate-pulse rounded-xl bg-[var(--color-muted)]" aria-busy="true" />
          ) : list.results.length === 0 && list.online.length === 0 ? (
            <p className="rounded-xl bg-[var(--color-muted)]/60 p-5 text-center text-sm">{t("none")}</p>
          ) : (
            <ul className="space-y-3">
              {[...active, ...paused].map((course) => (
                <CourseCard
                  key={course.id}
                  course={course}
                  editable={editable}
                  busy={busy === course.id}
                  onEdit={() => setEditing(course)}
                  onCopy={() =>
                    void act(course.id, () => copyCourse(course.id), (copy) => {
                      setCopyId(copy.id);
                      setEditing(copy);
                    })
                  }
                  onShow={(shown) => void act(course.id, () => showCourse(course.id, shown))}
                />
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </section>
  );
}

function HowTaught({ onWorkshop, onVideos, onCancel }: { onWorkshop: () => void; onVideos: () => void; onCancel: () => void }) {
  const t = useTranslations("TrainerCourses");
  const option =
    "flex w-full items-start gap-3 rounded-xl border-2 border-[var(--color-border)] bg-[var(--color-card)] p-3 text-left hover:border-[var(--color-brand)]/50";
  return (
    <div className="rounded-2xl border border-[var(--color-brand)]/20 bg-[var(--color-brand-soft)]/40 p-4">
      <p className="text-lg font-bold">{t("howTaught")}</p>
      <div className="mt-3 grid gap-2 sm:grid-cols-2">
        <button type="button" onClick={onWorkshop} className={option}>
          <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-[var(--color-muted)]">
            <Store aria-hidden="true" className="size-5" />
          </span>
          <span>
            <span className="block font-bold">{t("atWorkshop")}</span>
            <span className="block text-sm text-[var(--color-muted-foreground)]">{t("atWorkshopBody")}</span>
          </span>
        </button>
        <button type="button" onClick={onVideos} className={option}>
          <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-[var(--color-brand-soft)]">
            <PlayCircle aria-hidden="true" className="size-5 text-[var(--color-brand)]" />
          </span>
          <span>
            <span className="block font-bold">{t("online")}</span>
            <span className="block text-sm text-[var(--color-muted-foreground)]">{t("onlineBody")}</span>
          </span>
        </button>
      </div>
      <Button type="button" variant="ghost" className="mt-2 min-h-11" onClick={onCancel}>
        {t("cancel")}
      </Button>
    </div>
  );
}

function CourseCard({
  course,
  editable,
  busy,
  onEdit,
  onCopy,
  onShow,
}: {
  course: TrainerCourse;
  editable: boolean;
  busy: boolean;
  onEdit: () => void;
  onCopy: () => void;
  onShow: (shown: boolean) => void;
}) {
  const t = useTranslations("TrainerCourses");
  const tFormat = useTranslations("Format");
  const format = useFormatter();
  const dates = course.dates.map((date) => format.dateTime(new Date(date.start_date), { day: "numeric", month: "short" }));
  const places = course.dates[0]?.places_remaining;
  return (
    <li
      className={cn(
        "rounded-xl border border-[var(--color-border)] bg-[var(--color-card)] p-4",
        !course.is_active && "opacity-70",
      )}
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <span
            className={cn(
              "inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-bold",
              course.is_active ? "bg-[var(--color-muted)]" : "bg-[var(--color-muted)] text-[var(--color-muted-foreground)]",
            )}
          >
            {course.is_active ? <Store aria-hidden="true" className="size-3.5" /> : <EyeOff aria-hidden="true" className="size-3.5" />}
            {course.is_active ? t("atWorkshop") : t("paused")}
          </span>
          <p className="mt-1.5 text-base font-extrabold">{course.title}</p>
          <p className="text-sm text-[var(--color-muted-foreground)]">
            {course.trade_other || course.trade.name}
            {course.weekly_schedule ? ` · ${course.weekly_schedule}` : ""}
          </p>
        </div>
        {editable ? (
          <div className="flex flex-wrap gap-2">
            <Button type="button" variant="outline" size="sm" className="min-h-10" onClick={onEdit} disabled={busy}>
              <Pencil aria-hidden="true" />
              {t("edit")}
            </Button>
            <Button type="button" variant="outline" size="sm" className="min-h-10" onClick={onCopy} disabled={busy}>
              <Copy aria-hidden="true" />
              {t("copy")}
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="min-h-10"
              onClick={() => onShow(!course.is_active)}
              disabled={busy}
            >
              {busy ? (
                <Loader2 aria-hidden="true" className="animate-spin" />
              ) : course.is_active ? (
                <EyeOff aria-hidden="true" />
              ) : (
                <Eye aria-hidden="true" />
              )}
              {course.is_active ? t("pause") : t("showAgain")}
            </Button>
          </div>
        ) : null}
      </div>
      {course.is_active ? (
        <dl className="mt-3 flex flex-wrap gap-x-6 gap-y-2 text-sm">
          <div>
            <dt className="text-[var(--color-muted-foreground)]">{t("fee")}</dt>
            <dd className="font-bold">{formatFee(course.fee, tFormat)}</dd>
          </div>
          <div>
            <dt className="text-[var(--color-muted-foreground)]">{t("length")}</dt>
            <dd className="font-bold">{formatDuration(course.duration_weeks, tFormat)}</dd>
          </div>
          <div>
            <dt className="text-[var(--color-muted-foreground)]">{t("nextStart")}</dt>
            <dd className="font-bold text-[var(--color-visit)]">{dates.length ? dates.join(" · ") : "—"}</dd>
          </div>
          {places != null ? (
            <div>
              <dt className="text-[var(--color-muted-foreground)]">{t("places")}</dt>
              <dd className="font-bold">{t("placesLeft", { count: places })}</dd>
            </div>
          ) : null}
        </dl>
      ) : (
        <p className="mt-2 text-sm text-[var(--color-muted-foreground)]">{t("pausedBody")}</p>
      )}
      {course.needs_date ? (
        <p className="mt-3 rounded-lg bg-[var(--color-warn-bg)] px-3 py-2 text-sm font-semibold text-[var(--color-warn)]">
          {t("needsDate")}{" "}
          {editable ? (
            <button type="button" onClick={onEdit} className="underline underline-offset-2">
              {t("addDate")}
            </button>
          ) : null}
        </p>
      ) : null}
    </li>
  );
}

function initial(course: TrainerCourse | null): CourseInput {
  if (!course) {
    return {
      trade_id: null,
      trade_other: "",
      title: "",
      fee: "",
      duration_weeks: 0,
      hours_per_week: null,
      weekly_schedule: "",
      capacity: null,
      instalments_allowed: false,
      instalment_count: null,
      instalment_deposit_percent: null,
      instalment_interval: "",
      instalment_note: "",
      fee_includes_tools: false,
      fee_includes_materials: false,
      fee_includes_ppe: false,
      fee_includes_certificate: false,
      certificate_awarded: "",
      extra_costs: null,
      extra_costs_note: "",
      dates: [],
    };
  }
  return {
    trade_id: course.trade_other ? null : course.trade.id,
    trade_other: course.trade_other,
    title: course.title,
    fee: course.fee,
    duration_weeks: course.duration_weeks,
    hours_per_week: course.hours_per_week,
    weekly_schedule: course.weekly_schedule,
    capacity: course.capacity,
    instalments_allowed: course.instalments_allowed,
    instalment_count: course.instalment_count,
    instalment_deposit_percent: course.instalment_deposit_percent,
    instalment_interval: course.instalment_interval,
    instalment_note: course.instalment_note,
    fee_includes_tools: course.fee_includes_tools,
    fee_includes_materials: course.fee_includes_materials,
    fee_includes_ppe: course.fee_includes_ppe,
    fee_includes_certificate: course.fee_includes_certificate,
    certificate_awarded: course.certificate_awarded,
    extra_costs: course.extra_costs,
    extra_costs_note: course.extra_costs_note,
    dates: course.dates.map((date) => date.start_date),
  };
}

function CourseForm({
  course,
  showOnSave,
  trades,
  onCancel,
  onSaved,
}: {
  course: TrainerCourse | null;
  /** A fresh copy: saving it shows it. */
  showOnSave?: boolean;
  trades: { choices: Trade[]; all: Trade[] };
  onCancel: () => void;
  onSaved: (course: TrainerCourse) => void;
}) {
  const t = useTranslations("TrainerCourses");
  const tWizard = useTranslations("TrainerJoinWizard");
  const format = useFormatter();
  const [form, setForm] = useState<CourseInput>(() => initial(course));
  const [trade, setTrade] = useState<string>(course ? (course.trade_other ? OTHER_TRADE : String(course.trade.id)) : "");
  const [lengthValue, setLengthValue] = useState(() =>
    course ? String(course.duration_weeks % WEEKS_PER_MONTH === 0 ? course.duration_weeks / WEEKS_PER_MONTH : course.duration_weeks) : "",
  );
  const [lengthUnit, setLengthUnit] = useState<"weeks" | "months">(() =>
    course && course.duration_weeks % WEEKS_PER_MONTH !== 0 ? "weeks" : "months",
  );
  const [newDate, setNewDate] = useState("");
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [tomorrow] = useState(() => new Date(Date.now() + 86_400_000).toISOString().slice(0, 10));

  function set<K extends keyof CourseInput>(key: K, value: CourseInput[K]) {
    setForm((now) => ({ ...now, [key]: value }));
  }

  function addDate() {
    if (!newDate || form.dates.includes(newDate)) return;
    set("dates", [...form.dates, newDate].sort());
    setNewDate("");
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setErrors({});
    const amount = Number(lengthValue);
    const input: CourseInput = {
      ...form,
      trade_id: trade && trade !== OTHER_TRADE ? Number(trade) : null,
      trade_other: trade === OTHER_TRADE ? form.trade_other : "",
      duration_weeks: lengthUnit === "months" ? amount * WEEKS_PER_MONTH : amount,
      // A date typed but not yet added with the button still counts.
      dates: newDate && !form.dates.includes(newDate) ? [...form.dates, newDate].sort() : form.dates,
    };
    try {
      let saved = course ? await saveCourse(course.id, input) : await addCourse(input);
      if (showOnSave && !saved.is_active) saved = await showCourse(saved.id, true);
      onSaved(saved);
    } catch (reason) {
      if (reason instanceof TrainerApiError && Object.keys(reason.fields).length) setErrors(reason.fields);
      else setErrors({ detail: reason instanceof Error ? reason.message : t("failed") });
    }
    setBusy(false);
  }

  const error = (key: string) =>
    errors[key] ? <p className="text-sm text-[var(--color-destructive)]">{errors[key]}</p> : null;
  const field = "space-y-1.5";

  return (
    <form onSubmit={submit} noValidate className="space-y-4 rounded-2xl border border-[var(--color-brand)]/20 bg-[var(--color-brand-soft)]/40 p-4">
      <p className="text-lg font-bold">{course ? t("editTitle") : t("newTitle")}</p>
      {errors.detail ? (
        <p role="alert" className="text-sm text-[var(--color-destructive)]">
          {errors.detail}
        </p>
      ) : null}

      <div className="grid gap-4 sm:grid-cols-2">
        <div className={field}>
          <Label htmlFor="course-trade">{t("trade")}</Label>
          <NativeSelect id="course-trade" value={trade} onChange={(event) => setTrade(event.target.value)}>
            <option value="">{tWizard("chooseTrade")}</option>
            <TradeOptions trades={choicesWith(trades.choices, trades.all, trade)} by="id" other={tWizard("otherTrade")} />
          </NativeSelect>
          {error("trade_id")}
          {trade === OTHER_TRADE ? (
            <Input
              aria-label={tWizard("otherTradeLabel")}
              value={form.trade_other}
              maxLength={80}
              onChange={(event) => set("trade_other", event.target.value)}
              placeholder={tWizard("otherTradeLabel")}
            />
          ) : null}
          {error("trade_other")}
        </div>
        <div className={field}>
          <Label htmlFor="course-title">{t("name")}</Label>
          <Input
            id="course-title"
            value={form.title}
            maxLength={200}
            onChange={(event) => set("title", event.target.value)}
            placeholder={t("namePlaceholder")}
          />
          {error("title")}
        </div>
        <div className={field}>
          <Label htmlFor="course-fee">{t("feeLabel")}</Label>
          <Input
            id="course-fee"
            inputMode="decimal"
            value={form.fee}
            onChange={(event) => set("fee", event.target.value.replace(/[^\d.]/g, ""))}
            placeholder="2500"
          />
          {error("fee")}
        </div>
        <div className={field}>
          <Label htmlFor="course-length">{t("lengthLabel")}</Label>
          <div className="flex gap-2">
            <Input
              id="course-length"
              inputMode="numeric"
              value={lengthValue}
              onChange={(event) => setLengthValue(event.target.value.replace(/\D/g, ""))}
              className="w-24"
            />
            <NativeSelect
              aria-label={t("lengthUnit")}
              value={lengthUnit}
              onChange={(event) => setLengthUnit(event.target.value as "weeks" | "months")}
            >
              <option value="weeks">{t("unitWeeks")}</option>
              <option value="months">{t("unitMonths")}</option>
            </NativeSelect>
          </div>
          {error("duration_weeks")}
        </div>
        <div className={field}>
          <Label htmlFor="course-schedule">
            {t("schedule")} <span className="font-normal text-[var(--color-muted-foreground)]">{t("optional")}</span>
          </Label>
          <Input
            id="course-schedule"
            value={form.weekly_schedule}
            maxLength={200}
            onChange={(event) => set("weekly_schedule", event.target.value)}
            placeholder={t("schedulePlaceholder")}
          />
          {error("weekly_schedule")}
        </div>
        <div className={field}>
          <Label htmlFor="course-places">
            {t("placesLabel")} <span className="font-normal text-[var(--color-muted-foreground)]">{t("optional")}</span>
          </Label>
          <Input
            id="course-places"
            inputMode="numeric"
            value={form.capacity ?? ""}
            onChange={(event) => set("capacity", event.target.value ? Number(event.target.value.replace(/\D/g, "")) : null)}
            className="w-28"
          />
          {error("capacity")}
        </div>
      </div>

      <fieldset className="space-y-2">
        <legend className="text-sm font-semibold">{t("datesLabel")}</legend>
        <div className="flex flex-wrap gap-2">
          {form.dates.map((date) => (
            <span
              key={date}
              className="inline-flex min-h-10 items-center gap-1.5 rounded-full border-2 border-[var(--color-brand)] bg-[var(--color-card)] pl-3 pr-1 text-sm font-semibold"
            >
              {format.dateTime(new Date(date), { day: "numeric", month: "short", year: "numeric" })}
              <button
                type="button"
                aria-label={t("removeDate")}
                onClick={() => set("dates", form.dates.filter((item) => item !== date))}
                className="grid size-8 place-items-center rounded-full hover:bg-[var(--color-muted)]"
              >
                <X aria-hidden="true" className="size-4" />
              </button>
            </span>
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Input
            type="date"
            aria-label={t("newDate")}
            min={tomorrow}
            value={newDate}
            onChange={(event) => setNewDate(event.target.value)}
            className="w-auto"
          />
          <Button type="button" variant="outline" className="min-h-11" onClick={addDate} disabled={!newDate}>
            <Plus aria-hidden="true" />
            {t("addDateButton")}
          </Button>
        </div>
        <p className="text-xs text-[var(--color-muted-foreground)]">{t("datesHint")}</p>
        {error("dates")}
      </fieldset>

      <details className="rounded-xl border border-[var(--color-border)] bg-[var(--color-card)]">
        <summary className="flex min-h-11 cursor-pointer items-center px-3 text-sm font-semibold">{t("moreDetails")}</summary>
        <div className="space-y-4 p-3 pt-0">
          <fieldset>
            <legend className="text-sm font-semibold">{t("feeIncludes")}</legend>
            <div className="mt-2 grid gap-2 sm:grid-cols-2">
              {(
                [
                  ["fee_includes_tools", "includesTools"],
                  ["fee_includes_materials", "includesMaterials"],
                  ["fee_includes_ppe", "includesPpe"],
                  ["fee_includes_certificate", "includesCertificate"],
                ] as const
              ).map(([key, label]) => (
                <label key={key} className="flex min-h-10 items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    checked={form[key]}
                    onChange={(event) => set(key, event.target.checked)}
                    className="size-5 accent-[var(--color-brand)]"
                  />
                  {t(label)}
                </label>
              ))}
            </div>
          </fieldset>
          <div className={field}>
            <Label htmlFor="course-certificate">{t("certificate")}</Label>
            <Input
              id="course-certificate"
              value={form.certificate_awarded}
              maxLength={200}
              onChange={(event) => set("certificate_awarded", event.target.value)}
              placeholder={t("certificatePlaceholder")}
            />
            {error("certificate_awarded")}
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <div className={field}>
              <Label htmlFor="course-extra">{t("extraCosts")}</Label>
              <Input
                id="course-extra"
                inputMode="decimal"
                value={form.extra_costs ?? ""}
                onChange={(event) => set("extra_costs", event.target.value.replace(/[^\d.]/g, "") || null)}
              />
              {error("extra_costs")}
            </div>
            <div className={field}>
              <Label htmlFor="course-extra-note">{t("extraCostsNote")}</Label>
              <Input
                id="course-extra-note"
                value={form.extra_costs_note}
                maxLength={200}
                onChange={(event) => set("extra_costs_note", event.target.value)}
              />
              {error("extra_costs_note")}
            </div>
          </div>
          <label className="flex min-h-10 items-center gap-2 text-sm font-semibold">
            <input
              type="checkbox"
              checked={form.instalments_allowed}
              onChange={(event) => set("instalments_allowed", event.target.checked)}
              className="size-5 accent-[var(--color-brand)]"
            />
            {t("instalments")}
          </label>
          {form.instalments_allowed ? (
            <div className="grid gap-4 sm:grid-cols-3">
              <div className={field}>
                <Label htmlFor="course-inst-count">{t("instalmentCount")}</Label>
                <NativeSelect
                  id="course-inst-count"
                  value={form.instalment_count ?? ""}
                  onChange={(event) => set("instalment_count", event.target.value ? Number(event.target.value) : null)}
                >
                  <option value="">{t("choose")}</option>
                  {[2, 3, 4, 5, 6, 8, 10, 12].map((n) => (
                    <option key={n} value={n}>
                      {n}
                    </option>
                  ))}
                </NativeSelect>
                {error("instalment_count")}
              </div>
              <div className={field}>
                <Label htmlFor="course-inst-deposit">{t("deposit")}</Label>
                <NativeSelect
                  id="course-inst-deposit"
                  value={form.instalment_deposit_percent ?? ""}
                  onChange={(event) =>
                    set("instalment_deposit_percent", event.target.value ? Number(event.target.value) : null)
                  }
                >
                  <option value="">{t("noDeposit")}</option>
                  {[10, 20, 25, 30, 40, 50].map((n) => (
                    <option key={n} value={n}>
                      {n}%
                    </option>
                  ))}
                </NativeSelect>
              </div>
              <div className={field}>
                <Label htmlFor="course-inst-interval">{t("interval")}</Label>
                <NativeSelect
                  id="course-inst-interval"
                  value={form.instalment_interval}
                  onChange={(event) => set("instalment_interval", event.target.value)}
                >
                  <option value="">{t("choose")}</option>
                  <option value="weekly">{t("weekly")}</option>
                  <option value="fortnightly">{t("fortnightly")}</option>
                  <option value="monthly">{t("monthly")}</option>
                  <option value="stages">{t("stages")}</option>
                </NativeSelect>
                {error("instalment_interval")}
              </div>
            </div>
          ) : null}
        </div>
      </details>

      <div className="flex flex-wrap items-center gap-2">
        <Button type="submit" variant="brand" className="min-h-11" disabled={busy}>
          {busy ? <Loader2 aria-hidden="true" className="animate-spin" /> : null}
          {t("save")}
        </Button>
        <Button type="button" variant="ghost" className="min-h-11" onClick={onCancel}>
          {t("cancel")}
        </Button>
        <p className="text-xs text-[var(--color-muted-foreground)]">{t("liveNote")}</p>
      </div>
    </form>
  );
}

/** "Online videos" on "How do you teach it?": just a name, then the studio. */
function OnlineCourseForm({ onCancel }: { onCancel: () => void }) {
  const t = useTranslations("TrainerCourses");
  const [title, setTitle] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setProblem(null);
    try {
      const made = await addOnlineCourse(title);
      window.location.assign(`${made.studio_path}&tab=lessons`);
    } catch (reason) {
      setProblem(reason instanceof Error ? reason.message : t("failed"));
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="space-y-3 rounded-2xl border border-[var(--color-brand)]/20 bg-[var(--color-brand-soft)]/40 p-4">
      <p className="text-lg font-bold">{t("onlineNewTitle")}</p>
      <div className="space-y-1.5">
        <Label htmlFor="online-title">{t("name")}</Label>
        <Input
          id="online-title"
          value={title}
          maxLength={120}
          onChange={(event) => setTitle(event.target.value)}
          placeholder={t("onlinePlaceholder")}
        />
      </div>
      {problem ? (
        <p role="alert" className="text-sm text-[var(--color-destructive)]">
          {problem}
        </p>
      ) : null}
      <p className="text-xs text-[var(--color-muted-foreground)]">{t("onlineNext")}</p>
      <div className="flex flex-wrap gap-2">
        <Button type="submit" variant="brand" className="min-h-11" disabled={busy || title.trim().length < 3}>
          {busy ? <Loader2 aria-hidden="true" className="animate-spin" /> : null}
          {t("onlineCreate")}
        </Button>
        <Button type="button" variant="ghost" className="min-h-11" onClick={onCancel}>
          {t("cancel")}
        </Button>
      </div>
    </form>
  );
}

function OnlineCard({
  course,
  editable,
  onChanged,
  onVideos,
}: {
  course: OnlineCourse;
  editable: boolean;
  onChanged: (course: OnlineCourse) => void;
  onVideos: () => void;
}) {
  const t = useTranslations("TrainerCourses");
  const tFormat = useTranslations("Format");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  async function toggle() {
    setBusy(true);
    setProblem(null);
    try {
      onChanged(await showOnlineCourse(course.id, !course.is_active));
    } catch (reason) {
      setProblem(reason instanceof Error ? reason.message : t("failed"));
    }
    setBusy(false);
  }

  return (
    <li className={cn("rounded-xl border border-[var(--color-border)] bg-[var(--color-card)] p-4", !course.is_active && "opacity-70")}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <span className="inline-flex items-center gap-1 rounded-full bg-[var(--color-brand-soft)] px-2.5 py-0.5 text-xs font-bold text-[var(--color-brand-strong)]">
            {course.is_active ? <PlayCircle aria-hidden="true" className="size-3.5" /> : <EyeOff aria-hidden="true" className="size-3.5" />}
            {course.is_active ? t("online") : t("paused")}
          </span>
          <p className="mt-1.5 text-base font-extrabold">{course.title}</p>
          <p className="text-sm text-[var(--color-muted-foreground)]">
            {t("onlineFacts", { lessons: course.lessons, learners: course.learners })}
            {" · "}
            {course.price ? formatFee(course.price, tFormat) : t("free")}
          </p>
          {!course.is_first ? <p className="mt-1 text-xs text-[var(--color-muted-foreground)]">{t("onlineSoon")}</p> : null}
        </div>
        <div className="flex flex-wrap gap-2">
          <Button asChild variant="outline" size="sm" className="min-h-10">
            <a href={course.studio_path}>
              <Pencil aria-hidden="true" />
              {t("lessonsAndPage")}
            </a>
          </Button>
          {editable ? (
            <Button asChild variant="outline" size="sm" className="min-h-10">
              {/* The Videos tab, uploading into this course (TrainerVideos reads ?course). */}
              <a
                href={`/trainer/dashboard?upload=1&course=${course.id}#videos`}
                onClick={(event) => {
                  event.preventDefault();
                  const url = new URL(window.location.href);
                  url.searchParams.set("upload", "1");
                  url.searchParams.set("course", String(course.id));
                  url.hash = "videos";
                  window.history.replaceState(null, "", url.toString());
                  onVideos();
                }}
              >
                <Plus aria-hidden="true" />
                {t("addLessons")}
              </a>
            </Button>
          ) : null}
          {editable && !course.is_first ? (
            <Button type="button" variant="outline" size="sm" className="min-h-10" onClick={() => void toggle()} disabled={busy}>
              {busy ? <Loader2 aria-hidden="true" className="animate-spin" /> : course.is_active ? <EyeOff aria-hidden="true" /> : <Eye aria-hidden="true" />}
              {course.is_active ? t("pause") : t("showAgain")}
            </Button>
          ) : null}
        </div>
      </div>
      {problem ? <p className="mt-2 text-sm text-[var(--color-destructive)]">{problem}</p> : null}
    </li>
  );
}
