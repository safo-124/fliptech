import { router } from "expo-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Image } from "expo-image";
import { BadgeCheck, Camera, Check, IdCard, ShieldCheck } from "lucide-react-native";
import { useState } from "react";
import { Alert, Pressable, RefreshControl, ScrollView, StyleSheet, TextInput, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { Button } from "@/components/Form";
import { StackHeader } from "@/components/StackHeader";
import { Skeleton } from "@/components/States";
import { Text } from "@/components/Text";
import { api } from "@/lib/api";
import { cedis, shortDate } from "@/lib/format";
import { photoUrl } from "@/lib/media";
import { DirectPayBanner } from "@/components/market/DirectPayBanner";
import { FeeNotice } from "@/components/market/FeeNotice";
import { openOnSite } from "@/lib/open";
import type { SellerPayouts, SellerProduct } from "@/lib/types";
import { colors, fonts, radius, space } from "@/theme/tokens";

const LEVELS = [
  { key: "confirmed", label: "Selling" },
  { key: "payments", label: "Payments checked" },
  { key: "verified", label: "Verified maker" },
] as const;

/** Where one order's money is, in a few words and a colour. */
function payoutPill(row: SellerPayouts["results"][number]) {
  const status = row.status ?? (row.state === "paid_out" ? "paid" : row.state);
  const day = (value: string | null | undefined) => (value ? shortDate(value) : "");
  switch (status) {
    case "held":
      return { label: row.due ? `Held until ${day(row.due)}` : WAITING[row.waiting_for] ?? "Held", bg: colors.brandSoft, fg: colors.brand };
    case "handover":
      return { label: "Waiting for you to hand it over", bg: colors.muted, fg: colors.mutedForeground };
    case "problem":
      return { label: "Waiting for staff", bg: colors.warnBg, fg: colors.warn };
    case "sending":
      return { label: "On its way", bg: colors.brandSoft, fg: colors.brand };
    case "paid":
      return { label: row.released_at ? `Paid ${day(row.released_at)}` : "Paid", bg: colors.visitBg, fg: colors.visit };
    case "failed":
      return row.fix === "account"
        ? { label: "Check your payout account", bg: "#fdecea", fg: colors.destructive }
        : { label: "Not sent yet: a delay on our side", bg: "#fdecea", fg: colors.destructive };
    default:
      return { label: "Refunded", bg: colors.muted, fg: colors.mutedForeground };
  }
}

const WAITING: Record<string, string> = {
  handover: "Paid when you hand it over and the buyer confirms",
  buyer: "Waiting for the buyer to confirm",
  problem: "A problem was reported: Fliiptech decides",
};

/**
 * The seller's shop, the parts a phone needs: their level and ID check,
 * where their money is (paid out, held and when, refunded), and their items
 * with a quick Sold out switch and price and stock edits. "Add an item" is
 * photo first (seller/add.tsx). The full dashboard is on the website.
 */
export default function SellerScreen() {
  const insets = useSafeAreaInsets();
  const client = useQueryClient();
  const payouts = useQuery({ queryKey: ["seller-payouts"], queryFn: api.sellerPayouts });
  const id = useQuery({ queryKey: ["seller-id"], queryFn: api.sellerId });
  const products = useQuery({
    queryKey: ["seller-products"],
    queryFn: async () => {
      const found = await api.sellerProducts();
      return Array.isArray(found) ? found : found.results;
    },
  });
  const toggle = useMutation({
    mutationFn: (product: SellerProduct) =>
      api.updateSellerProduct(product.id, {
        availability: product.availability === "sold_out" ? "available" : "sold_out",
        ...(product.availability === "sold_out" && product.stock === 0 ? { stock: null } : {}),
      }),
    onSuccess: () => void client.invalidateQueries({ queryKey: ["seller-products"] }),
  });

  const level = payouts.data?.level ?? id.data?.level ?? "confirmed";
  const reached = LEVELS.findIndex((row) => row.key === level);

  return (
    <View style={styles.screen}>
      <StackHeader eyebrow="MY SHOP" title="Sales and stock" />
      <ScrollView
        contentContainerStyle={{ padding: space.lg, gap: space.lg, paddingBottom: insets.bottom + space.xl }}
        refreshControl={
          <RefreshControl
            refreshing={payouts.isRefetching}
            onRefresh={() => {
              void payouts.refetch();
              void products.refetch();
              void id.refetch();
            }}
            tintColor={colors.brand}
          />
        }
      >
        {(payouts.data ?? id.data) && !(payouts.data?.takes_payments ?? id.data?.takes_payments) ? (
          <DirectPayBanner />
        ) : null}
        {payouts.data?.buyer_fee_percent ? (
          <FeeNotice percent={payouts.data.buyer_fee_percent} />
        ) : null}
        <View style={styles.card}>
          <View style={styles.levels}>
            {LEVELS.map((row, index) => (
              <View key={row.key} style={[styles.level, index <= reached ? styles.levelOn : null]}>
                {row.key === "payments" ? (
                  <ShieldCheck size={16} color={index <= reached ? colors.visit : colors.mutedForeground} />
                ) : (
                  <BadgeCheck size={16} color={index <= reached ? colors.visit : colors.mutedForeground} />
                )}
                <Text style={[styles.levelText, index <= reached ? { color: colors.visit } : null]}>{row.label}</Text>
              </View>
            ))}
          </View>
          {id.data && id.data.status !== "checked" ? (
            <View style={{ gap: space.sm, marginTop: space.md }}>
              <Text variant="small">
                {id.data.status === "submitted"
                  ? "Your ID is with Fliiptech staff. We text you when it is checked."
                  : "Send your ID so buyers can pay you on the site. It stays private."}
              </Text>
              {id.data.status !== "submitted" ? (
                <Button
                  label="Send my ID"
                  tone="soft"
                  icon={<IdCard size={16} color={colors.brand} />}
                  onPress={() => void openOnSite("/sell/shop")}
                />
              ) : null}
            </View>
          ) : null}
        </View>

        <Text variant="heading">Your money</Text>
        {payouts.isPending ? (
          <Skeleton style={{ height: 90 }} />
        ) : payouts.data ? (
          <>
            <View style={styles.tiles}>
              <Tile label="Paid out" value={payouts.data.totals.paid_out} color={colors.visit} />
              <Tile label="Held" value={payouts.data.totals.held} color={colors.warn} />
              <Tile label="Refunded" value={payouts.data.totals.refunded} color={colors.mutedForeground} />
            </View>
            <Text variant="small">
              {payouts.data.account
                ? `Paid into ${payouts.data.account.bank} ••${payouts.data.account.last4}`
                : "No payout account yet"}
            </Text>
            {payouts.data.results.slice(0, 20).map((row) => {
              const pill = payoutPill(row);
              return (
                <View key={row.reference} style={styles.row}>
                  <View style={{ flex: 1 }}>
                    <Text variant="label" numberOfLines={1}>
                      {row.product}
                      {row.quantity && row.quantity > 1 ? ` ×${row.quantity}` : ""}
                    </Text>
                    <Text variant="small">
                      {row.gross && row.commission && Number(row.commission) > 0
                        ? `${cedis(row.gross)} less ${cedis(row.commission)} commission`
                        : Number(row.buyer_fee ?? 0) > 0
                          ? `Your full price · buyer paid ${cedis(row.buyer_fee ?? "0")} for protection`
                          : shortDate(row.paid_at)}
                    </Text>
                    <View style={[styles.pill, { backgroundColor: pill.bg }]}>
                      <Text style={[styles.pillText, { color: pill.fg }]}>{pill.label}</Text>
                    </View>
                  </View>
                  <Text style={[styles.amount, row.state === "held" ? { color: colors.warn } : null]}>{cedis(row.yours)}</Text>
                </View>
              );
            })}
            {!payouts.data.results.length ? <Text variant="small">No paid orders yet.</Text> : null}
            {payouts.data.month ? (
              <Text variant="small">
                This month: {cedis(payouts.data.month.sold)} sold ·{" "}
                {Number(payouts.data.month.commission) > 0 ? `${cedis(payouts.data.month.commission)} commission · ` : ""}
                {cedis(payouts.data.month.paid_out)} paid out · {cedis(payouts.data.month.to_come)} to come
              </Text>
            ) : null}
          </>
        ) : null}

        <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
          <Text variant="heading">Stock</Text>
          <Pressable onPress={() => router.push("/seller/add")} accessibilityRole="button" style={styles.addLink}>
            <Text style={styles.addLinkText}>+ Add an item</Text>
          </Pressable>
        </View>
        {(products.data ?? []).map((product) => (
          <View key={product.id} style={[styles.row, { flexWrap: "wrap" }]}>
            <View style={styles.thumb}>
              {product.photos[0]?.image ? (
                <Image source={photoUrl(product.photos[0].image)} style={StyleSheet.absoluteFill} contentFit="cover" />
              ) : null}
            </View>
            <View style={{ flex: 1 }}>
              <Text variant="label" numberOfLines={1}>
                {product.name}
              </Text>
              <Text variant="small" style={product.stock !== null && product.stock <= 2 ? { color: colors.warn } : null}>
                {product.availability === "sold_out"
                  ? "Sold out"
                  : product.stock !== null
                    ? `${product.stock} left`
                    : "In stock"}
              </Text>
            </View>
            <Pressable
              onPress={() => toggle.mutate(product)}
              style={[styles.switch, product.availability === "sold_out" ? styles.switchOff : null]}
              accessibilityRole="switch"
              accessibilityState={{ checked: product.availability !== "sold_out" }}
              accessibilityLabel={`${product.name} in stock`}
            >
              <Text style={styles.switchText}>{product.availability === "sold_out" ? "Sold out" : "In stock"}</Text>
            </Pressable>
            {/* Price and stock, changed here without opening anything. */}
            <QuickEdits
              key={`${product.price}-${product.stock}`}
              product={product}
              onSaved={() => void client.invalidateQueries({ queryKey: ["seller-products"] })}
            />
          </View>
        ))}
        <View style={{ flexDirection: "row", gap: space.sm }}>
          <Button label="Orders" onPress={() => router.push("/seller/orders")} style={{ flex: 1 }} />
          <Button label="Messages" tone="outline" onPress={() => router.push("/inbox")} style={{ flex: 1 }} />
        </View>
        {/* Photo first, in under a minute (seller/add.tsx). */}
        <Button
          label="Add an item"
          icon={<Camera size={18} color="#fff" />}
          onPress={() => router.push("/seller/add")}
        />
      </ScrollView>
    </View>
  );
}

/** Price and stock for one item, each saved with its own tick. */
function QuickEdits({ product, onSaved }: { product: SellerProduct; onSaved: () => void }) {
  const shown = (value: string | null) => (value ? value.replace(/\.00$/, "") : "");
  const [price, setPrice] = useState(shown(product.price));
  const [stock, setStock] = useState(product.stock === null ? "" : String(product.stock));
  const save = useMutation({
    mutationFn: (body: Partial<Pick<SellerProduct, "price" | "stock">>) => api.updateSellerProduct(product.id, body),
    onSuccess: onSaved,
    onError: (error) => Alert.alert("That did not save", error instanceof Error ? error.message : "Try again."),
  });
  const priceChanged = price.trim() !== shown(product.price);
  const stockChanged = stock !== (product.stock === null ? "" : String(product.stock));
  return (
    <View style={styles.edits}>
      <View style={styles.editBox}>
        <TextInput
          value={price}
          onChangeText={setPrice}
          keyboardType="decimal-pad"
          placeholder="Ask for price"
          placeholderTextColor={colors.mutedForeground}
          accessibilityLabel={`Price of ${product.name}`}
          style={styles.editInput}
        />
        {priceChanged ? (
          <Pressable
            style={styles.tick}
            onPress={() => save.mutate({ price: price.trim() || null })}
            accessibilityRole="button"
            accessibilityLabel="Save the price"
          >
            <Check size={18} color="#fff" />
          </Pressable>
        ) : null}
      </View>
      <View style={styles.editBox}>
        <TextInput
          value={stock}
          onChangeText={(text) => setStock(text.replace(/\D/g, ""))}
          keyboardType="number-pad"
          placeholder="Stock"
          placeholderTextColor={colors.mutedForeground}
          accessibilityLabel={`How many ${product.name} are left (empty: not counted)`}
          style={styles.editInput}
        />
        {stockChanged ? (
          <Pressable
            style={styles.tick}
            onPress={() => save.mutate({ stock: stock === "" ? null : Number.parseInt(stock, 10) || 0 })}
            accessibilityRole="button"
            accessibilityLabel="Save the stock count"
          >
            <Check size={18} color="#fff" />
          </Pressable>
        ) : null}
      </View>
    </View>
  );
}

function Tile({ label, value, color }: { label: string; value: string; color: string }) {
  return (
    <View style={styles.tile}>
      <Text variant="small">{label}</Text>
      <Text style={[styles.tileValue, { color }]}>{cedis(value)}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.background },
  card: { padding: space.lg, borderRadius: radius.lg, backgroundColor: colors.card, borderWidth: StyleSheet.hairlineWidth, borderColor: colors.border },
  levels: { flexDirection: "row", gap: space.sm },
  level: { flex: 1, alignItems: "center", gap: 4, padding: space.sm, borderRadius: radius.md, backgroundColor: colors.muted },
  levelOn: { backgroundColor: colors.visitBg },
  levelText: { fontFamily: fonts.semibold, fontSize: 11, textAlign: "center", color: colors.mutedForeground },
  tiles: { flexDirection: "row", gap: space.sm },
  tile: { flex: 1, padding: space.md, borderRadius: radius.lg, backgroundColor: colors.card, borderWidth: StyleSheet.hairlineWidth, borderColor: colors.border },
  tileValue: { fontFamily: fonts.extrabold, fontSize: 17, marginTop: 2 },
  row: {
    flexDirection: "row",
    alignItems: "center",
    gap: space.md,
    padding: space.md,
    borderRadius: radius.lg,
    backgroundColor: colors.card,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
  },
  amount: { fontFamily: fonts.bold, fontSize: 15, color: colors.foreground },
  pill: { alignSelf: "flex-start", marginTop: 4, paddingHorizontal: 6, paddingVertical: 2, borderRadius: radius.sm },
  pillText: { fontFamily: fonts.bold, fontSize: 11 },
  thumb: { width: 44, height: 44, borderRadius: 10, overflow: "hidden", backgroundColor: colors.muted },
  switch: { minWidth: 84, alignItems: "center", paddingVertical: 8, borderRadius: radius.pill, backgroundColor: colors.visit },
  switchOff: { backgroundColor: colors.mutedForeground },
  switchText: { fontFamily: fonts.bold, fontSize: 12, color: "#ffffff" },
  addLink: { minHeight: 44, justifyContent: "center", paddingHorizontal: space.sm },
  addLinkText: { fontFamily: fonts.bold, fontSize: 15, color: colors.brand },
  edits: { flexBasis: "100%", flexDirection: "row", gap: space.sm },
  editBox: { flex: 1, flexDirection: "row", alignItems: "center", gap: 6 },
  editInput: {
    flex: 1,
    minHeight: 44,
    paddingHorizontal: space.md,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.background,
    fontFamily: fonts.semibold,
    fontSize: 15,
    color: colors.foreground,
  },
  tick: { width: 44, height: 44, borderRadius: radius.md, alignItems: "center", justifyContent: "center", backgroundColor: colors.brand },
});
