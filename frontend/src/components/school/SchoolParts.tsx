"use client";

import {
  AlertTriangle,
  CheckCircle2,
  Clock3,
  FileText,
  Loader2,
  Plus,
  ShieldCheck,
  Trash2,
  Upload,
  UserRound,
  Users,
} from "lucide-react";
import {useTranslations} from "next-intl";
import {Fragment, useState} from "react";

import {Badge} from "@/components/ui/badge";
import {Button} from "@/components/ui/button";
import {Card, CardContent, CardDescription, CardHeader} from "@/components/ui/card";
import {Input} from "@/components/ui/input";
import {Label} from "@/components/ui/label";
import {NativeSelect} from "@/components/ui/native-select";
import {Separator} from "@/components/ui/separator";
import {formatDate} from "@/lib/format";
import {
  inviteColleague,
  removeTeamMember,
  setCourseTrainers,
  setMemberCardShown,
  uploadTrainerBusinessDocument,
  withdrawInvite,
} from "@/lib/trainer-api";
import type {
  BusinessDocumentKind,
  SchoolAttention,
  SchoolCourse,
  SchoolDepartment,
  SchoolOverview,
} from "@/lib/types";
import {cn} from "@/lib/utils";

/** The pieces of the school dashboard, kept apart from its shell so each can
 *  be read on its own. Every one of them reads the same SchoolOverview and
 *  asks its parent to reload it after a change, so no two panels can disagree
 *  about who is on the staff or who teaches what. */

export function SectionCard({
  id,
  icon: Icon,
  title,
  lead,
  children,
  action,
}: {
  id: string;
  icon: typeof Users;
  title: string;
  lead?: string;
  children: React.ReactNode;
  action?: React.ReactNode;
}) {
  return (
    <section aria-labelledby={id}>
      <Card>
        <CardHeader className="flex-row items-center gap-3 pb-4 sm:px-6">
          <div className="grid size-10 shrink-0 place-items-center rounded-xl bg-[var(--color-brand-soft)] text-[var(--color-brand-strong)]">
            <Icon aria-hidden="true" className="size-4" />
          </div>
          <div className="min-w-0 flex-1">
            <h2 id={id} className="font-semibold">
              {title}
            </h2>
            {lead ? <CardDescription>{lead}</CardDescription> : null}
          </div>
          {action}
        </CardHeader>
        <Separator />
        <CardContent className="pt-4 sm:px-6">{children}</CardContent>
      </Card>
    </section>
  );
}

export function SchoolFigure({label, value, note}: {label: string; value: string; note: string}) {
  return (
    <div className="rounded-2xl border border-[var(--color-border)] bg-[var(--color-card)] p-4">
      <p className="text-xs font-semibold uppercase tracking-[0.1em] text-[var(--color-muted-foreground)]">
        {label}
      </p>
      <p className="mt-1.5 text-3xl font-bold tabular-nums tracking-tight">{value}</p>
      <p className="mt-1.5 text-xs leading-5 text-[var(--color-muted-foreground)]">{note}</p>
    </div>
  );
}

/* --- Needs attention --------------------------------------------------- */

type Target = "papers" | "enquiries" | "courses" | "account";

function attentionTarget(item: SchoolAttention): Target {
  switch (item.code) {
    case "document_rejected":
    case "no_documents":
    case "documents_pending":
      return "papers";
    case "enquiries_waiting":
      return "enquiries";
    case "courses_without_trainer":
    case "courses_without_date":
      return "courses";
    default:
      return "account";
  }
}

