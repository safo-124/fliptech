"use client";

import {
  AlertCircle,
  BookOpen,
  Building2,
  ExternalLink,
  FilePenLine,
  FileText,
  GraduationCap,
  IdCard,
  LayoutDashboard,
  Loader2,
  LogOut,
  MessageCircle,
  Settings,
  Users,
  Video,
} from "lucide-react";
import Link from "next/link";
import {useTranslations} from "next-intl";
import {useCallback, useEffect, useMemo, useState} from "react";

import {InboxList} from "@/components/account/Inbox";
import type {DashboardTab} from "@/components/dashboard/DashboardNav";
import {DashboardBottomBar, DashboardSidebar} from "@/components/dashboard/DashboardNav";
import {
  AttentionList,
  DepartmentsTable,
  SchoolFigure,
  SchoolPapers,
  SchoolStaff,
  SectionCard,
} from "@/components/school/SchoolParts";
import {TrainerCardEditor} from "@/components/school/TrainerCardEditor";
import {TrainerAccount} from "@/components/trainer/TrainerAccount";
import {TrainerCourseSales} from "@/components/trainer/TrainerCourseSales";
import {TrainerCourses} from "@/components/trainer/TrainerCourses";
import {TrainerEnquiries} from "@/components/trainer/TrainerEnquiries";
import {TrainerShopCard} from "@/components/trainer/TrainerShopCard";
import {TrainerVideos} from "@/components/trainer/TrainerVideos";
import {TrainerWorkspaceCard} from "@/components/trainer/TrainerWorkspaceCard";
import {Badge} from "@/components/ui/badge";
import {Button} from "@/components/ui/button";
import {Card, CardContent} from "@/components/ui/card";
import {Skeleton} from "@/components/ui/skeleton";
import {formatDate, formatFee} from "@/lib/format";
import {
  getSchoolOverview,
  getTeaching,
  getTrainerOwnEnquiries,
  setTeachingEnquiryReplied,
  setTrainerEnquiryReplied,
} from "@/lib/trainer-api";
import type {SchoolOverview, Teaching, TrainerEnquiry, TrainerSession} from "@/lib/types";

type SignedIn = Extract<TrainerSession, {authenticated: true}>;

type SchoolTab = "overview" | "courses" | "enquiries" | "staff" | "papers" | "videos" | "account";
type TeacherTab = "teaching" | "card" | "account";

const SCHOOL_TABS = [
  {key: "overview", Icon: LayoutDashboard},
  {key: "courses", Icon: BookOpen},
  {key: "enquiries", Icon: MessageCircle},
  {key: "staff", Icon: Users},
  {key: "papers", Icon: FileText},
  {key: "videos", Icon: Video},
  {key: "account", Icon: Settings},
] as const;

const TEACHER_TABS = [
  {key: "teaching", Icon: GraduationCap},
  {key: "card", Icon: IdCard},
  {key: "account", Icon: Settings},
] as const;

// What the listing's status lets a school change. The same set the server's
// EDITABLE_STATUSES names.
const EDITABLE = ["draft", "changes_requested", "published"];

