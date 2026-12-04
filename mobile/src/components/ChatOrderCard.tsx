import { Image } from "expo-image";
import { router } from "expo-router";
import { Check, ChevronRight, Lock, ShieldCheck } from "lucide-react-native";
import { useCallback, useMemo, useState } from "react";
import {
  ActivityIndicator,
  Alert,
  Animated,
  Modal,
  PanResponder,
  Pressable,
  StyleSheet,
  TextInput,
  View,
  type LayoutChangeEvent,
} from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { FormError } from "@/components/Form";
import { Text } from "@/components/Text";
import { api, ApiError } from "@/lib/api";
import { cedis } from "@/lib/format";
import { photoUrl } from "@/lib/media";
import type { ChatOrder } from "@/lib/types";
import { colors, fonts, radius, space } from "@/theme/tokens";

const RED = "#a3221a";
/** The slide's round handle, in points. */
const THUMB = 52;
const RED_BG = "#fdecea";

function shortTime(value: string | null) {
  if (!value) return null;
  return new Date(value).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}

function longDate(value: string) {
  return new Date(value).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" });
}

function message(error: unknown) {
  return error instanceof ApiError || error instanceof Error ? error.message : "That did not work. Try again.";
}

/**
 * One order as a card among the chat's messages: where the order and its
 * money stand, and the one next step for whoever is looking. The seller
 * hands it over; only then can the buyer confirm they have it, which pays the
 * seller (a slide, after a warning, so it is never one stray tap), or report
 * a problem, which holds the money for staff. The card is drawn by the app
 * from the order itself, never from a message, so neither side can fake one.
 * The website's twin is frontend/src/components/messages/ChatOrderCard.tsx.
 */