export function AttentionList({
  items,
  onOpen,
}: {
  items: SchoolAttention[];
  onOpen: (target: Target) => void;
}) {
  const t = useTranslations("SchoolDashboard.attention");
  function words(item: SchoolAttention) {
    switch (item.code) {
      case "document_rejected":
        return item.note
          ? t("document_rejected", {label: item.label, note: item.note})
          : t("document_rejected_plain", {label: item.label});
      case "enquiries_waiting":
      case "courses_without_trainer":
      case "courses_without_date":
        return t(item.code, {count: item.count});
      case "listing_not_live":
        return t("listing_not_live", {status: item.status_label});
      default:
        return t(item.code);
    }
  }
  const urgent = (item: SchoolAttention) =>
    item.code === "document_rejected" || item.code === "no_documents";
  return (
    <SectionCard id="school-attention-heading" icon={AlertTriangle} title={t("heading")}>
      {items.length === 0 ? (
        <p className="flex items-center gap-2 text-sm text-[var(--color-muted-foreground)]">
          <CheckCircle2 aria-hidden="true" className="size-4 text-[var(--color-visit)]" />
          {t("allClear")}
        </p>
      ) : (
        <ul className="grid gap-2">
          {items.map((item, index) => {
            const target = attentionTarget(item);
            return (
              <li
                key={`${item.code}-${index}`}
                className={cn(
                  "flex items-center gap-3 rounded-xl border p-3",
                  urgent(item)
                    ? "border-[var(--color-warn)]/25 bg-[var(--color-warn-bg)]"
                    : "border-[var(--color-border)]",
                )}
              >
                {urgent(item) ? (
                  <AlertTriangle aria-hidden="true" className="size-4 shrink-0 text-[var(--color-warn)]" />
                ) : (
                  <Clock3 aria-hidden="true" className="size-4 shrink-0 text-[var(--color-muted-foreground)]" />
                )}
                <p className="min-w-0 flex-1 text-sm leading-6">{words(item)}</p>
                {target !== "account" ? (
                  <Button type="button" variant="outline" size="sm" onClick={() => onOpen(target)}>
                    {t("open")}
                  </Button>
                ) : null}
              </li>
            );
          })}
        </ul>
      )}
    </SectionCard>
  );
}

/* --- Departments and who teaches what ---------------------------------- */

function TrainerPicker({
  course,
  staff,
  onSaved,
  onCancel,
}: {
  course: SchoolCourse;
  staff: SchoolOverview["staff"];
  onSaved: () => void;
  onCancel: () => void;
}) {
  const t = useTranslations("SchoolDashboard.departments");
  const [chosen, setChosen] = useState<number[]>(course.trainers.map((x) => x.membership_id));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Anyone on the school may be named: a head who teaches a class is common.
  const people = staff;

  async function save() {
    setBusy(true);
    setError(null);
    try {
      await setCourseTrainers(course.id, chosen);
      onSaved();
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : t("saveFailed"));
      setBusy(false);
    }
  }

  return (
    <fieldset className="grid gap-2 rounded-xl border border-[var(--color-border)] bg-[var(--color-muted)]/40 p-3">
      <legend className="px-1 text-sm font-semibold">{t("editTrainersFor", {course: course.title})}</legend>
      {people.length <= 1 ? (
        <p className="text-xs text-[var(--color-muted-foreground)]">{t("noStaffYet")}</p>
      ) : null}
      <div className="grid gap-1.5 sm:grid-cols-2">
        {people.map((person) => (
          <label key={person.id} className="flex items-center gap-2 rounded-lg px-2 py-1.5 text-sm hover:bg-[var(--color-muted)]">
            <input
              type="checkbox"
              className="size-4 accent-[var(--color-brand)]"
              checked={chosen.includes(person.id)}
              onChange={(event) =>
                setChosen((now) =>
                  event.target.checked ? [...now, person.id] : now.filter((id) => id !== person.id),
                )
              }
            />
            <span className="min-w-0 flex-1 truncate">{person.name || person.phone}</span>
            <span className="text-xs text-[var(--color-muted-foreground)]">{person.role_label}</span>
          </label>
        ))}
      </div>
      {error ? (
        <p role="alert" className="text-sm text-[var(--color-destructive)]">
          {error}
        </p>
      ) : null}
      <div className="flex gap-2">
        <Button type="button" variant="brand" size="sm" disabled={busy} onClick={() => void save()}>
          {busy ? <Loader2 aria-hidden="true" className="animate-spin" /> : null}
          {t("saveTrainers")}
        </Button>
        <Button type="button" variant="outline" size="sm" disabled={busy} onClick={onCancel}>
          {t("cancel")}
        </Button>
      </div>
    </fieldset>
  );
}

