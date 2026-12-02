import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { router } from "expo-router";
import { Copy, Eye, EyeOff, Pencil, PlayCircle, Plus, Store, X } from "lucide-react-native";
import { useState } from "react";
import { Pressable, RefreshControl, ScrollView, StyleSheet, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { Button, Field } from "@/components/Form";
import { SelectChip, type PickerOption } from "@/components/PickerSheet";
import { StackHeader } from "@/components/StackHeader";
import { EmptyState, ErrorState, Skeleton } from "@/components/States";
import { Text } from "@/components/Text";
import { api } from "@/lib/api";
import { cedis, shortDate } from "@/lib/format";
import { courseInput, trainerCourses, type CourseInput, type TrainerCourse } from "@/lib/trainer-courses";
import { colors, fonts, radius, space } from "@/theme/tokens";

const OTHER = "other";
const WEEKS_PER_MONTH = 4;

/** "My courses": every course the trainer's centre teaches at the workshop,
    with Edit, Copy (an evening or weekend group) and Pause; "Add a course".
    The same as "Your courses" on the website (backend trainer_courses.py).
    Online lessons stay on the videos screen. */
export default function TrainerCoursesScreen() {
  const insets = useSafeAreaInsets();
  const client = useQueryClient();
  const list = useQuery({ queryKey: ["trainer-courses"], queryFn: trainerCourses.list });
  const [editing, setEditing] = useState<TrainerCourse | "new" | null>(null);
  const [copyId, setCopyId] = useState<number | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  const refresh = () => void client.invalidateQueries({ queryKey: ["trainer-courses"] });
  const show = useMutation({
    mutationFn: ({ id, shown }: { id: number; shown: boolean }) => trainerCourses.show(id, shown),
    onSuccess: refresh,
    onError: (error) => setProblem(error.message),
  });
  const copy = useMutation({
    mutationFn: (id: number) => trainerCourses.copy(id),
    onSuccess: (made) => {
      refresh();
      setCopyId(made.id);
      setEditing(made);
    },
    onError: (error) => setProblem(error.message),
  });

  if (list.isError) {
    return (
      <View style={styles.screen}>
        <StackHeader eyebrow="MY WORKSHOP" title="My courses" />
        <ErrorState message={list.error.message} onRetry={() => void list.refetch()} />
      </View>
    );
  }

  const data = list.data;
  const courses = data ? [...data.results.filter((c) => c.is_active), ...data.results.filter((c) => !c.is_active)] : [];

  return (
    <View style={styles.screen}>
      <StackHeader eyebrow="MY WORKSHOP" title="My courses" />
      <ScrollView
        contentContainerStyle={{ padding: space.lg, gap: space.md, paddingBottom: 40 + insets.bottom }}
        refreshControl={<RefreshControl refreshing={list.isRefetching} onRefresh={() => void list.refetch()} />}
        keyboardShouldPersistTaps="handled"
      >
        {problem ? <Text style={{ color: colors.destructive }}>{problem}</Text> : null}
        {data && !data.editable ? (
          <View style={styles.note}>
            <Text variant="small">
              {"Your listing is being reviewed or is on hold, so courses can't be changed just now."}
            </Text>
          </View>
        ) : null}

        {editing ? (
          <CourseForm
            course={editing === "new" ? null : editing}
            showOnSave={editing !== "new" && editing.id === copyId}
            onCancel={() => setEditing(null)}
            onSaved={() => {
              setEditing(null);
              refresh();
            }}
          />
        ) : data?.editable ? (
          <Button label="Add a course" icon={<Plus size={18} color="#fff" />} onPress={() => setEditing("new")} />
        ) : null}

        {data?.online?.length ? (
          <View style={{ gap: space.sm }}>
            <Text variant="title">Online courses</Text>
            {data.online.map((course) => (
              <View key={course.id} style={[styles.card, course.is_active ? null : { opacity: 0.7 }]}>
                <View style={[styles.tag, { backgroundColor: colors.brandSoft }]}>
                  <PlayCircle size={13} color={colors.brand} />
                  <Text style={[styles.tagText, { color: colors.brand }]}>{course.is_active ? "Online videos" : "Paused"}</Text>
                </View>
                <Text variant="heading" style={{ marginTop: space.xs }}>
                  {course.title}
                </Text>
                <Text variant="small">
                  {course.lessons} {course.lessons === 1 ? "lesson" : "lessons"} · {course.learners}{" "}
                  {course.learners === 1 ? "learner" : "learners"} · {course.price ? cedis(course.price) : "Free"}
                </Text>
                <Button
                  label="Add lessons"
                  tone="outline"
                  icon={<Plus size={16} color={colors.brand} />}
                  onPress={() => router.push({ pathname: "/trainer/videos", params: { course: String(course.id) } })}
                  style={{ marginTop: space.sm }}
                />
              </View>
            ))}
            <Text variant="small">{"Change a course's lessons, page and price in the course studio on the website."}</Text>
          </View>
        ) : null}

        {!data ? (
          <>
            <Skeleton style={{ height: 110 }} />
            <Skeleton style={{ height: 110 }} />
          </>
        ) : courses.length === 0 ? (
          <EmptyState title="No courses yet" body="Add the training you teach, so trainees can find and join it." />
        ) : (
          courses.map((course) => (
            <CourseCard
              key={course.id}
              course={course}
              editable={data.editable}
              busy={(show.isPending && show.variables?.id === course.id) || (copy.isPending && copy.variables === course.id)}
              onEdit={() => setEditing(course)}
              onCopy={() => copy.mutate(course.id)}
              onShow={(shown) => {
                setProblem(null);
                show.mutate({ id: course.id, shown });
              }}
            />
          ))
        )}
      </ScrollView>
    </View>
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
  const next = course.dates[0];
  return (
    <View style={[styles.card, course.is_active ? null : { opacity: 0.7 }]}>
      <View style={styles.tag}>
        {course.is_active ? <Store size={13} color={colors.foreground} /> : <EyeOff size={13} color={colors.mutedForeground} />}
        <Text style={styles.tagText}>{course.is_active ? "At my workshop" : "Paused"}</Text>
      </View>
      <Text variant="heading" style={{ marginTop: space.xs }}>
        {course.title}
      </Text>
      <Text variant="small">
        {course.trade_other || course.trade.name}
        {course.weekly_schedule ? ` · ${course.weekly_schedule}` : ""}
      </Text>
      {course.is_active ? (
        <Text style={{ marginTop: space.sm }}>
          {cedis(course.fee)} ·{" "}
          {next ? (
            <Text style={{ color: colors.visit, fontFamily: fonts.bold }}>
              Starts {course.dates.map((date) => shortDate(date.start_date)).join(", ")}
            </Text>
          ) : (
            "No start date"
          )}
          {next?.places_remaining != null ? ` · ${next.places_remaining} places left` : ""}
        </Text>
      ) : (
        <Text variant="small" style={{ marginTop: space.sm }}>
          Hidden from trainees. Its enquiries and reviews are kept.
        </Text>
      )}
      {course.needs_date ? (
        <Pressable onPress={onEdit} style={styles.warn} accessibilityRole="button">
          <Text style={styles.warnText}>No start date coming up. Add one so trainees can join.</Text>
        </Pressable>
      ) : null}
      {editable ? (
        <View style={styles.actions}>
          <Button label="Edit" tone="outline" icon={<Pencil size={16} color={colors.brand} />} onPress={onEdit} disabled={busy} style={{ flex: 1 }} />
          <Button label="Copy" tone="outline" icon={<Copy size={16} color={colors.brand} />} onPress={onCopy} disabled={busy} style={{ flex: 1 }} />
          <Button
            label={course.is_active ? "Pause" : "Show"}
            tone="outline"
            icon={course.is_active ? <EyeOff size={16} color={colors.brand} /> : <Eye size={16} color={colors.brand} />}
            onPress={() => onShow(!course.is_active)}
            busy={busy}
            style={{ flex: 1 }}
          />
        </View>
      ) : null}
    </View>
  );
}

function nextMonths(): PickerOption[] {
  const now = new Date();
  return Array.from({ length: 13 }, (_, i) => {
    const month = new Date(now.getFullYear(), now.getMonth() + i, 1);
    return {
      value: `${month.getFullYear()}-${String(month.getMonth() + 1).padStart(2, "0")}`,
      label: month.toLocaleDateString("en-GB", { month: "long", year: "numeric" }),
    };
  });
}

const DAYS: PickerOption[] = Array.from({ length: 31 }, (_, i) => ({ value: String(i + 1), label: String(i + 1) }));

function CourseForm({
  course,
  showOnSave,
  onCancel,
  onSaved,
}: {
  course: TrainerCourse | null;
  showOnSave: boolean;
  onCancel: () => void;
  onSaved: () => void;
}) {
  const trades = useQuery({ queryKey: ["trade-choices"], queryFn: api.tradeChoices, staleTime: 3_600_000 });
  const [form, setForm] = useState<CourseInput>(() => courseInput(course));
  const [trade, setTrade] = useState(course ? (course.trade_other ? OTHER : String(course.trade.id)) : "");
  const [length, setLength] = useState(() =>
    course ? String(course.duration_weeks % WEEKS_PER_MONTH === 0 ? course.duration_weeks / WEEKS_PER_MONTH : course.duration_weeks) : "",
  );
  const [unit, setUnit] = useState(course && course.duration_weeks % WEEKS_PER_MONTH !== 0 ? "weeks" : "months");
  const [month, setMonth] = useState("");
  const [day, setDay] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const months = nextMonths();

  const tradeOptions: PickerOption[] = [
    { value: "", label: "Choose a trade" },
    ...(trades.data ?? []).map((item) => ({ value: String(item.id), label: item.name })),
    { value: OTHER, label: "Others (describe)" },
  ];

  const set = <K extends keyof CourseInput>(key: K, value: CourseInput[K]) => setForm((now) => ({ ...now, [key]: value }));

  function addDate() {
    if (!month || !day) return;
    const date = `${month}-${day.padStart(2, "0")}`;
    if (Number.isNaN(new Date(date).getTime()) || form.dates.includes(date)) return;
    set("dates", [...form.dates, date].sort());
    setDay("");
  }

  const save = useMutation({
    mutationFn: async () => {
      const amount = Number(length);
      const input: CourseInput = {
        ...form,
        trade_id: trade && trade !== OTHER ? Number(trade) : null,
        trade_other: trade === OTHER ? form.trade_other : "",
        duration_weeks: unit === "months" ? amount * WEEKS_PER_MONTH : amount,
      };
      let saved = course ? await trainerCourses.save(course.id, input) : await trainerCourses.add(input);
      if (showOnSave && !saved.is_active) saved = await trainerCourses.show(saved.id, true);
      return saved;
    },
    onSuccess: onSaved,
    onError: (error: Error & { fields?: Record<string, string> }) =>
      setErrors(error.fields && Object.keys(error.fields).length ? error.fields : { detail: error.message }),
  });

  return (
    <View style={[styles.card, { borderColor: colors.brand, gap: space.md }]}>
      <Text variant="title">{course ? "Change this course" : "Add a course at your workshop"}</Text>
      {errors.detail ? <Text style={{ color: colors.destructive }}>{errors.detail}</Text> : null}

      <View style={{ gap: space.xs }}>
        <Text variant="label">Trade</Text>
        <SelectChip title="Trade" options={tradeOptions} value={trade} onPick={setTrade} searchPlaceholder="Search trades" />
        {errors.trade_id ? <Text style={styles.error}>{errors.trade_id}</Text> : null}
      </View>
      {trade === OTHER ? (
        <Field label="Your skill" value={form.trade_other} onChangeText={(text) => set("trade_other", text)} maxLength={80} error={errors.trade_other} />
      ) : null}
      <Field
        label="Course name"
        value={form.title}
        onChangeText={(text) => set("title", text)}
        placeholder="For example: Welding and fabrication"
        maxLength={200}
        error={errors.title}
      />
      <Field
        label="Fee (GH₵)"
        value={form.fee}
        onChangeText={(text) => set("fee", text.replace(/[^\d.]/g, ""))}
        keyboardType="decimal-pad"
        error={errors.fee}
      />
      <View style={{ gap: space.xs }}>
        <Text variant="label">How long</Text>
        <View style={{ flexDirection: "row", gap: space.sm, alignItems: "flex-start" }}>
          <View style={{ width: 90 }}>
            <Field label="Number" value={length} onChangeText={(text) => setLength(text.replace(/\D/g, ""))} keyboardType="number-pad" />
          </View>
          <View style={{ flexDirection: "row", gap: space.sm, marginTop: 26 }}>
            {(["weeks", "months"] as const).map((option) => (
              <Pressable
                key={option}
                onPress={() => setUnit(option)}
                accessibilityRole="radio"
                accessibilityState={{ checked: unit === option }}
                style={[styles.pill, unit === option ? styles.pillOn : null]}
              >
                <Text style={[styles.pillText, unit === option ? { color: colors.brand } : null]}>{option}</Text>
              </Pressable>
            ))}
          </View>
        </View>
        {errors.duration_weeks ? <Text style={styles.error}>{errors.duration_weeks}</Text> : null}
      </View>
      <Field
        label="Days and times (optional)"
        value={form.weekly_schedule}
        onChangeText={(text) => set("weekly_schedule", text)}
        placeholder="For example: Mon to Thu, 8am to 2pm"
        maxLength={200}
        error={errors.weekly_schedule}
      />
      <Field
        label="Places in each group (optional)"
        value={form.capacity == null ? "" : String(form.capacity)}
        onChangeText={(text) => set("capacity", text ? Number(text.replace(/\D/g, "")) : null)}
        keyboardType="number-pad"
        error={errors.capacity}
      />

      <View style={{ gap: space.sm }}>
        <Text variant="label">Start dates</Text>
        <View style={styles.wrap}>
          {form.dates.map((date) => (
            <Pressable
              key={date}
              onPress={() => set("dates", form.dates.filter((item) => item !== date))}
              style={[styles.pill, styles.pillOn]}
              accessibilityRole="button"
              accessibilityLabel={`Remove ${shortDate(date)}`}
            >
              <Text style={[styles.pillText, { color: colors.brand }]}>{shortDate(date)}</Text>
              <X size={14} color={colors.brand} />
            </Pressable>
          ))}
        </View>
        <View style={[styles.wrap, { alignItems: "center" }]}>
          <SelectChip title="Month" label="Month" options={[{ value: "", label: "Choose" }, ...months]} value={month} onPick={setMonth} />
          <SelectChip title="Day" label="Day" options={[{ value: "", label: "Choose" }, ...DAYS]} value={day} onPick={setDay} />
          <Button label="Add date" tone="soft" icon={<Plus size={16} color={colors.brand} />} onPress={addDate} disabled={!month || !day} />
        </View>
        <Text variant="small">{'Add every start you plan, so your course stays in "Starting soon".'}</Text>
        {errors.dates ? <Text style={styles.error}>{errors.dates}</Text> : null}
      </View>

      <Button label="Save course" onPress={() => save.mutate()} busy={save.isPending} />
      <Button label="Cancel" tone="soft" onPress={onCancel} />
      <Text variant="small" style={{ textAlign: "center" }}>
        Goes live on your page as soon as you save.
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.background },
  card: { backgroundColor: colors.card, borderRadius: radius.lg, borderWidth: 1, borderColor: colors.border, padding: space.md },
  tag: {
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
    alignSelf: "flex-start",
    backgroundColor: colors.muted,
    borderRadius: 999,
    paddingHorizontal: 8,
    paddingVertical: 2,
  },
  tagText: { fontFamily: fonts.bold, fontSize: 12, color: colors.foreground },
  warn: { marginTop: space.sm, backgroundColor: colors.warnBg, borderRadius: radius.md, padding: space.sm },
  warnText: { fontFamily: fonts.semibold, fontSize: 13, color: colors.warn },
  actions: { flexDirection: "row", gap: space.sm, marginTop: space.md },
  note: { backgroundColor: colors.muted, borderRadius: radius.md, padding: space.md },
  wrap: { flexDirection: "row", flexWrap: "wrap", gap: space.sm },
  pill: {
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
    borderWidth: 1.5,
    borderColor: colors.border,
    borderRadius: 999,
    paddingHorizontal: space.md,
    minHeight: 40,
  },
  pillOn: { borderColor: colors.brand, backgroundColor: colors.brandSoft },
  pillText: { fontFamily: fonts.semibold, fontSize: 14, color: colors.foreground },
  error: { color: colors.destructive, fontSize: 13 },
});
