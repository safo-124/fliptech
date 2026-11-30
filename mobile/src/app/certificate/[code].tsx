import { useQuery } from "@tanstack/react-query";
import { LinearGradient } from "expo-linear-gradient";
import { router, useLocalSearchParams, type Href } from "expo-router";
import { AlertTriangle, ArrowRight, BadgeCheck, Clock3, PlayCircle, Share2 } from "lucide-react-native";
import { Platform, Pressable, ScrollView, Share, StyleSheet, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { BrandMark } from "@/components/BrandMark";
import { Button } from "@/components/Form";
import { StackHeader } from "@/components/StackHeader";
import { EmptyState, ErrorState, Skeleton } from "@/components/States";
import { Text } from "@/components/Text";
import { BRAND, CERTIFICATE, fill, plural, teachingTime } from "@/content/policies";
import { api, ApiError } from "@/lib/api";
import { SITE_URL } from "@/lib/config";
import { longDate } from "@/lib/format";
import { appPath } from "@/lib/links";
import type { CertificateCheck } from "@/lib/types";
import { colors, fonts, radius, shadow, space } from "@/theme/tokens";

/** The website's paper colour, oklch(0.993 0.008 85). */
const PAPER = "#fefcf6";
const SERIF = Platform.select({ ios: "Georgia", default: "serif" });

/**
 * A course certificate, in the app, as the website shows it at
 * /certificates/<code>: whether it still stands, then the certificate
 * itself, to share. Anyone with the code can open it (a shared link opens
 * here), and the words are the website's (Certificate in its messages).
 */
export default function CertificateScreen() {
  const { code } = useLocalSearchParams<{ code: string }>();
  const insets = useSafeAreaInsets();
  const query = useQuery({
    queryKey: ["certificate", code],
    queryFn: () => api.certificate(String(code)),
    enabled: Boolean(code),
    // A code that was never issued will not appear by asking again.
    retry: (count, error) => !(error instanceof ApiError && error.status === 404) && count < 2,
  });
  const missing = query.error instanceof ApiError && query.error.status === 404;

  return (
    <View style={styles.screen}>
      <StackHeader eyebrow="COURSE" title="Certificate" />
      {query.isPending ? (
        <View style={{ padding: space.lg, gap: space.md }}>
          <Skeleton style={{ height: 56 }} />
          <Skeleton style={{ height: 460, borderRadius: 26 }} />
        </View>
      ) : missing ? (
        <View style={{ paddingTop: space.lg }}>
          <EmptyState title={CERTIFICATE.notFound} body="No certificate has that code. Check it against the printout or the link you were sent." />
        </View>
      ) : query.isError || !query.data ? (
        <ErrorState message="The certificate did not load." onRetry={() => void query.refetch()} />
      ) : (
        <ScrollView contentContainerStyle={[styles.content, { paddingBottom: insets.bottom + space.xxl }]}>
          <Standing revoked={query.data.is_revoked} />
          <Paper certificate={query.data} />
          <Actions certificate={query.data} />
          <Text variant="small">{fill(CERTIFICATE.about)}</Text>
        </ScrollView>
      )}
    </View>
  );
}

/** Genuine, or withdrawn by staff. */
function Standing({ revoked }: { revoked: boolean }) {
  if (revoked) {
    return (
      <View style={[styles.standing, styles.revoked]} accessibilityRole="alert">
        <AlertTriangle size={20} color={colors.destructive} />
        <Text style={[styles.standingText, { color: colors.foreground }]}>
          <Text style={{ fontFamily: fonts.bold }}>{CERTIFICATE.revokedTitle} </Text>
          {fill(CERTIFICATE.revokedBody)}
        </Text>
      </View>
    );
  }
  return (
    <View style={[styles.standing, styles.genuine]}>
      <BadgeCheck size={20} color={colors.visit} />
      <Text style={[styles.standingText, { color: colors.visit, fontFamily: fonts.semibold }]}>{fill(CERTIFICATE.genuine)}</Text>
    </View>
  );
}

/** The certificate itself, in the website's frame: brand gradient edge, warm paper, a seal. */
function Paper({ certificate }: { certificate: CertificateCheck }) {
  const time = teachingTime(certificate.total_seconds);
  return (
    <LinearGradient
      colors={[colors.brandViolet, colors.brand, colors.brandPink]}
      start={{ x: 0, y: 0 }}
      end={{ x: 1, y: 1 }}
      style={styles.frame}
    >
      <View style={styles.paper}>
        <View style={styles.inset} pointerEvents="none" />
        <View style={styles.brand}>
          <BrandMark size={34} />
          <Text style={styles.brandName}>{BRAND}</Text>
        </View>

        <Text style={styles.heading}>{CERTIFICATE.heading.toUpperCase()}</Text>
        <Text style={styles.quiet}>{CERTIFICATE.certifies}</Text>
        <Text style={styles.name} accessibilityRole="header">
          {certificate.trainee_name}
        </Text>
        <View style={styles.rule} />
        <Text style={styles.quiet}>{CERTIFICATE.completed}</Text>
        <Text style={styles.course}>{certificate.course_name}</Text>

        <View style={styles.facts}>
          {certificate.trade_name ? <Text style={styles.fact}>{certificate.trade_name}</Text> : null}
          {certificate.area_name ? <Text style={styles.fact}>{certificate.area_name}</Text> : null}
          <View style={styles.factIcon}>
            <PlayCircle size={14} color={colors.brand} />
            <Text style={styles.fact}>{plural(CERTIFICATE.lessons, certificate.lessons)}</Text>
          </View>
          {time ? (
            <View style={styles.factIcon}>
              <Clock3 size={14} color={colors.brand} />
              <Text style={styles.fact}>{time}</Text>
            </View>
          ) : null}
        </View>

        <View style={styles.foot}>
          <View style={styles.footSide}>
            <Text style={styles.footValue}>{longDate(certificate.issued_at)}</Text>
            <Text style={styles.footLabel}>{CERTIFICATE.issued.toUpperCase()}</Text>
          </View>
          <Seal />
          <View style={[styles.footSide, { alignItems: "flex-end" }]}>
            <Text style={[styles.footValue, styles.code]} selectable>
              {certificate.code}
            </Text>
            <Text style={[styles.footLabel, { textAlign: "right" }]}>{CERTIFICATE.checkCode.toUpperCase()}</Text>
          </View>
        </View>
      </View>
    </LinearGradient>
  );
}

function Seal() {
  return (
    <LinearGradient colors={[colors.sand, colors.peach, colors.coral]} start={{ x: 0, y: 0 }} end={{ x: 1, y: 1 }} style={styles.seal}>
      <View style={styles.sealInner}>
        <BadgeCheck size={22} color={colors.brandDeep} />
        <Text style={styles.sealText}>{CERTIFICATE.seal.toUpperCase()}</Text>
      </View>
    </LinearGradient>
  );
}

/** Share the link anyone can check, and back to the course. */
function Actions({ certificate }: { certificate: CertificateCheck }) {
  function share() {
    const address = `${SITE_URL}/certificates/${certificate.code}`;
    void Share.share({ message: `${fill(CERTIFICATE.shareText, { course: certificate.course_name })} ${address}` });
  }

  return (
    <View style={styles.actions}>
      <Button label={CERTIFICATE.share} icon={<Share2 size={18} color="#ffffff" />} onPress={share} style={{ flex: 1 }} />
      <Pressable
        onPress={() => router.push(appPath(certificate.course_path) as Href)}
        accessibilityRole="link"
        style={styles.seeCourse}
        hitSlop={4}
      >
        <Text style={styles.seeCourseText}>{CERTIFICATE.seeCourse}</Text>
        <ArrowRight size={16} color={colors.brand} />
      </Pressable>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.background },
  content: { paddingHorizontal: space.lg, paddingTop: space.xs, gap: space.lg },
  standing: { flexDirection: "row", alignItems: "flex-start", gap: space.md, padding: space.md, borderRadius: radius.xl },
  genuine: { backgroundColor: colors.visitBg },
  revoked: { backgroundColor: "#fde8e7", borderWidth: 1, borderColor: "#f6b9b5" },
  standingText: { flex: 1, fontFamily: fonts.regular, fontSize: 14, lineHeight: 20 },
  frame: { borderRadius: 26, padding: 3, ...shadow.card },
  paper: {
    borderRadius: 23,
    backgroundColor: PAPER,
    paddingHorizontal: space.xl,
    paddingVertical: space.xxl,
    alignItems: "center",
    overflow: "hidden",
  },
  inset: {
    position: "absolute",
    top: 12,
    left: 12,
    right: 12,
    bottom: 12,
    borderRadius: 18,
    borderWidth: 1,
    borderColor: "rgba(88, 28, 177, 0.15)",
  },
  brand: { flexDirection: "row", alignItems: "center", gap: space.sm },
  brandName: { fontFamily: fonts.extrabold, fontSize: 17, letterSpacing: -0.3, color: colors.brandDeep },
  heading: {
    marginTop: space.xl,
    fontFamily: fonts.extrabold,
    fontSize: 11,
    letterSpacing: 3,
    color: colors.brand,
    textAlign: "center",
  },
  quiet: { marginTop: space.lg, fontFamily: fonts.regular, fontSize: 13, color: colors.mutedForeground, textAlign: "center" },
  name: {
    marginTop: space.xs,
    fontFamily: SERIF,
    fontStyle: "italic",
    fontWeight: "700",
    fontSize: 32,
    lineHeight: 40,
    color: colors.brandDeep,
    textAlign: "center",
  },
  rule: { marginTop: space.sm, width: 150, height: 1, backgroundColor: "rgba(88, 28, 177, 0.3)" },
  course: {
    marginTop: space.sm,
    fontFamily: fonts.extrabold,
    fontSize: 21,
    lineHeight: 26,
    letterSpacing: -0.4,
    color: colors.brandDeep,
    textAlign: "center",
  },
  facts: {
    marginTop: space.md,
    flexDirection: "row",
    flexWrap: "wrap",
    justifyContent: "center",
    columnGap: space.lg,
    rowGap: space.xs,
  },
  factIcon: { flexDirection: "row", alignItems: "center", gap: 4 },
  fact: { fontFamily: fonts.regular, fontSize: 13, color: "rgba(23, 20, 38, 0.75)" },
  foot: { marginTop: space.xl, width: "100%", flexDirection: "row", alignItems: "flex-end", gap: space.sm },
  footSide: { flex: 1 },
  footValue: { fontFamily: fonts.bold, fontSize: 13, color: colors.brandDeep },
  code: { fontFamily: Platform.select({ ios: "Menlo", default: "monospace" }), letterSpacing: 1.5 },
  footLabel: {
    marginTop: 4,
    paddingTop: 4,
    borderTopWidth: 1,
    borderTopColor: "rgba(88, 28, 177, 0.2)",
    fontFamily: fonts.semibold,
    fontSize: 10,
    letterSpacing: 1,
    color: colors.mutedForeground,
  },
  seal: {
    width: 78,
    height: 78,
    borderRadius: 39,
    alignItems: "center",
    justifyContent: "center",
    borderWidth: 3,
    borderColor: "#ffffff",
  },
  sealInner: {
    width: 64,
    height: 64,
    borderRadius: 32,
    alignItems: "center",
    justifyContent: "center",
    borderWidth: 1.5,
    borderStyle: "dashed",
    borderColor: "rgba(38, 0, 90, 0.3)",
  },
  sealText: {
    marginTop: 2,
    fontFamily: fonts.extrabold,
    fontSize: 7,
    lineHeight: 8,
    letterSpacing: 0.6,
    color: colors.brandDeep,
    textAlign: "center",
  },
  actions: { flexDirection: "row", alignItems: "center", gap: space.md },
  seeCourse: { minHeight: 48, flexDirection: "row", alignItems: "center", gap: 6, paddingHorizontal: space.sm },
  seeCourseText: { fontFamily: fonts.bold, fontSize: 15, color: colors.brand },
});
