import { router, type Href } from "expo-router";
import { Pressable, StyleSheet, View } from "react-native";

import { PolicyNote, PolicyPage, PolicySection, PolicyText } from "@/components/Policy";
import { Text } from "@/components/Text";
import { fill, RETURNS, RETURNS_SECTIONS } from "@/content/policies";
import { colors, fonts, space } from "@/theme/tokens";

/**
 * Returns and refunds, in the app: the website's words (/returns, Returns in
 * its messages). The checkout and every product page link here. The returns
 * window is buyer protection's hold (3 days), so every refund promised is
 * money Fliiptech still holds.
 */
export default function ReturnsScreen() {
  return (
    <PolicyPage eyebrow="MARKETPLACE" title={RETURNS.title} updated={RETURNS.updated}>
      <PolicyNote tone="good">{fill(RETURNS.summary)}</PolicyNote>
      {RETURNS_SECTIONS.map((key) => (
        <PolicySection key={key} title={RETURNS[key].title}>
          <PolicyText>{fill(RETURNS[key].body)}</PolicyText>
        </PolicySection>
      ))}
      <View style={styles.more}>
        <Text variant="small">{RETURNS.more}</Text>
        {/* (Typed as a route by hand until the next `expo start` lists the new screen.) */}
        <Pressable
          onPress={() => router.push("/terms" as Href)}
          accessibilityRole="link"
          style={styles.link}
          hitSlop={4}
        >
          <Text style={styles.linkText}>{RETURNS.termsLink}</Text>
        </Pressable>
      </View>
    </PolicyPage>
  );
}

const styles = StyleSheet.create({
  more: {
    paddingTop: space.lg,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: colors.border,
  },
  link: { minHeight: 44, justifyContent: "center", alignSelf: "flex-start" },
  linkText: { fontFamily: fonts.semibold, fontSize: 15, color: colors.brand },
});