function useHashTab<Key extends string>(keys: readonly Key[], fallback: Key) {
  const [tab, setTab] = useState<Key>(fallback);
  useEffect(() => {
    const apply = () => {
      const wanted = window.location.hash.replace(/^#/, "") as Key;
      if (keys.includes(wanted)) setTab(wanted);
    };
    apply();
    window.addEventListener("hashchange", apply);
    return () => window.removeEventListener("hashchange", apply);
  }, [keys]);
  const goTo = useCallback((next: Key) => {
    setTab(next);
    window.history.replaceState(null, "", `#${next}`);
    window.scrollTo({top: 0, behavior: "smooth"});
  }, []);
  return [tab, goTo] as const;
}

function useTabs<Key extends string>(
  list: ReadonlyArray<{key: Key; Icon: DashboardTab<Key>["Icon"]}>,
): ReadonlyArray<DashboardTab<Key>> {
  const t = useTranslations("SchoolDashboard.tabs");
  return list.map(({key, Icon}) => ({
    key,
    Icon,
    label: t(`${key}.label` as "overview.label"),
    short: t(`${key}.short` as "overview.short"),
  }));
}

function Loading() {
  const t = useTranslations("SchoolDashboard");
  return (
    <div role="status" aria-busy="true" className="space-y-4">
      <span className="sr-only">{t("loading")}</span>
      <Skeleton className="h-28 w-full rounded-2xl" />
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {[0, 1, 2, 3].map((n) => (
          <Skeleton key={n} className="h-28 rounded-2xl" />
        ))}
      </div>
      <Skeleton className="h-64 w-full rounded-2xl" />
    </div>
  );
}

function Failed({message}: {message: string}) {
  const t = useTranslations("SchoolDashboard");
  return (
    <Card role="alert" className="border-[var(--color-warn)]/20">
      <CardContent className="flex flex-col items-start gap-3 pt-6">
        <AlertCircle aria-hidden="true" className="size-5 text-[var(--color-warn)]" />
        <p className="text-sm">{message}</p>
        <Button type="button" variant="outline" onClick={() => window.location.reload()}>
          {t("tryAgain")}
        </Button>
      </CardContent>
    </Card>
  );
}

/** The page heading for a school, in place of the workshop one. */
export function SchoolPageHeader({trainer}: {trainer: boolean}) {
  const t = useTranslations("SchoolDashboard");
  return (
    <header className="mb-6">
      <Badge variant="secondary">
        <Building2 aria-hidden="true" />
        {t("pageBadge")}
      </Badge>
      <h1 className="mt-4 text-3xl font-bold tracking-[-0.035em] sm:text-4xl">
        {trainer ? t("pageHeadingTrainer") : t("pageHeading")}
      </h1>
      <p className="mt-2 max-w-2xl text-sm leading-6 text-[var(--color-muted-foreground)] sm:text-base">
        {trainer ? t("pageLeadTrainer") : t("pageLead")}
      </p>
    </header>
  );
}

/** On a phone the sidebar is gone, and with it the sign-out button. */
function PhoneSignOut({onSignOut, busy}: {onSignOut: () => void; busy: boolean}) {
  const t = useTranslations("TrainerDashboard");
  return (
    <div className="border-t border-[var(--color-border)] pt-5 lg:hidden">
      <Button type="button" variant="outline" onClick={onSignOut} disabled={busy} className="w-full">
        {busy ? <Loader2 aria-hidden="true" className="animate-spin" /> : <LogOut aria-hidden="true" />}
        {busy ? t("signingOut") : t("signOut")}
      </Button>
    </div>
  );
}

/** The school's name, its status and who is signed in: on every tab. */
function SchoolHeader({
  name,
  kindLabel,
  statusLabel,
  live,
  roleLabel,
  publicPath,
  editHref,
}: {
  name: string;
  kindLabel?: string;
  statusLabel?: string;
  live?: boolean;
  roleLabel: string;
  publicPath: string | null;
  editHref?: string | null;
}) {
  const t = useTranslations("SchoolDashboard");
  return (
    <Card className="relative overflow-hidden">
      <div
        aria-hidden="true"
        className="absolute inset-x-0 top-0 h-1 bg-gradient-to-r from-[var(--color-brand)] via-[var(--color-brand-strong)] to-[var(--color-primary)]"
      />
      <CardContent className="flex flex-col gap-4 pt-7 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex min-w-0 items-center gap-4">
          <div className="grid size-12 shrink-0 place-items-center rounded-2xl bg-[var(--color-brand-soft)] text-[var(--color-brand-strong)]">
            <Building2 aria-hidden="true" className="size-5" />
          </div>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              {statusLabel ? <Badge variant={live ? "visit" : "warning"}>{statusLabel}</Badge> : null}
              {kindLabel ? <Badge variant="outline">{kindLabel}</Badge> : null}
            </div>
            <h2 className="mt-2 break-words text-xl font-bold tracking-tight sm:text-2xl">{name}</h2>
            <p className="mt-0.5 text-sm text-[var(--color-muted-foreground)]">
              {t("youAre", {role: roleLabel})}
            </p>
          </div>
        </div>
        <div className="flex w-full flex-col gap-2 sm:w-auto">
          {editHref ? (
            <Button asChild variant="outline" className="w-full sm:w-auto">
              <Link href={editHref}>
                <FilePenLine aria-hidden="true" />
                {t("editSchool")}
              </Link>
            </Button>
          ) : null}
          {publicPath ? (
            <Button asChild variant="ghost" className="w-full sm:w-auto">
              <Link href={publicPath}>
                <ExternalLink aria-hidden="true" />
                {t("viewPublicPage")}
              </Link>
            </Button>
          ) : null}
        </div>
      </CardContent>
    </Card>
  );
}

/* ------------------------------------------------------------------------ */
/* Head of school and the office                                             */
/* ------------------------------------------------------------------------ */

function SchoolOffice({
  session,
  onSession,
  onSignOut,
  busy,
}: {
  session: SignedIn;
  onSession: (next: SignedIn) => void;
  onSignOut: () => void;
  busy: boolean;
}) {
  const t = useTranslations("SchoolDashboard");
  const tabs = useTabs<SchoolTab>(SCHOOL_TABS);
  const keys = useMemo(() => SCHOOL_TABS.map((tab) => tab.key), []);
  const [tab, goTo] = useHashTab<SchoolTab>(keys, "overview");
  const [overview, setOverview] = useState<SchoolOverview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [enquiries, setEnquiries] = useState<TrainerEnquiry[]>([]);
  const [enquiriesLoading, setEnquiriesLoading] = useState(true);
  const profile = session.profile!;
  const isHead = session.role === "owner";

  const reload = useCallback(() => {
    getSchoolOverview()
      .then(setOverview)
      .catch((problem) => setError(problem instanceof Error ? problem.message : t("loadFailed")));
  }, [t]);

  useEffect(() => {
    reload();
    getTrainerOwnEnquiries()
      .then(setEnquiries)
      .catch(() => undefined)
      .finally(() => setEnquiriesLoading(false));
  }, [reload]);

  async function markReplied(referenceCode: string, replied: boolean) {
    const saved = await setTrainerEnquiryReplied(referenceCode, replied);
    setEnquiries((now) =>
      now.map((e) => (e.reference_code === referenceCode ? {...e, replied: saved.replied} : e)),
    );
    reload();
  }

  const waiting = enquiries.filter((e) => !e.replied).length;
  const editable = EDITABLE.includes(profile.status);

  return (
    <div className="pb-20 lg:pb-0" data-school-dashboard>
      <div className="gap-7 lg:grid lg:grid-cols-[15rem_minmax(0,1fr)]">
        <DashboardSidebar
          tabs={tabs}
          tab={tab}
          onSelect={goTo}
          counts={{enquiries: waiting}}
          onSignOut={onSignOut}
          busy={busy}
          canSignOut
        >
          <TrainerWorkspaceCard
            workspaces={session.workspaces}
            currentId={profile.id}
            name={profile.name}
            statusLabel={profile.status_label}
            role={session.role}
          />
        </DashboardSidebar>

        <div className="min-w-0 space-y-5">
          <SchoolHeader
            name={profile.name}
            kindLabel={overview?.school.institution_kind_label}
            statusLabel={overview?.school.status_label ?? profile.status_label}
            live={profile.status === "published"}
            roleLabel={session.role_label ?? ""}
            publicPath={profile.public_path ?? null}
            editHref={isHead && profile.editable ? "/trainer/join" : null}
          />

          {error && !overview ? <Failed message={error} /> : null}
          {!overview && !error ? <Loading /> : null}

          {overview && tab === "overview" ? (
            <>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                <SchoolFigure
                  label={t("figures.enquiries")}
                  value={String(overview.figures.enquiries)}
                  note={t("figures.enquiriesNote", {
                    days: overview.figures.period_days,
                    waiting: overview.figures.waiting_reply,
                  })}
                />
                <SchoolFigure
                  label={t("figures.courses")}
                  value={String(overview.figures.courses_live)}
                  note={t("figures.coursesNote", {total: overview.figures.courses_total})}
                />
                <SchoolFigure
                  label={t("figures.places")}
                  value={String(overview.figures.places_left)}
                  note={t("figures.placesNote")}
                />
                <SchoolFigure
                  label={t("figures.staff")}
                  value={String(overview.figures.trainers)}
                  note={t("figures.staffNote", {staff: overview.figures.staff})}
                />
              </div>
              <AttentionList items={overview.attention} onOpen={goTo} />
              <DepartmentsTable
                compact
                departments={overview.departments}
                staff={overview.staff}
                editable={false}
                onChanged={reload}
              />
            </>
          ) : null}

          {overview && tab === "courses" ? (
            <>
              <DepartmentsTable
                departments={overview.departments}
                staff={overview.staff}
                editable
                onChanged={reload}
              />
              <TrainerCourses onVideos={() => goTo("videos")} />
            </>
          ) : null}

          {tab === "enquiries" ? (
            <div className="space-y-5">
              <InboxList />
              <TrainerEnquiries
                enquiries={enquiries}
                loading={enquiriesLoading}
                onToggleReplied={markReplied}
              />
            </div>
          ) : null}

          {overview && tab === "staff" ? <SchoolStaff overview={overview} onChanged={reload} /> : null}

          {overview && tab === "papers" ? (
            <SchoolPapers overview={overview} editable={editable} onChanged={reload} />
          ) : null}

          {tab === "videos" ? (
            <div className="space-y-5">
              <TrainerCourseSales />
              <TrainerVideos
                listingLive={profile.status === "published"}
                tradeSlug={profile.programme?.trade?.slug}
              />
            </div>
          ) : null}

          {tab === "account" ? (
            <div className="space-y-5">
              {/* The shop holds the payout number: the head's alone. */}
              {isHead ? <TrainerShopCard /> : null}
              <TrainerCardEditor />
              <TrainerAccount session={session} onSession={onSession} />
            </div>
          ) : null}

          <PhoneSignOut onSignOut={onSignOut} busy={busy} />
        </div>
      </div>

      <DashboardBottomBar tabs={tabs} tab={tab} onSelect={goTo} counts={{enquiries: waiting}} />
    </div>
  );
}

/* ------------------------------------------------------------------------ */
/* A trainer at the school                                                   */
/* ------------------------------------------------------------------------ */

function SchoolTeacher({
  session,
  onSession,
  onSignOut,
  busy,
}: {
  session: SignedIn;
  onSession: (next: SignedIn) => void;
  onSignOut: () => void;
  busy: boolean;
}) {
  const t = useTranslations("SchoolDashboard");
  const tFormat = useTranslations("Format");
  const tabs = useTabs<TeacherTab>(TEACHER_TABS);
  const keys = useMemo(() => TEACHER_TABS.map((tab) => tab.key), []);
  const [tab, goTo] = useHashTab<TeacherTab>(keys, "teaching");
  const [teaching, setTeaching] = useState<Teaching | null>(null);
  const [error, setError] = useState<string | null>(null);
  const profile = session.profile!;

  useEffect(() => {
    getTeaching()
      .then(setTeaching)
      .catch((problem) => setError(problem instanceof Error ? problem.message : t("loadFailed")));
  }, [t]);

  async function markReplied(referenceCode: string, replied: boolean) {
    const saved = await setTeachingEnquiryReplied(referenceCode, replied);
    setTeaching((now) =>
      now
        ? {
            ...now,
            enquiries: now.enquiries.map((e) =>
              e.reference_code === referenceCode ? {...e, replied: saved.replied} : e,
            ),
          }
        : now,
    );
  }

  const waiting = teaching?.enquiries.filter((e) => !e.replied).length ?? 0;

  return (
    <div className="pb-20 lg:pb-0" data-school-teacher>
      <div className="gap-7 lg:grid lg:grid-cols-[15rem_minmax(0,1fr)]">
        <DashboardSidebar
          tabs={tabs}
          tab={tab}
          onSelect={goTo}
          counts={{teaching: waiting}}
          onSignOut={onSignOut}
          busy={busy}
          canSignOut
        >
          <TrainerWorkspaceCard
            workspaces={session.workspaces}
            currentId={profile.id}
            name={profile.name}
            statusLabel={profile.status_label}
            role={session.role}
          />
        </DashboardSidebar>

        <div className="min-w-0 space-y-5">
          <SchoolHeader
            name={profile.name}
            roleLabel={session.role_label ?? ""}
            publicPath={profile.public_path ?? null}
          />

          {error && !teaching ? <Failed message={error} /> : null}
          {!teaching && !error && tab === "teaching" ? <Loading /> : null}

          {teaching && tab === "teaching" ? (
            <>
              <SectionCard
                id="teaching-heading"
                icon={GraduationCap}
                title={t("teaching.heading", {school: teaching.school.name})}
                lead={t("teaching.lead")}
              >
                {teaching.courses.length === 0 ? (
                  <p className="text-sm text-[var(--color-muted-foreground)]">{t("teaching.none")}</p>
                ) : (
                  <ul className="grid gap-3 sm:grid-cols-2">
                    {teaching.courses.map((course) => (
                      <li key={course.id} className="rounded-xl border border-[var(--color-border)] p-4">
                        {course.department ? (
                          <p className="text-xs font-semibold uppercase tracking-[0.08em] text-[var(--color-muted-foreground)]">
                            {course.department}
                          </p>
                        ) : null}
                        <p className="mt-0.5 font-semibold">{course.title}</p>
                        <p className="mt-1 text-sm text-[var(--color-muted-foreground)]">
                          {formatFee(course.fee, tFormat)} ·{" "}
                          {course.next_start
                            ? formatDate(course.next_start)
                            : t("departments.noDate")}
                          {course.places_remaining !== null && course.places_offered !== null
                            ? ` · ${t("departments.placesLeft", {
                                left: course.places_remaining,
                                offered: course.places_offered,
                              })}`
                            : ""}
                        </p>
                      </li>
                    ))}
                  </ul>
                )}
              </SectionCard>
              <section aria-labelledby="teaching-enquiries-heading" className="space-y-3">
                <h2 id="teaching-enquiries-heading" className="text-lg font-bold tracking-tight">
                  {t("teaching.enquiriesHeading")}
                </h2>
                <TrainerEnquiries
                  enquiries={teaching.enquiries}
                  loading={false}
                  onToggleReplied={markReplied}
                  chatLinks={false}
                />
              </section>
            </>
          ) : null}

          {tab === "card" ? <TrainerCardEditor /> : null}
          {tab === "account" ? <TrainerAccount session={session} onSession={onSession} /> : null}
          <PhoneSignOut onSignOut={onSignOut} busy={busy} />
        </div>
      </div>

      <DashboardBottomBar tabs={tabs} tab={tab} onSelect={goTo} counts={{teaching: waiting}} />
    </div>
  );
}

/**
 * A school's dashboard. Separate from the individual trainer's workshop
 * dashboard: a school is a head, an office and a staff of trainers, and each
 * opens to their own job. The head and the office share the whole-school
 * view; a trainer sees the courses they teach.
 */
export function SchoolDashboard(props: {
  session: SignedIn;
  onSession: (next: SignedIn) => void;
  onSignOut: () => void;
  busy: boolean;
}) {
  return props.session.role === "trainer" ? <SchoolTeacher {...props} /> : <SchoolOffice {...props} />;
}
