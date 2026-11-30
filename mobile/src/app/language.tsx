import { Check } from "lucide-react-native";
import { ScrollView, StyleSheet, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { StackHeader } from "@/components/StackHeader";
import { Text } from "@/components/Text";
import { colors, fonts, radius, space } from "@/theme/tokens";

/**
 * The website's interface languages (frontend/src/i18n/config.ts, LOCALES),
 * each by the name its speakers use. The app is in English only for now;
 * Twi and Ga are being translated for the website first.
 */
const LANGUAGES = [
  { code: "en", name: "English", ready: true },
  { code: "tw", name: "Twi", ready: false },
  { code: "gaa", name: "Ga", ready: false },
] as const;

/** Which language the app is in, and which are coming. Nothing to switch yet. */
export default function LanguageScreen() {
  const insets = useSafeAreaInsets();
  return (
    <View style={styles.screen}>
      <StackHeader eyebrow="APP" title="Language" />
      <ScrollView contentContainerStyle={[styles.content, { paddingBottom: insets.bottom + space.xl }]}>
        <Text variant="small">
          The app is in English for now. Twi and Ga are being translated, and you will be able to choose them here when they are
          ready.
        </Text>
        <View accessibilityRole="radiogroup" style={{ gap: space.sm }}>
          {LANGUAGES.map((language) => (
            <View
              key={language.code}
              accessible
              accessibilityRole="radio"
              accessibilityLabel={`${language.name}, ${language.ready ? "in use" : "coming soon"}`}
              accessibilityState={{ checked: language.ready, disabled: !language.ready }}
              style={[styles.option, language.ready ? styles.optionOn : styles.optionLater]}
            >
              <View style={{ flex: 1, gap: 2 }}>
                <Text style={styles.optionLabel}>{language.name}</Text>
                <Text variant="small">{language.ready ? "In use" : "Coming soon"}</Text>
              </View>
              {language.ready ? <Check size={20} color={colors.brand} /> : null}
            </View>
          ))}
        </View>
      </ScrollView>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.background },
  content: { padding: space.lg, paddingTop: space.xs, gap: space.lg },
  option: {
    flexDirection: "row",
    alignItems: "center",
    gap: space.md,
    minHeight: 56,
    padding: space.md,
    borderRadius: radius.lg,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.card,
  },
  optionOn: { borderColor: colors.brand, backgroundColor: colors.brandSoft },
  optionLater: { opacity: 0.7 },
  optionLabel: { fontFamily: fonts.semibold, fontSize: 15, color: colors.foreground },
});
