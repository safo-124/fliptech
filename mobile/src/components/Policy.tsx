import type { ReactNode } from "react";
import { ScrollView, StyleSheet, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { colors, fonts, radius, space } from "@/theme/tokens";

import { StackHeader } from "./StackHeader";
import { Text } from "./Text";

/**
 * A page of policy text in the app (privacy, marketplace terms, returns):
 * the title in the header, the date, then sections of plain paragraphs. The
 * same words as the website's page, laid out for a phone.
 */
export function PolicyPage({
  eyebrow,
  title,
  updated,
  children,
}: {
  eyebrow: string;
  title: string;
  updated: string;
  children: ReactNode;
}) {
  const insets = useSafeAreaInsets();
  return (
    <View style={styles.screen}>
      <StackHeader eyebrow={eyebrow} title={title} />
      <ScrollView contentContainerStyle={[styles.content, { paddingBottom: insets.bottom + space.xxl }]}>
        <Text variant="small">{updated}</Text>
        {children}
      </ScrollView>
    </View>
  );
}

export function PolicySection({ title, children }: { title: string; children: ReactNode }) {
  return (
    <View style={styles.section}>
      <Text variant="heading" accessibilityRole="header" style={styles.sectionTitle}>
        {title}
      </Text>
      {children}
    </View>
  );
}

/**
 * A paragraph, maybe opening with a few words in bold. Line breaks in the
 * text (the website's lists of points) are kept.
 */
export function PolicyText({ lead, children }: { lead?: string; children: string }) {
  return (
    <Text style={styles.body}>
      {lead ? <Text style={styles.lead}>{lead} </Text> : null}
      {children}
    </Text>
  );
}

/** A paragraph set apart in a box: `warn` for the website's warning colours, `good` for its green. */
export function PolicyNote({
  tone = "plain",
  lead,
  children,
}: {
  tone?: "plain" | "warn" | "good";
  lead?: string;
  children: string;
}) {
  return (
    <View style={[styles.note, NOTE_TONES[tone].box]}>
      <Text style={[styles.body, NOTE_TONES[tone].text]}>
        {lead ? <Text style={[styles.lead, NOTE_TONES[tone].text]}>{lead} </Text> : null}
        {children}
      </Text>
    </View>
  );
}

const NOTE_TONES = {
  plain: { box: { backgroundColor: colors.muted }, text: null },
  warn: { box: { backgroundColor: colors.warnBg, borderColor: colors.warn }, text: { color: colors.foreground } },
  good: { box: { backgroundColor: colors.visitBg }, text: { color: colors.visit, fontFamily: fonts.semibold } },
} as const;

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.background },
  content: { paddingHorizontal: space.lg, paddingTop: space.xs, gap: space.xl },
  section: { gap: space.sm },
  sectionTitle: { fontFamily: fonts.bold, fontSize: 17, lineHeight: 23, color: colors.brandDeep },
  body: { fontFamily: fonts.regular, fontSize: 15, lineHeight: 23, color: colors.foreground },
  lead: { fontFamily: fonts.semibold },
  note: {
    padding: space.md,
    borderRadius: radius.lg,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: "transparent",
  },
});
