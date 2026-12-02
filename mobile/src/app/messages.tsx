import { useQueryClient } from "@tanstack/react-query";
import { router, useFocusEffect } from "expo-router";
import { useCallback } from "react";
import { StyleSheet, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { ChatList } from "@/components/messages/ChatList";
import { NotificationsBanner } from "@/components/NotificationAsk";
import { StackHeader } from "@/components/StackHeader";
import { chatHref, inOrder } from "@/lib/messages";
import { useChatCounts } from "@/lib/use-chat-counts";
import { colors, space } from "@/theme/tokens";

/**
 * Every chat this login has, with a tab for each role it holds, the same as
 * the messages panel that opens from the floating chat button
 * (components/FloatingActions.tsx): Buying (your chats with shops and
 * workshops), Selling (your shop's) and Teaching (your workshop's). One role,
 * no tabs. It opens on the tab with people waiting for a reply.
 */
export default function MessagesScreen() {
  const insets = useSafeAreaInsets();
  const client = useQueryClient();
  const roles = inOrder(useChatCounts());

  // Back from a chat: the counts on the tabs, Me and the chat button catch up at once.
  useFocusEffect(
    useCallback(() => {
      void client.invalidateQueries({ queryKey: ["chat-counts"] });
    }, [client]),
  );

  return (
    <View style={styles.screen}>
      <StackHeader eyebrow="CHATS" title="Messages" />
      <NotificationsBanner />
      <View style={{ flex: 1, paddingTop: space.sm }}>
        <ChatList
          roles={roles}
          onOpen={(chat, role) => router.push(chatHref(chat, role))}
          onGo={(href) => router.navigate(href)}
          bottomSpace={insets.bottom + space.xl}
        />
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.background },
});
