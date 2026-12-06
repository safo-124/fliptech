import AsyncStorage from "@react-native-async-storage/async-storage";
import { ShieldCheck } from "lucide-react-native";
import { useEffect, useState } from "react";
import { StyleSheet, View } from "react-native";

import { Button } from "@/components/Form";
import { Text } from "@/components/Text";
import { feeSplit } from "@/lib/fee-split";
import { cedis } from "@/lib/format";
import { colors, fonts, radius, space } from "@/theme/tokens";

const KEY = "fliiptech:fee-notice-seen";

/**
 * Under the price: what the seller receives, the buyer protection on top and
 * what buyers see. Only where buyers pay the fee (backend fees.py).
 */
export function FeePreview({ price, percent }: { price: string; percent: number }) {
  const split = feeSplit(price, percent);
  if (!split) return null;
  return (
    <View style={styles.preview}>
      <View style={styles.row}>
        <Text variant="label">You receive</Text>
        <Text style={[styles.value, { color: colors.visit }]}>{cedis(split.yours)}</Text>
      </View>
      <View style={styles.row}>
        <Text variant="small" style={{ flex: 1 }}>
          Buyer protection, {percent}%, paid by the buyer
        </Text>
        <Text variant="small">+ {cedis(split.fee)}</Text>
      </View>
      <View style={[styles.row, styles.total]}>
        <Text>Buyers see</Text>
        <Text style={styles.value}>{cedis(split.shown)}</Text>
      </View>
    </View>
  );
}

/** Told once on this phone: the shop keeps its full price now. The prices
 * are in the Stock list on the same screen, so one button is enough. */
export function FeeNotice({ percent }: { percent: number }) {
  const [show, setShow] = useState(false);
  useEffect(() => {
    let live = true;
    AsyncStorage.getItem(KEY)
      .then((value) => {
        if (live && value !== "1") setShow(true);
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, []);
  if (!show) return null;

  function dismiss() {
    setShow(false);
    void AsyncStorage.setItem(KEY, "1").catch(() => undefined);
  }

  return (
    <View style={styles.notice}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
        <ShieldCheck size={20} color={colors.brand} />
        <Text variant="heading" style={{ flex: 1, fontSize: 17 }}>
          You now keep your full price
        </Text>
      </View>
      <Text variant="small">
        Fliiptech no longer takes a commission from your sales. Instead, buyers pay a {percent}% buyer protection fee
        on top of your price. A GH₵100 product now pays you GH₵100, and buyers see {cedis((100 + percent).toFixed(2))}.
        Want buyers to see the same total as before? Lower your price a little.
      </Text>
      <Button label="Got it" tone="soft" onPress={dismiss} />
    </View>
  );
}

const styles = StyleSheet.create({
  preview: { gap: 4, padding: space.md, borderRadius: radius.lg, backgroundColor: colors.muted },
  row: { flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: space.sm },
  total: { borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: colors.border, paddingTop: 4 },
  value: { fontFamily: fonts.bold },
  notice: {
    gap: space.sm,
    padding: space.md,
    borderRadius: radius.lg,
    borderWidth: 2,
    borderColor: colors.brand,
    backgroundColor: colors.card,
  },
});
