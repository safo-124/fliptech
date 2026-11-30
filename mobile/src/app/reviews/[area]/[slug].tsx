import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { router, useLocalSearchParams } from "expo-router";
import { BadgeCheck, LogIn, Star } from "lucide-react-native";
import { useState } from "react";
import { Pressable, ScrollView, StyleSheet, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { Button, Field } from "@/components/Form";
import { StackHeader } from "@/components/StackHeader";
import { Stars } from "@/components/Stars";
import { ErrorState, Skeleton } from "@/components/States";
import { Text } from "@/components/Text";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { shortDate } from "@/lib/format";
import type { CentreReview, CentreReviewPage } from "@/lib/types";
import { colors, fonts, radius, space } from "@/theme/tokens";

const NAMES = ["Poor", "Fair", "Good", "Very good", "Excellent"];

/** A training centre's reviews: the stars, what trainees mention, every
    review with the centre's reply, and "How was your training?" for
    somebody who contacted it through Fliiptech a week ago (the server
    decides who may; backend providers/centre_reviews.py). Opened from the
    workshop screen and from the review invitation. */
export default function CentreReviewsScreen() {
  const { area, slug, write } = useLocalSearchParams<{ area: string; slug: string; write?: string }>();
  const insets = useSafeAreaInsets();
  const auth = useAuth();
  const workshop = useQuery({ queryKey: ["workshop", area, slug], queryFn: () => api.workshop(area, slug) });
  const id = workshop.data?.id;
  const reviews = useQuery({
    queryKey: ["centre-reviews", id, auth.signedIn],
    queryFn: () => api.centreReviews(id!),
    enabled: Boolean(id),
  });

  if (workshop.isError || reviews.isError) {
    const error = workshop.error ?? reviews.error;
    return (
      <View style={styles.screen}>
        <StackHeader title="Reviews" />
        <ErrorState message={error?.message ?? ""} onRetry={() => void reviews.refetch()} />
      </View>
    );
  }
  if (!workshop.data || !reviews.data) {
    return (
      <View style={styles.screen}>
        <StackHeader title="Reviews" />
        <View style={{ padding: space.lg, gap: space.md }}>
          <Skeleton style={{ height: 120 }} />
          <Skeleton style={{ height: 90 }} />
        </View>
      </View>
    );
  }

  const page = reviews.data;
  const { summary } = page;
  return (
    <View style={styles.screen}>
      <StackHeader eyebrow={workshop.data.name.toUpperCase()} title="Reviews" />
      <ScrollView contentContainerStyle={{ padding: space.lg, gap: space.lg, paddingBottom: 40 + insets.bottom }}>
        {summary.count ? (
          <View style={styles.card}>
            <View style={{ flexDirection: "row", alignItems: "center", gap: space.lg }}>
              <View style={{ alignItems: "center" }}>
                <Text style={styles.big}>{summary.average?.toFixed(1)}</Text>
                <Stars value={summary.average ?? 0} />
                <Text variant="small">
                  {summary.count} {summary.count === 1 ? "review" : "reviews"}
                </Text>
              </View>
              <View style={{ flex: 1, gap: 4 }}>
                {["5", "4", "3", "2", "1"].map((stars) => {
                  const n = summary.spread[stars] ?? 0;
                  return (
                    <View key={stars} style={styles.spreadRow}>
                      <Text variant="small" style={{ width: 12 }}>
                        {stars}
                      </Text>
                      <View style={styles.bar}>
                        <View style={[styles.barFill, { width: `${(n / summary.count) * 100}%` }]} />
                      </View>
                      <Text variant="small" style={{ width: 22, textAlign: "right" }}>
                        {n}
                      </Text>
                    </View>
                  );
                })}
              </View>
            </View>
            {summary.praise.length ? (
              <View style={{ marginTop: space.md }}>
                <Text variant="label">Trainees often mention</Text>
                <View style={styles.chips}>
                  {summary.praise.map((item) => (
                    <View key={item.key} style={styles.chip}>
                      <Text style={styles.chipText}>
                        {item.label} · {item.count}
                      </Text>
                    </View>
                  ))}
                </View>
              </View>
            ) : null}
          </View>
        ) : null}

        <WriteReview
          providerId={workshop.data.id}
          centre={workshop.data.name}
          page={page}
          startOpen={write === "1"}
        />

        {page.results.length === 0 ? (
          <Text variant="small">
            No reviews yet. Trainees who contacted this centre through Fliiptech can review it a week later.
          </Text>
        ) : (
          page.results.map((review) => <ReviewCard key={review.id} review={review} />)
        )}
      </ScrollView>
    </View>
  );
}

function WriteReview({
  providerId,
  centre,
  page,
  startOpen,
}: {
  providerId: number;
  centre: string;
  page: CentreReviewPage;
  startOpen: boolean;
}) {
  const client = useQueryClient();
  const mine = page.mine;
  const [open, setOpen] = useState(startOpen);
  const [rating, setRating] = useState(mine?.rating ?? 0);
  const [praise, setPraise] = useState<string[]>(mine?.praise.map((item) => item.key) ?? []);
  const [body, setBody] = useState(mine?.body ?? "");
  const send = useMutation({
    mutationFn: () => api.sendCentreReview(providerId, { rating, praise, body: body.trim() }),
    onSuccess: () => {
      setOpen(false);
      void client.invalidateQueries({ queryKey: ["centre-reviews", providerId] });
      void client.invalidateQueries({ queryKey: ["workshop"] });
    },
  });

  if (!page.may_review) {
    if (page.reason === "sign_in") {
      return (
        <Button
          label="Sign in to write a review"
          tone="outline"
          icon={<LogIn size={18} color={colors.brand} />}
          onPress={() => router.push({ pathname: "/sign-in", params: { why: "to review this training centre" } })}
        />
      );
    }
    return (
      <View style={styles.note}>
        <Text variant="small">
          {page.reason === "too_soon" && page.ready_on
            ? `You can review this centre from ${shortDate(page.ready_on)}, a week after you contacted it.`
            : page.reason_text}
        </Text>
      </View>
    );
  }

  if (!open) {
    return (
      <Button
        label={mine ? "Change your review" : "Write a review"}
        tone="outline"
        icon={<Star size={18} color={colors.warn} fill={colors.warn} />}
        onPress={() => setOpen(true)}
      />
    );
  }

  return (
    <View style={[styles.card, { borderColor: colors.brand }]}>
      <Text variant="small">{centre}</Text>
      <Text variant="title">How was your training?</Text>
      <View style={styles.picker} accessibilityRole="radiogroup" accessibilityLabel="Your stars">
        {[1, 2, 3, 4, 5].map((n) => (
          <Pressable
            key={n}
            onPress={() => setRating(n)}
            accessibilityRole="radio"
            accessibilityState={{ checked: rating === n }}
            accessibilityLabel={NAMES[n - 1]}
            hitSlop={6}
          >
            <Star size={38} color={n <= rating ? colors.warn : colors.border} fill={n <= rating ? colors.warn : "transparent"} />
          </Pressable>
        ))}
      </View>
      <Text style={styles.starName}>{rating ? NAMES[rating - 1] : " "}</Text>

      <Text variant="label" style={{ marginTop: space.md }}>
        What was good? <Text variant="small">(tap any)</Text>
      </Text>
      <View style={styles.chips}>
        {page.praise_options.map((option) => {
          const on = praise.includes(option.key);
          return (
            <Pressable
              key={option.key}
              onPress={() => setPraise((now) => (on ? now.filter((key) => key !== option.key) : [...now, option.key]))}
              accessibilityRole="checkbox"
              accessibilityState={{ checked: on }}
              style={[styles.chip, on ? styles.chipOn : null]}
            >
              <Text style={[styles.chipText, on ? { color: colors.brand } : null]}>{option.label}</Text>
            </Pressable>
          );
        })}
      </View>

      <View style={{ marginTop: space.md }}>
        <Field
          label="Tell others more (optional)"
          value={body}
          onChangeText={setBody}
          multiline
          maxLength={1000}
          hint="Shown with your first name and initial. Your phone number is never shown."
        />
      </View>
      {send.isError ? <Text style={{ color: colors.destructive, marginTop: space.sm }}>{send.error.message}</Text> : null}
      <View style={{ gap: space.sm, marginTop: space.md }}>
        <Button label="Post review" onPress={() => send.mutate()} busy={send.isPending} disabled={!rating} />
        <Button label="Cancel" tone="soft" onPress={() => setOpen(false)} />
      </View>
    </View>
  );
}

function ReviewCard({ review }: { review: CentreReview }) {
  return (
    <View style={styles.card}>
      <View style={{ flexDirection: "row", justifyContent: "space-between", gap: space.sm }}>
        <Text style={styles.name}>{review.name}</Text>
        <Text variant="small">{shortDate(review.created_at)}</Text>
      </View>
      <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm, marginTop: 4, flexWrap: "wrap" }}>
        <Stars value={review.rating} size={14} />
        {review.via_fliiptech ? (
          <View style={styles.via}>
            <BadgeCheck size={12} color={colors.brand} />
            <Text style={styles.viaText}>Contacted through Fliiptech</Text>
          </View>
        ) : null}
      </View>
      {review.praise.length ? (
        <Text variant="small" style={{ marginTop: space.sm }}>
          {review.praise.map((item) => item.label).join(" · ")}
        </Text>
      ) : null}
      {review.body ? <Text style={{ marginTop: space.sm }}>{review.body}</Text> : null}
      {review.reply ? (
        <View style={styles.reply}>
          <Text style={styles.replyTitle}>Reply from the centre</Text>
          <Text>{review.reply}</Text>
        </View>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.background },
  card: {
    backgroundColor: colors.card,
    borderRadius: radius.lg,
    borderWidth: 1,
    borderColor: colors.border,
    padding: space.md,
  },
  big: { fontFamily: fonts.extrabold, fontSize: 40, lineHeight: 44, color: colors.foreground },
  spreadRow: { flexDirection: "row", alignItems: "center", gap: 6 },
  bar: { flex: 1, height: 8, borderRadius: 8, backgroundColor: colors.muted, overflow: "hidden" },
  barFill: { height: 8, backgroundColor: colors.warn },
  chips: { flexDirection: "row", flexWrap: "wrap", gap: space.sm, marginTop: space.sm },
  chip: {
    borderWidth: 1.5,
    borderColor: colors.border,
    borderRadius: 999,
    paddingHorizontal: space.md,
    paddingVertical: 8,
    minHeight: 40,
    justifyContent: "center",
  },
  chipOn: { borderColor: colors.brand, backgroundColor: colors.brandSoft },
  chipText: { fontFamily: fonts.semibold, fontSize: 13, color: colors.foreground },
  picker: { flexDirection: "row", justifyContent: "center", gap: space.sm, marginTop: space.md },
  starName: { textAlign: "center", fontFamily: fonts.bold, marginTop: space.xs },
  note: { backgroundColor: colors.muted, borderRadius: radius.md, padding: space.md },
  name: { fontFamily: fonts.bold, fontSize: 15, color: colors.foreground },
  via: {
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
    backgroundColor: colors.brandSoft,
    borderRadius: 999,
    paddingHorizontal: 8,
    paddingVertical: 2,
  },
  viaText: { fontFamily: fonts.semibold, fontSize: 11, color: colors.brand },
  reply: { marginTop: space.sm, backgroundColor: colors.brandSoft, borderRadius: radius.md, padding: space.sm },
  replyTitle: { fontFamily: fonts.bold, fontSize: 12, color: colors.brand, marginBottom: 2 },
});
