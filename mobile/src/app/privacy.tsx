import { LockKeyhole } from "lucide-react-native";
import { StyleSheet, View } from "react-native";

import { PolicyNote, PolicyPage, PolicySection, PolicyText } from "@/components/Policy";
import { Text } from "@/components/Text";
import { fill } from "@/content/policies";
import { PRIVACY, shows, type PrivacyBlock } from "@/content/privacy";
import { colors, fonts, radius, space } from "@/theme/tokens";

const VALUES = { contact: PRIVACY.contact, updated: PRIVACY.updated };

/**
 * The privacy policy, in the app: the website's words (/privacy), from the
 * copy in content/privacy.ts. The website's tables are stacked here, the
 * thing first and why under it, because two columns do not fit a phone.
 */
export default function PrivacyScreen() {
  return (
    <PolicyPage eyebrow={PRIVACY.eyebrow.toUpperCase()} title={PRIVACY.title} updated={`Last updated ${PRIVACY.updated}`}>
      <PolicyText>{fill(PRIVACY.intro)}</PolicyText>
      {PRIVACY.contact ? null : (
        <PolicyNote tone="warn" lead={PRIVACY.unfinished.title}>
          {PRIVACY.unfinished.body}
        </PolicyNote>
      )}
      {PRIVACY.sections.map((section) => (
        <PolicySection key={section.id} title={section.title}>
          {section.blocks.filter((block) => shows(block)).map((block, index) => (
            <Block key={index} block={block} />
          ))}
        </PolicySection>
      ))}
    </PolicyPage>
  );
}

function Block({ block }: { block: PrivacyBlock }) {
  switch (block.kind) {
    case "p":
      return <PolicyText lead={block.lead}>{fill(block.text, VALUES)}</PolicyText>;
    case "note":
      return (
        <PolicyNote tone={block.warn ? "warn" : "plain"} lead={block.lead}>
          {fill(block.text, VALUES)}
        </PolicyNote>
      );
    case "h":
      return (
        <Text variant="heading" style={styles.subheading}>
          {block.text}
        </Text>
      );
    case "rows":
      return (
        <View style={styles.table}>
          {block.rows.map(([what, why], index) => (
            <View key={what} style={[styles.row, index > 0 ? styles.rowRule : null]}>
              <Text variant="label">{what}</Text>
              <Text style={styles.why}>{why}</Text>
            </View>
          ))}
        </View>
      );
    case "list":
      return (
        <View style={{ gap: space.md }}>
          {block.items.map((item) => (
            <View key={item.lead} style={styles.point}>
              <LockKeyhole size={15} color={colors.brand} style={{ marginTop: 4 }} />
              <View style={{ flex: 1 }}>
                <PolicyText lead={item.lead}>{item.text}</PolicyText>
              </View>
            </View>
          ))}
        </View>
      );
  }
}

const styles = StyleSheet.create({
  subheading: { marginTop: space.sm },
  table: {
    borderRadius: radius.lg,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
    backgroundColor: colors.card,
    overflow: "hidden",
  },
  row: { gap: 2, paddingHorizontal: space.md, paddingVertical: space.md },
  rowRule: { borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: colors.border },
  why: { fontFamily: fonts.regular, fontSize: 14, lineHeight: 20, color: colors.mutedForeground },
  point: { flexDirection: "row", gap: space.sm },
});