export function ChatOrderCard({
  order,
  side,
  name,
  onChange,
}: {
  order: ChatOrder;
  side: "buyer" | "seller";
  /** The other side: the shop for the buyer, the buyer for the shop. */
  name: string;
  /** The order changed: load the chat again. */
  onChange: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [releasing, setReleasing] = useState(false);
  const [reporting, setReporting] = useState(false);
  const [text, setText] = useState("");
  const buyer = side === "buyer";
  const amount = cedis(order.paid);
  const to = order.to;

  async function act(run: () => Promise<unknown>) {
    setBusy(true);
    setProblem(null);
    try {
      await run();
      onChange();
    } catch (error) {
      setProblem(message(error));
    }
    setBusy(false);
  }

  // Stable while the order is the same, so the slide is not rebuilt mid-drag
  // when the chat reloads.
  const reference = order.reference;
  const releaseNow = useCallback(async () => {
    setBusy(true);
    setProblem(null);
    try {
      await api.received(reference);
      setReleasing(false);
      onChange();
    } catch (error) {
      setProblem(message(error));
    }
    setBusy(false);
  }, [reference, onChange]);

  // Each step is done by its time, or by where the order has since got to.
  const moneyGone = order.status === "paid" || order.status === "failed";
  const received = Boolean(order.received_at) || order.stage === "received" || moneyGone || order.status === "sending";
  const handed = Boolean(order.delivered_at) || order.stage === "delivered" || received;
  const steps = [
    {
      label: buyer
        ? order.held && !moneyGone
          ? `Paid · Fliiptech is holding ${amount}`
          : `Paid ${amount}`
        : `Paid by ${name}`,
      done: true,
      at: order.paid_at,
    },
    { label: buyer ? `${name} handed it over` : "You handed it over", done: handed, at: order.delivered_at },
    { label: buyer ? "You confirm you have it" : `${name} confirms they have it`, done: received, at: order.received_at },
  ];
  if (order.held) {
    steps.push({
      label: buyer
        ? to
          ? `${name} is paid to ${to.bank} …${to.last4}`
          : `${name} is paid`
        : to
          ? `Money sent to your ${to.bank} …${to.last4}`
          : "Money sent to you",
      done: Boolean(order.released_at) || order.status === "paid" || (buyer && order.status === "failed"),
      at: order.released_at,
    });
  }
  const next = steps.findIndex((step) => !step.done);
  const paused = order.status === "problem" || order.status === "refunded";

  const tone =
    order.status === "problem"
      ? { border: "#f3c2bc", bg: RED_BG, ink: RED, tag: `Fliiptech order · ${order.reference} · Paused` }
      : order.status === "paid"
        ? { border: "#b9e3cc", bg: colors.visitBg, ink: colors.visit, tag: `Fliiptech order · ${order.reference} · Paid` }
        : order.status === "refunded"
          ? { border: colors.border, bg: colors.muted, ink: colors.mutedForeground, tag: `Fliiptech order · ${order.reference} · Refunded` }
          : { border: "#d6c7f5", bg: colors.brandSoft, ink: colors.brand, tag: `Fliiptech order · ${order.reference}` };
  const Icon = order.status === "problem" ? Lock : order.status === "paid" ? Check : ShieldCheck;

  return (
    <View style={[styles.card, { borderColor: tone.border }]} accessibilityLabel={tone.tag}>
      <View style={[styles.strip, { backgroundColor: tone.bg }]}>
        <Icon size={14} color={tone.ink} />
        <Text style={[styles.stripText, { color: tone.ink }]}>{tone.tag.toUpperCase()}</Text>
      </View>

      <Pressable
        style={styles.product}
        disabled={!order.product_id}
        onPress={() => router.push(`/product/${order.product_id}`)}
        accessibilityRole={order.product_id ? "link" : undefined}
      >
        {order.photo ? (
          <Image source={photoUrl(order.photo)} style={styles.photo} contentFit="cover" />
        ) : (
          <View style={styles.photo} />
        )}
        <View style={{ flex: 1 }}>
          <Text style={styles.productName} numberOfLines={1}>
            {order.product}
          </Text>
          <Text variant="small">
            Qty {order.quantity} · {order.fulfilment === "delivery" ? "Delivered by the seller" : "Collect from the seller"}
          </Text>
        </View>
        <Text style={styles.amount}>{amount}</Text>
      </Pressable>

      <View style={styles.steps}>
        {steps.map((step, index) => {
          const current = index === next && !paused;
          return (
            <View key={step.label} style={styles.step}>
              {step.done ? (
                <View style={styles.tick}>
                  <Check size={12} color="#ffffff" />
                </View>
              ) : (
                <View style={[styles.ring, current ? { borderColor: colors.brand } : null]} />
              )}
              <Text
                style={[
                  styles.stepText,
                  step.done ? { color: colors.visit } : current ? { fontFamily: fonts.bold } : { color: colors.mutedForeground },
                ]}
              >
                {step.label}
              </Text>
              {step.done && step.at ? <Text style={styles.stepTime}>{shortTime(step.at)}</Text> : null}
            </View>
          );
        })}
      </View>

      <View style={styles.foot}>
        {!buyer && order.yours && Number(order.buyer_fee ?? 0) > 0 ? (
          <Text variant="small">
            To you {cedis(order.yours)}, your full price. The buyer paid {cedis(order.buyer_fee ?? "0")} for buyer
            protection.
          </Text>
        ) : null}
        {buyer && Number(order.buyer_fee ?? 0) > 0 ? (
          <Text variant="small">Includes {cedis(order.buyer_fee ?? "0")} buyer protection</Text>
        ) : null}
        {!buyer && order.yours && order.commission && !(Number(order.buyer_fee ?? 0) > 0) ? (
          <Text variant="small">
            To you {cedis(order.yours)}, after {cedis(order.commission)} Fliiptech commission
          </Text>
        ) : null}
        {order.status === "handover" && buyer ? (
          <Text variant="small">
            Waiting for {name} to hand it over. Only confirm once it is in your hands: Fliiptech never asks you to confirm first.
          </Text>
        ) : null}
        {order.status === "handover" && !buyer && order.balance_due ? (
          <Text variant="small">Waiting for the buyer to pay the balance before you hand it over.</Text>
        ) : null}
        {order.status === "with_buyer" && order.release_on ? (
          <Text variant="small">
            {buyer
              ? `If you don't reply, we'll pay ${name} on ${longDate(order.release_on)}.`
              : `Paid to you on ${longDate(order.release_on)} unless the buyer reports a problem.`}
          </Text>
        ) : null}
        {order.status === "problem" ? (
          <Text style={[styles.note, { backgroundColor: RED_BG, color: RED }]}>
            {buyer
              ? `You reported a problem. Your ${amount} stays with Fliiptech until our team decides: pay ${name}, or refund you.`
              : `${name} reported a problem. The money stays held until Fliiptech's team decides. Reply from your orders.`}
          </Text>
        ) : null}
        {order.status === "failed" && !buyer ? (
          <Text style={[styles.note, { backgroundColor: colors.warnBg, color: colors.warn }]}>
            {"We couldn't send your money. Check your payout account in your shop."}
          </Text>
        ) : null}
        {order.status === "sending" ? <Text variant="small">Payment on its way.</Text> : null}
        {order.status === "refunded" ? <Text variant="small">This order was refunded to the buyer.</Text> : null}

        {order.can.handover ? (
          <Pressable
            disabled={busy}
            accessibilityRole="button"
            onPress={() =>
              Alert.alert("Handed over?", `Mark this order as handed over to ${name}? They will be asked to confirm they have it.`, [
                { text: "Not yet", style: "cancel" },
                { text: "Handed over", onPress: () => void act(() => api.sellerOrderStage(order.reference, "delivered")) },
              ])
            }
            style={[styles.primary, busy ? { opacity: 0.5 } : null]}
          >
            {busy ? <ActivityIndicator color="#ffffff" /> : <Text style={styles.primaryText}>{"I've handed it over"}</Text>}
          </Pressable>
        ) : null}
        {order.can.received ? (
          <Pressable
            disabled={busy}
            accessibilityRole="button"
            onPress={() => setReleasing(true)}
            style={[styles.primary, busy ? { opacity: 0.5 } : null]}
          >
            <Text style={styles.primaryText}>{"I've received it"}</Text>
          </Pressable>
        ) : null}
        {order.can.problem && !reporting ? (
          <Pressable disabled={busy} accessibilityRole="button" onPress={() => setReporting(true)} style={styles.secondary}>
            <Text style={styles.secondaryText}>Report a problem</Text>
          </Pressable>
        ) : null}
        {order.can.received ? (
          <Text variant="small" style={{ textAlign: "center" }}>
            Only confirm once the item is in your hands.
          </Text>
        ) : null}

        {reporting ? (
          <View style={styles.problemBox}>
            <Text style={styles.problemLabel}>What went wrong?</Text>
            <TextInput
              value={text}
              onChangeText={setText}
              placeholder="For example: one leg of the chair is bent"
              placeholderTextColor={colors.mutedForeground}
              multiline
              maxLength={1000}
              style={styles.input}
              accessibilityLabel="What went wrong?"
            />
            <View style={{ flexDirection: "row", gap: space.sm }}>
              <Pressable
                disabled={busy || !text.trim()}
                accessibilityRole="button"
                onPress={() =>
                  void act(async () => {
                    await api.reportProblem(order.reference, text.trim());
                    setReporting(false);
                  })
                }
                style={[styles.smallButton, { backgroundColor: colors.brand }, busy || !text.trim() ? { opacity: 0.5 } : null]}
              >
                <Text style={[styles.secondaryText, { color: "#ffffff" }]}>Send to Fliiptech</Text>
              </Pressable>
              <Pressable accessibilityRole="button" onPress={() => setReporting(false)} style={styles.smallButton}>
                <Text style={styles.secondaryText}>Cancel</Text>
              </Pressable>
            </View>
          </View>
        ) : null}
        <FormError message={problem} />
      </View>

      <ReleaseSheet
        visible={releasing}
        order={order}
        name={name}
        amount={amount}
        busy={busy}
        problem={problem}
        onCancel={() => setReleasing(false)}
        onRelease={releaseNow}
      />
    </View>
  );
}

/**
 * "Release GH₵500 to Kofi?" A warning, where the money goes, and a slide to
 * confirm: the thumb must be dragged most of the way across. Screen readers
 * get the same as one deliberate action on the slider.
 */
function ReleaseSheet({
  visible,
  order,
  name,
  amount,
  busy,
  problem,
  onCancel,
  onRelease,
}: {
  visible: boolean;
  order: ChatOrder;
  name: string;
  amount: string;
  busy: boolean;
  problem: string | null;
  onCancel: () => void;
  onRelease: () => unknown;
}) {
  const insets = useSafeAreaInsets();
  const [x] = useState(() => new Animated.Value(0));
  const [width, setWidth] = useState(0);
  const max = Math.max(width - THUMB - 8, 1);

  // Rebuilt when the track is measured or the callback changes, so the
  // handlers always see both. Most of the way across releases the money;
  // anything less springs back.
  const pan = useMemo(
    () =>
      PanResponder.create({
        onStartShouldSetPanResponder: () => true,
        onMoveShouldSetPanResponder: () => true,
        // Keep the drag: the sheet or a scroll taking it over would drop it.
        onPanResponderTerminationRequest: () => false,
        onPanResponderTerminate: () => Animated.spring(x, { toValue: 0, useNativeDriver: false }).start(),
        onPanResponderMove: (_, gesture) => x.setValue(Math.min(Math.max(gesture.dx, 0), max)),
        onPanResponderRelease: (_, gesture) => {
          if (gesture.dx >= max * 0.9) {
            Animated.timing(x, { toValue: max, duration: 80, useNativeDriver: false }).start();
            void onRelease();
          } else {
            Animated.spring(x, { toValue: 0, useNativeDriver: false }).start();
          }
        },
      }),
    [max, onRelease, x],
  );

  return (
    <Modal visible={visible} transparent animationType="slide" onRequestClose={onCancel} onShow={() => x.setValue(0)}>
      <View style={styles.backdrop}>
        <View style={[styles.sheet, { paddingBottom: insets.bottom + space.lg }]}>
          <View style={styles.grabber} />
          <Text style={styles.sheetTitle}>
            Release {amount} to {name}?
          </Text>
          <Text variant="small" style={{ textAlign: "center" }}>
            {`This pays ${name} for ${order.product}. It can't be undone.`}
          </Text>
          <View style={styles.facts}>
            <View style={styles.fact}>
              <Text variant="small">Order</Text>
              <Text style={styles.factValue} numberOfLines={1}>
                {order.reference} · {order.product}
              </Text>
            </View>
            {order.to ? (
              <View style={[styles.fact, styles.factLine]}>
                <Text variant="small">Paid to</Text>
                <Text style={styles.factValue}>
                  {order.to.bank} …{order.to.last4}
                </Text>
              </View>
            ) : null}
          </View>
          <Text style={[styles.note, { backgroundColor: colors.warnBg, color: colors.warn }]}>
            {
              "Only release if it is in your hands and it's what you ordered. If anyone asked you to confirm before delivery, report a problem instead."
            }
          </Text>
          <View
            style={styles.track}
            onLayout={(event: LayoutChangeEvent) => {
              setWidth(event.nativeEvent.layout.width);
            }}
            accessible
            accessibilityRole="adjustable"
            accessibilityLabel={`Slide to release ${amount}`}
            accessibilityActions={[{ name: "activate", label: `Release ${amount}` }]}
            onAccessibilityAction={(event) => {
              if (event.nativeEvent.actionName === "activate") void onRelease();
            }}
          >
            {busy ? (
              <ActivityIndicator color={colors.brand} />
            ) : (
              <Text style={styles.trackText}>Slide to release {amount}</Text>
            )}
            <Animated.View {...pan.panHandlers} style={[
                styles.thumb,
                { transform: [{ translateX: x }] },
              ]}>
              <ChevronRight size={22} color="#ffffff" />
            </Animated.View>
          </View>
          <FormError message={problem} />
          <Pressable accessibilityRole="button" onPress={onCancel} style={{ paddingVertical: space.sm }}>
            <Text style={styles.notYet}>Not yet</Text>
          </Pressable>
        </View>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  card: { borderWidth: 1.5, borderRadius: radius.lg, overflow: "hidden", backgroundColor: colors.card },
  strip: { flexDirection: "row", alignItems: "center", gap: 6, paddingHorizontal: space.md, paddingVertical: 8 },
  stripText: { fontFamily: fonts.bold, fontSize: 11, letterSpacing: 0.4 },
  product: { flexDirection: "row", alignItems: "center", gap: space.md, paddingHorizontal: space.md, paddingTop: space.md },
  photo: { width: 48, height: 48, borderRadius: 10, backgroundColor: colors.muted },
  productName: { fontFamily: fonts.bold, fontSize: 14, color: colors.foreground },
  amount: { fontFamily: fonts.bold, fontSize: 16, color: colors.foreground },
  steps: { gap: 7, paddingHorizontal: space.md, paddingVertical: space.md },
  step: { flexDirection: "row", alignItems: "center", gap: 8 },
  tick: { width: 18, height: 18, borderRadius: 9, alignItems: "center", justifyContent: "center", backgroundColor: colors.visit },
  ring: { width: 18, height: 18, borderRadius: 9, borderWidth: 2, borderColor: colors.border },
  stepText: { flex: 1, fontSize: 13, color: colors.foreground },
  stepTime: { fontSize: 11, color: colors.mutedForeground },
  foot: { gap: space.sm, paddingHorizontal: space.md, paddingBottom: space.md },
  note: { fontSize: 12.5, lineHeight: 18, paddingHorizontal: space.md, paddingVertical: space.sm, borderRadius: radius.md, overflow: "hidden" },
  primary: { minHeight: 46, borderRadius: radius.md, alignItems: "center", justifyContent: "center", backgroundColor: colors.brand },
  primaryText: { fontFamily: fonts.bold, fontSize: 15, color: "#ffffff" },
  secondary: {
    minHeight: 44,
    borderRadius: radius.md,
    alignItems: "center",
    justifyContent: "center",
    borderWidth: 1,
    borderColor: colors.border,
  },
  secondaryText: { fontFamily: fonts.semibold, fontSize: 14, color: colors.foreground },
  problemBox: { gap: space.sm, padding: space.md, borderRadius: radius.md, backgroundColor: colors.muted },
  problemLabel: { fontFamily: fonts.semibold, fontSize: 13, color: colors.foreground },
  input: {
    minHeight: 60,
    paddingHorizontal: space.md,
    paddingVertical: 10,
    borderRadius: radius.md,
    backgroundColor: colors.card,
    fontFamily: fonts.regular,
    fontSize: 14,
    color: colors.foreground,
    textAlignVertical: "top",
  },
  smallButton: {
    minHeight: 40,
    paddingHorizontal: space.lg,
    alignItems: "center",
    justifyContent: "center",
    borderRadius: radius.pill,
    borderWidth: 1,
    borderColor: colors.border,
  },
  backdrop: { flex: 1, justifyContent: "flex-end", backgroundColor: "rgba(0,0,0,0.45)" },
  sheet: {
    gap: space.md,
    paddingHorizontal: space.lg,
    paddingTop: space.sm,
    borderTopLeftRadius: 24,
    borderTopRightRadius: 24,
    backgroundColor: colors.card,
  },
  grabber: { alignSelf: "center", width: 40, height: 4, borderRadius: 2, backgroundColor: colors.border, marginBottom: space.sm },
  sheetTitle: { fontFamily: fonts.bold, fontSize: 20, textAlign: "center", color: colors.foreground },
  facts: { borderWidth: 1, borderColor: colors.border, borderRadius: radius.md, paddingHorizontal: space.md },
  fact: { flexDirection: "row", justifyContent: "space-between", gap: space.md, paddingVertical: 10 },
  factLine: { borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: colors.border },
  factValue: { flexShrink: 1, fontFamily: fonts.semibold, fontSize: 13.5, color: colors.foreground },
  track: {
    height: 60,
    borderRadius: 30,
    justifyContent: "center",
    alignItems: "center",
    backgroundColor: colors.brandSoft,
  },
  trackText: { fontFamily: fonts.bold, fontSize: 15, color: colors.brand },
  thumb: {
    position: "absolute",
    left: 4,
    top: 4,
    width: 52,
    height: 52,
    borderRadius: 26,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: colors.brand,
  },
  notYet: { textAlign: "center", fontFamily: fonts.semibold, fontSize: 14, color: colors.mutedForeground },
});