export function DepartmentsTable({
  departments,
  staff,
  editable,
  onChanged,
  compact = false,
}: {
  departments: SchoolDepartment[];
  staff: SchoolOverview["staff"];
  editable: boolean;
  onChanged: () => void;
  compact?: boolean;
}) {
  const t = useTranslations("SchoolDashboard.departments");
  const [editing, setEditing] = useState<number | null>(null);
  const empty = departments.every((d) => d.courses.length === 0);

  return (
    <SectionCard id={compact ? "school-departments-overview" : "school-departments-heading"} icon={FileText} title={t("heading")} lead={t("lead")}>
      {empty ? (
        <p className="text-sm text-[var(--color-muted-foreground)]">{t("empty")}</p>
      ) : (
        <div className="-mx-2 overflow-x-auto px-2">
          <table className="w-full min-w-[36rem] border-separate border-spacing-0 text-sm">
            <thead>
              <tr className="text-left text-xs font-semibold uppercase tracking-[0.08em] text-[var(--color-muted-foreground)]">
                <th scope="col" className="pb-2 pr-3 font-semibold">{t("course")}</th>
                <th scope="col" className="pb-2 pr-3 font-semibold">{t("trainers")}</th>
                <th scope="col" className="pb-2 pr-3 font-semibold">{t("nextStart")}</th>
                <th scope="col" className="pb-2 pr-3 text-right font-semibold">{t("places")}</th>
                <th scope="col" className="pb-2 text-right font-semibold">{t("enquiries")}</th>
                {editable ? <th scope="col" className="pb-2"><span className="sr-only">{t("editTrainers")}</span></th> : null}
              </tr>
            </thead>
            <tbody>
              {departments.map((department) => (
                <Fragment key={department.name || "_"}>
                  <tr>
                    <th
                      scope="colgroup"
                      colSpan={editable ? 6 : 5}
                      className="border-t border-[var(--color-border)] bg-[var(--color-muted)]/50 px-2 py-1.5 text-left text-xs font-bold"
                    >
                      {department.name || t("ungrouped")}
                    </th>
                  </tr>
                  {department.courses.map((course) => (
                    <Fragment key={course.id}>
                      <tr className="align-top">
                        <td className="border-t border-[var(--color-border)] py-2.5 pr-3">
                          <span className="font-semibold">{course.title}</span>
                          {course.is_active ? null : (
                            <Badge variant="secondary" className="ml-2">{t("paused")}</Badge>
                          )}
                        </td>
                        <td className="border-t border-[var(--color-border)] py-2.5 pr-3">
                          {course.trainers.length ? (
                            course.trainers.map((x) => x.name).join(", ")
                          ) : (
                            <span className="text-[var(--color-warn)]">{t("noTrainer")}</span>
                          )}
                        </td>
                        <td className="border-t border-[var(--color-border)] py-2.5 pr-3 tabular-nums">
                          {course.next_start ? formatDate(course.next_start) : (
                            <span className="text-[var(--color-muted-foreground)]">{t("noDate")}</span>
                          )}
                        </td>
                        <td className="border-t border-[var(--color-border)] py-2.5 pr-3 text-right tabular-nums">
                          {course.places_remaining !== null && course.places_offered !== null
                            ? t("placesLeft", {left: course.places_remaining, offered: course.places_offered})
                            : "—"}
                        </td>
                        <td className="border-t border-[var(--color-border)] py-2.5 text-right tabular-nums">
                          {course.enquiries_recent}
                        </td>
                        {editable ? (
                          <td className="border-t border-[var(--color-border)] py-2 pl-2 text-right">
                            <Button
                              type="button"
                              variant="ghost"
                              size="sm"
                              aria-label={t("editTrainersFor", {course: course.title})}
                              onClick={() => setEditing(editing === course.id ? null : course.id)}
                            >
                              <Users aria-hidden="true" />
                              {t("editTrainers")}
                            </Button>
                          </td>
                        ) : null}
                      </tr>
                      {editing === course.id ? (
                        <tr>
                          <td colSpan={6} className="pb-3">
                            <TrainerPicker
                              course={course}
                              staff={staff}
                              onCancel={() => setEditing(null)}
                              onSaved={() => {
                                setEditing(null);
                                onChanged();
                              }}
                            />
                          </td>
                        </tr>
                      ) : null}
                    </Fragment>
                  ))}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </SectionCard>
  );
}

/* --- Staff & trainers --------------------------------------------------- */

export function SchoolStaff({
  overview,
  onChanged,
}: {
  overview: SchoolOverview;
  onChanged: () => void;
}) {
  const t = useTranslations("SchoolDashboard.staff");
  const [adding, setAdding] = useState(false);
  const [phone, setPhone] = useState("");
  const [role, setRole] = useState<"trainer" | "manager">("trainer");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const isHead = overview.can_manage_admins;
  // What this seat may take off: the head anyone but themselves, the office
  // only trainers. The server asks the same question again.
  const mayHandle = (memberRole: string) =>
    memberRole !== "owner" && (isHead || memberRole === "trainer");

  async function run(work: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await work();
      onChanged();
      return true;
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : t("failed"));
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function send() {
    const typed = phone.trim();
    if (!typed) return;
    const ok = await run(() => inviteColleague(typed, isHead ? role : "trainer"));
    if (ok) {
      setPhone("");
      setAdding(false);
    }
  }

  return (
    <SectionCard id="school-staff-heading" icon={Users} title={t("heading")} lead={t("lead")}>
      <div className="grid gap-3">
        {overview.staff.map((member) => (
          <div
            key={member.id}
            className="grid gap-3 rounded-xl border border-[var(--color-border)] p-3 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-center"
          >
            <div className="flex min-w-0 items-center gap-3">
              <div className="grid size-10 shrink-0 place-items-center rounded-full bg-[var(--color-muted)] text-[var(--color-muted-foreground)]">
                {member.is_owner ? (
                  <ShieldCheck aria-hidden="true" className="size-4" />
                ) : (
                  <UserRound aria-hidden="true" className="size-4" />
                )}
              </div>
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-semibold">{member.name || t("unnamed")}</p>
                <p className="truncate text-xs text-[var(--color-muted-foreground)]">
                  {member.phone} · {t("courses", {count: member.course_count})}
                </p>
              </div>
              <Badge variant={member.is_owner ? "default" : member.role === "manager" ? "outline" : "secondary"}>
                {member.role_label}
              </Badge>
            </div>
            <div className="flex flex-wrap items-center gap-2 sm:justify-end">
              {member.has_card ? (
                <label className="flex items-center gap-2 text-xs text-[var(--color-muted-foreground)]">
                  <input
                    type="checkbox"
                    className="size-4 accent-[var(--color-brand)]"
                    checked={member.show_on_courses}
                    disabled={busy}
                    onChange={(event) =>
                      void run(() => setMemberCardShown(member.id, event.target.checked))
                    }
                  />
                  {t("showCard")}
                </label>
              ) : (
                <span className="text-xs text-[var(--color-muted-foreground)]">{t("noCard")}</span>
              )}
              {mayHandle(member.role) ? (
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label={t("remove", {name: member.name || member.phone})}
                  disabled={busy}
                  onClick={() => void run(() => removeTeamMember(member.id))}
                >
                  <Trash2 aria-hidden="true" />
                </Button>
              ) : null}
            </div>
          </div>
        ))}

        {overview.invites.length ? (
          <p className="pt-2 text-xs font-semibold uppercase tracking-[0.08em] text-[var(--color-muted-foreground)]">
            {t("invitesHeading")}
          </p>
        ) : null}
        {overview.invites.map((invite) => (
          <div
            key={invite.id}
            className="flex flex-wrap items-center gap-3 rounded-xl border border-dashed border-[var(--color-border)] bg-[var(--color-muted)]/40 p-3"
          >
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm font-semibold">
                {invite.phone} <span className="font-normal text-[var(--color-muted-foreground)]">· {invite.role_label}</span>
              </p>
              <p className="text-xs text-[var(--color-muted-foreground)]">
                {t("waiting", {date: formatDate(invite.expires_on)})}
              </p>
            </div>
            {mayHandle(invite.role) ? (
              <Button
                variant="outline"
                size="sm"
                disabled={busy}
                onClick={() => void run(() => withdrawInvite(invite.id))}
              >
                {t("withdraw")}
              </Button>
            ) : null}
          </div>
        ))}

        {error ? (
          <p role="alert" className="text-sm text-[var(--color-destructive)]">
            {error}
          </p>
        ) : null}

        {adding ? (
          <div className="grid gap-3 rounded-xl border border-[var(--color-border)] p-3">
            <div className="grid gap-1.5">
              <Label htmlFor="school-invite-phone">{t("phoneLabel")}</Label>
              <Input
                id="school-invite-phone"
                type="tel"
                inputMode="tel"
                autoComplete="tel"
                placeholder="+233 20 111 2233"
                value={phone}
                onChange={(event) => setPhone(event.target.value)}
              />
            </div>
            {isHead ? (
              <div className="grid gap-1.5">
                <Label htmlFor="school-invite-role">{t("roleLabel")}</Label>
                <NativeSelect
                  id="school-invite-role"
                  value={role}
                  onChange={(event) => setRole(event.target.value as "trainer" | "manager")}
                >
                  <option value="trainer">{t("roleTrainer")}</option>
                  <option value="manager">{t("roleAdmin")}</option>
                </NativeSelect>
              </div>
            ) : null}
            <p className="text-xs leading-5 text-[var(--color-muted-foreground)]">{t("checkTwice")}</p>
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

        <p className="text-xs leading-5 text-[var(--color-muted-foreground)]">{t("whoCanDo")}</p>
      </div>
    </SectionCard>
  );
}

/* --- Registration papers ------------------------------------------------ */

const PAPER_KINDS: BusinessDocumentKind[] = [
  "orc_registration",
  "ctvet_registration",
  "ministry_letter",
  "tin",
  "authority_letter",
];

export function SchoolPapers({
  overview,
  editable,
  onChanged,
}: {
  overview: SchoolOverview;
  /** The listing can take changes: not while it is being reviewed. */
  editable: boolean;
  onChanged: () => void;
}) {
  const t = useTranslations("SchoolDashboard.papers");
  const tKinds = useTranslations("TrainerJoinWizard.documentKinds");
  const [kind, setKind] = useState<BusinessDocumentKind>("orc_registration");
  const [number, setNumber] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const isHead = overview.can_manage_admins;

  async function upload() {
    if (!file) return;
    setBusy(true);
    setError(null);
    setNote(null);
    try {
      await uploadTrainerBusinessDocument(file, kind, number.trim());
      setFile(null);
      setNumber("");
      setNote(t("uploaded_ok"));
      onChanged();
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : t("failed"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <SectionCard id="school-papers-heading" icon={FileText} title={t("heading")} lead={t("lead")}>
      <div className="grid gap-3">
        {overview.documents.length === 0 ? (
          <p className="text-sm text-[var(--color-muted-foreground)]">{t("none")}</p>
        ) : (
          overview.documents.map((document) => (
            <div key={document.id} className="flex flex-wrap items-start gap-3 rounded-xl border border-[var(--color-border)] p-3">
              <FileText aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-[var(--color-muted-foreground)]" />
              <div className="min-w-0 flex-1">
                <p className="text-sm font-semibold">{document.kind_label}</p>
                <p className="text-xs text-[var(--color-muted-foreground)]">
                  {document.number ? `${t("number", {number: document.number})} · ` : ""}
                  {t("uploaded", {date: formatDate(document.uploaded_on)})}
                </p>
                {document.status === "rejected" && document.review_note ? (
                  <p className="mt-1 text-xs text-[var(--color-warn)]">{document.review_note}</p>
                ) : null}
              </div>
              <Badge
                variant={
                  document.status === "accepted" ? "visit" : document.status === "rejected" ? "warning" : "secondary"
                }
              >
                {document.status_label}
              </Badge>
            </div>
          ))
        )}

        {!isHead ? (
          <p className="text-xs text-[var(--color-muted-foreground)]">{t("headOnly")}</p>
        ) : !editable ? (
          <p className="text-xs text-[var(--color-muted-foreground)]">{t("locked")}</p>
        ) : (
          <div className="grid gap-3 rounded-xl border border-[var(--color-border)] p-3 sm:grid-cols-2">
            <p className="text-sm font-semibold sm:col-span-2">{t("addHeading")}</p>
            <div className="grid gap-1.5">
              <Label htmlFor="school-paper-kind">{t("kind")}</Label>
              <NativeSelect
                id="school-paper-kind"
                value={kind}
                onChange={(event) => setKind(event.target.value as BusinessDocumentKind)}
              >
                {PAPER_KINDS.map((option) => (
                  <option key={option} value={option}>
                    {tKinds(option)}
                  </option>
                ))}
              </NativeSelect>
            </div>
            <div className="grid gap-1.5">
              <Label htmlFor="school-paper-number">{t("numberLabel")}</Label>
              <Input
                id="school-paper-number"
                value={number}
                maxLength={60}
                onChange={(event) => setNumber(event.target.value)}
              />
            </div>
            <div className="grid gap-1.5 sm:col-span-2">
              <Label htmlFor="school-paper-file">{t("file")}</Label>
              <Input
                id="school-paper-file"
                type="file"
                accept="image/*,application/pdf"
                onChange={(event) => setFile(event.target.files?.[0] ?? null)}
              />
            </div>
            {error ? (
              <p role="alert" className="text-sm text-[var(--color-destructive)] sm:col-span-2">
                {error}
              </p>
            ) : null}
            {note ? <p className="text-sm text-[var(--color-visit)] sm:col-span-2">{note}</p> : null}
            <Button
              type="button"
              variant="brand"
              className="w-full sm:col-span-2 sm:w-auto sm:justify-self-start"
              disabled={busy || !file}
              onClick={() => void upload()}
            >
              {busy ? <Loader2 aria-hidden="true" className="animate-spin" /> : <Upload aria-hidden="true" />}
              {t("upload")}
            </Button>
          </div>
        )}
      </div>
    </SectionCard>
  );
}

