import { useQueryClient } from "@tanstack/react-query";
import { router, type Href } from "expo-router";
import { List, MapPinned, X } from "lucide-react-native";
import { useState } from "react";
import { Modal, Pressable, StyleSheet, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { ChatList } from "@/components/messages/ChatList";
import { Text } from "@/components/Text";
import { WatchingMark } from "@/components/WatchingMark";
import { chatHref, inOrder, totalUnread, type Role } from "@/lib/messages";
import type { ChatSummary } from "@/lib/types";
import { useChatCounts } from "@/lib/use-chat-counts";
import { colors, fonts, radius, shadow, space } from "@/theme/tokens";

/** The chat button's size; the map button above it is a little smaller. */
export const CHAT_SIZE = 58;
export const MAP_SIZE = 48;
const GAP = 12;
/** How tall the pair stands, for space a list leaves at its foot. */
export const ACTIONS_HEIGHT = MAP_SIZE + GAP + CHAT_SIZE + GAP;

/**
 * The two round buttons on the right, just above the tab bar, on every tab:
 * the map, and below it messages (the Fliiptech mark with eyes, and the
 * unread count). Messages shows for anybody with a chat, and always for a
 * shop or a workshop, the same rule as the website's button; signed out, or
 * with no chats, only the map shows.
 *
 * Messages opens a panel above the buttons (components/messages/ChatList.tsx);
 * the map steps aside while it is open, and the chat button becomes ✕.
 * `mode="list"` is the map screen's own: the map button there goes back to
 * the list.
 */
export function FloatingActions({
  mode = "map",
  onList,
  chatBottom,
}: {
  mode?: "map" | "list";
  onList?: () => void;
  /** How far the chat button sits above the screen's foot, for the ✕ to
   * take its place; above the tab bar when not given. */
  chatBottom?: number;
}) {
  const roles = inOrder(useChatCounts());
  const unread = totalUnread(roles);
  const [open, setOpen] = useState(false);
  const MapIcon = mode === "map" ? MapPinned : List;

  return (
    <View pointerEvents="box-none" style={styles.stack}>
      <Pressable
        onPress={mode === "map" ? () => router.push("/map") : onList}
        accessibilityRole="button"
        accessibilityLabel={mode === "map" ? "Show workshops on a map" : "Show the list"}
        hitSlop={6}
        style={({ pressed }) => [styles.round, styles.map, pressed ? styles.pressed : null]}
      >
        <MapIcon size={22} color={colors.brand} strokeWidth={2.2} />
      </Pressable>
      {roles.length ? (
        <Pressable
          onPress={() => setOpen(true)}
          accessibilityRole="button"
          accessibilityLabel={unread ? `Messages, ${unread} unread` : "Messages"}
          hitSlop={6}
          style={({ pressed }) => [styles.round, styles.chat, pressed ? styles.pressed : null]}
        >
          <WatchingMark size={40} count={unread} />
          {unread ? <Count value={unread} /> : null}
        </Pressable>
      ) : null}
      {open ? <MessagesPanel onClose={() => setOpen(false)} chatBottom={chatBottom} /> : null}
    </View>
  );
}

function Count({ value }: { value: number }) {
  return (
    <View style={styles.count}>
      <Text style={styles.countText}>{value > 99 ? "99+" : String(value)}</Text>
    </View>
  );
}

/**
 * The chats, in a panel that ends above the ✕ (where the chat button was),
 * over a dimmed screen. A tap on a chat closes it and opens the chat.
 */
function MessagesPanel({ onClose, chatBottom }: { onClose: () => void; chatBottom?: number }) {
  const insets = useSafeAreaInsets();
  const client = useQueryClient();
  const roles = inOrder(useChatCounts());
  const business = roles.some((entry) => entry.role !== "buying");
  // The ✕ sits where the chat button was: above the tab bar.
  const buttonBottom = chatBottom ?? insets.bottom + 10 + 64 + GAP;

  function go(href: Href) {
    onClose();
    router.push(href);
  }

  function openChat(chat: ChatSummary, role: Role) {
    onClose();
    router.push(chatHref(chat, role));
    void client.invalidateQueries({ queryKey: ["chat-counts"] });
  }

  return (
    <Modal transparent animationType="fade" visible onRequestClose={onClose} statusBarTranslucent>
      <Pressable style={styles.dim} onPress={onClose} accessibilityLabel="Close messages" />
      <View
        style={[styles.panel, { top: insets.top + space.lg, bottom: buttonBottom + CHAT_SIZE + GAP }]}
        accessibilityViewIsModal
      >
        <View style={styles.head}>
          <Text style={styles.title} accessibilityRole="header">
            Messages
          </Text>
          <Pressable onPress={() => go(business ? ("/inbox" as Href) : ("/messages" as Href))} hitSlop={8}>
            <Text style={styles.all}>{business ? "Open inbox ›" : "See all ›"}</Text>
          </Pressable>
        </View>
        <ChatList roles={roles} onOpen={openChat} onGo={go} bottomSpace={space.md} />
      </View>
      <Pressable
        onPress={onClose}
        accessibilityRole="button"
        accessibilityLabel="Close messages"
        style={[styles.round, styles.chat, styles.close, { bottom: buttonBottom }]}
      >
        <X size={26} color={colors.brand} strokeWidth={2.4} />
      </Pressable>
    </Modal>
  );
}

const styles = StyleSheet.create({
  stack: { alignItems: "center", gap: GAP },
  round: {
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: colors.card,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
    ...shadow.floating,
  },
  map: { width: MAP_SIZE, height: MAP_SIZE, borderRadius: MAP_SIZE / 2 },
  chat: { width: CHAT_SIZE, height: CHAT_SIZE, borderRadius: CHAT_SIZE / 2 },
  pressed: { transform: [{ scale: 0.94 }] },
  count: {
    position: "absolute",
    top: -3,
    right: -3,
    minWidth: 21,
    height: 21,
    paddingHorizontal: 5,
    borderRadius: radius.pill,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: colors.brandPink,
    borderWidth: 2,
    borderColor: colors.card,
  },
  countText: { fontFamily: fonts.bold, fontSize: 10.5, color: "#ffffff" },
  dim: { position: "absolute", top: 0, left: 0, right: 0, bottom: 0, backgroundColor: "rgba(23,20,38,0.4)" },
  panel: {
    position: "absolute",
    left: space.sm,
    right: space.sm,
    borderRadius: 22,
    backgroundColor: colors.card,
    overflow: "hidden",
    ...shadow.floating,
  },
  head: { flexDirection: "row", alignItems: "center", paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: space.sm },
  title: { flex: 1, fontFamily: fonts.extrabold, fontSize: 18, color: colors.foreground },
  all: { fontFamily: fonts.bold, fontSize: 13, color: colors.brand },
  close: { position: "absolute", right: 16 },
});
