import { router, type Href } from "expo-router";
import { Pressable, StyleSheet, View } from "react-native";

import { PolicyPage, PolicySection, PolicyText } from "@/components/Policy";
import { Text } from "@/components/Text";
import { fill, RETURNS, TERMS, TERMS_SECTIONS } from "@/content/policies";
import { PRIVACY } from "@/content/privacy";
import { colors, fonts, space } from "@/theme/tokens";

/**
 * The marketplace terms of sale, in the app: the website's words
 * (/marketplace/terms, MarketTerms in its messages), without opening it.
 */
export default function TermsScreen() {
  return (
    <PolicyPage eyebrow="MARKETPLACE" title="Terms of sale" updated={TERMS.updated}>
      <View style={{ gap: space.sm }}>
        <Text variant="title" accessibilityRole="header">
          {TERMS.title}
        </Text>
        <PolicyText>{fill(TERMS.intro)}</PolicyText>
      </View>
      {TERMS_SECTIONS.map((key) => (
        <PolicySection key={key} title={TERMS[key].title}>
          <PolicyText>{fill(TERMS[key].body)}</PolicyText>
        </PolicySection>
      ))}
      <View style={styles.more}>
        {/* (Typed as routes by hand until the next `expo start` lists the new screens.) */}
        <Link label={RETURNS.title} to={"/returns" as Href} />
        <Link label={PRIVACY.title} to={"/privacy" as Href} />
      </View>
    </PolicyPage>
  );
}

function Link({ label, to }: { label: string; to: Href }) {
  return (
    <Pressable onPress={() => router.push(to)} accessibilityRole="link" style={styles.link} hitSlop={4}>
      <Text style={styles.linkText}>{label}</Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  more: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: space.lg,
    paddingTop: space.lg,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: colors.border,
  },
  link: { minHeight: 44, justifyContent: "center" },
  linkText: { fontFamily: fonts.semibold, fontSize: 15, color: colors.brand },
});
