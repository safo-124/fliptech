import { useQuery } from "@tanstack/react-query";
import { Image } from "expo-image";
import type { Href } from "expo-router";
import { BookOpen, GraduationCap, ShoppingBag, UserRound } from "lucide-react-native";
import { useState } from "react";
import { FlatList, Pressable, RefreshControl, StyleSheet, View } from "react-native";

import { Button } from "@/components/Form";
import { ErrorState, Skeleton } from "@/components/States";
import { Text } from "@/components/Text";
import { WatchingMark } from "@/components/WatchingMark";
import { api } from "@/lib/api";
import { photoUrl } from "@/lib/media";
import {
  applyFilter,
  chatTime,
  dayGroup,
  filtersFor,
  firstTab,
  forTab,
  initialsOf,
  previewOf,
  ROLE_LABEL,
  sentByYou,
  topicTag,
  waitsOnYou,
  type ChatFilter,
  type ChatRole,
  type Role,
} from "@/lib/messages";
import type { ChatSummary } from "@/lib/types";
import { colors, fonts, radius, space } from "@/theme/tokens";

const FILTER_LABEL: Record<ChatFilter, string> = { all: "All", unread: "Unread", waiting: "Waiting" };

const EMPTY: Record<Role, { title: string; body: string }> = {
  buying: {
    title: "No messages yet",
    body: "Ask a workshop about its next intake, or a shop about a product. The chat shows up here, and your number stays hidden until you choose to share it.",
  },
  selling: { title: "No messages from buyers yet", body: "When someone asks about one of your products, it shows up here." },
  teaching: { title: "No messages from trainees yet", body: "When someone asks about your training, it shows up here." },
};

type Row = { kind: "heading"; key: string; label: string } | { kind: "chat"; key: string; chat: ChatSummary };

/**
 * Every chat of one role, as the messages panel and the Messages screen show
 * them: a tab for each role this login holds, filters (All · Unread, and
 * Waiting for a shop or a workshop), then the chats under Today and Earlier.
 *
 * A row says who the chat is with (a shop 🛍 or a workshop 🎓, or for a
 * business the person), what it is about (the product, with its photo, or
 * the course), when, and whether it needs you: unread in bold with a count,
 * and for a business "Waiting for your reply" when the person wrote last.
 */
export function ChatList({
  roles,
  onOpen,
  onGo,
  bottomSpace = 0,
}: {
  roles: ChatRole[];
  onOpen: (chat: ChatSummary, role: Role) => void;
  /** Where an empty list's buttons go (the panel closes first). */
  onGo: (href: Href) => void;
  bottomSpace?: number;
}) {
  const [chosen, setChosen] = useState<Role | null>(null);
  const [filter, setFilter] = useState<ChatFilter>("all");
  const tab = chosen && roles.some((entry) => entry.role === chosen) ? chosen : firstTab(roles, null);
  const business = tab === "selling" || tab === "teaching";

  const buying = useQuery({ queryKey: ["chats"], queryFn: api.chats, enabled: tab === "buying", refetchInterval: 15000 });
  const inbox = useQuery({ queryKey: ["inbox"], queryFn: api.inbox, enabled: business, refetchInterval: 15000 });
  const source = business ? inbox : buying;

  if (!tab) return <Empty role="buying" onGo={onGo} />;

  const all = source.data ? forTab(source.data.results, tab) : [];
  const shown = applyFilter(all, tab, filter);
  const counts: Record<ChatFilter, number> = {
    all: all.length,
    unread: all.filter((chat) => chat.unread > 0).length,
    waiting: all.filter((chat) => waitsOnYou(chat, tab)).length,
  };
  // A shop's list puts those waiting first (forTab); headings would split
  // them, so only a buyer's list is grouped by day.
  const rows: Row[] = [];
  let last = "";
  for (const chat of shown) {
    const group = business ? "" : dayGroup(chat.last_message_at);
    if (group && group !== last) rows.push({ kind: "heading", key: `h-${group}`, label: group });
    last = group;
    rows.push({ kind: "chat", key: String(chat.id), chat });
  }

  function choose(role: Role) {
    setChosen(role);
    setFilter("all");
  }

  return (
    <View style={{ flex: 1 }}>
      {roles.length > 1 ? (
        <View style={styles.tabs} accessibilityRole="tablist">
          {roles.map((entry) => {
            const on = entry.role === tab;
            return (
              <Pressable
                key={entry.role}
                onPress={() => choose(entry.role)}
                accessibilityRole="tab"
                accessibilityState={{ selected: on }}
                accessibilityLabel={`${ROLE_LABEL[entry.role]}${entry.unread ? `, ${entry.unread} unread` : ""}`}
                style={[styles.tab, on ? styles.tabOn : null]}
              >
                <Text style={[styles.tabText, on ? styles.tabTextOn : null]}>{ROLE_LABEL[entry.role]}</Text>
                {entry.unread ? (
                  <View style={styles.count}>
                    <Text style={styles.countText}>{entry.unread > 99 ? "99+" : String(entry.unread)}</Text>
                  </View>
                ) : null}
              </Pressable>
            );
          })}
        </View>
      ) : null}

      {all.length ? (
        <View style={styles.filters}>
          {filtersFor(tab).map((name) => {
            const on = name === filter;
            const number = name === "all" ? 0 : counts[name];
            return (
              <Pressable
                key={name}
                onPress={() => setFilter(name)}
                accessibilityRole="button"
                accessibilityState={{ selected: on }}
                style={[styles.filter, on ? styles.filterOn : null]}
              >
                <Text style={[styles.filterText, on ? styles.filterTextOn : null]}>
                  {FILTER_LABEL[name]}
                  {number ? ` · ${number}` : ""}
                </Text>
              </Pressable>
            );
          })}
        </View>
      ) : null}

      {source.isPending ? (
        <View style={{ padding: space.lg, gap: space.md }}>
          <Skeleton style={{ height: 64 }} />
          <Skeleton style={{ height: 64 }} />
        </View>
      ) : source.isError ? (
        <ErrorState message="Your messages did not load." onRetry={() => void source.refetch()} />
      ) : !all.length ? (
        <Empty role={tab} onGo={onGo} />
      ) : (
        <FlatList
          data={rows}
          keyExtractor={(row) => row.key}
          style={styles.list}
          contentContainerStyle={{ paddingBottom: bottomSpace }}
          refreshControl={
            <RefreshControl refreshing={source.isRefetching} onRefresh={() => void source.refetch()} tintColor={colors.brand} />
          }
          ListEmptyComponent={
            <Text variant="small" style={styles.none}>
              {filter === "waiting" ? "Nobody is waiting for a reply." : "Nothing unread."}
            </Text>
          }
          renderItem={({ item }) =>
            item.kind === "heading" ? (
              <Text style={styles.heading}>{item.label.toUpperCase()}</Text>
            ) : (
              <ChatRow chat={item.chat} role={tab} onPress={() => onOpen(item.chat, tab)} />
            )
          }
        />
      )}
    </View>
  );
}

export function ChatRow({ chat, role, onPress }: { chat: ChatSummary; role: Role; onPress: () => void }) {
  const business = role !== "buying";
  const waiting = business && waitsOnYou(chat, role);
  const strong = chat.unread > 0 || waiting;
  const topic = topicTag(chat);
  const KindIcon = business ? UserRound : chat.kind === "workshop" ? GraduationCap : ShoppingBag;
  const tint = business ? colors.warnBg : chat.kind === "workshop" ? colors.brandSoft : colors.visitBg;
  const photo = topic?.photo ? photoUrl(topic.photo, "card") : null;
  const preview = previewOf(chat);
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={[
        chat.with.name,
        topic?.label,
        chat.unread ? `${chat.unread} unread` : null,
        waiting ? "waiting for your reply" : null,
      ]
        .filter(Boolean)
        .join(", ")}
      style={({ pressed }) => [styles.row, strong ? styles.rowStrong : null, pressed ? { backgroundColor: colors.muted } : null]}
    >
      {strong ? <View style={styles.edge} /> : null}
      <View style={[styles.avatar, { backgroundColor: tint }]}>
        <Text style={styles.initials}>{initialsOf(chat.with.name) || "?"}</Text>
        <View style={styles.kind}>
          <KindIcon size={10} color={colors.brandDeep} strokeWidth={2.4} />
        </View>
      </View>
      <View style={{ flex: 1, minWidth: 0 }}>
        <View style={styles.top}>
          <Text style={[styles.name, strong ? styles.nameStrong : null]} numberOfLines={1}>
            {chat.with.name}
          </Text>
          <Text style={[styles.time, strong ? styles.timeStrong : null]}>{chatTime(chat.last_message_at)}</Text>
        </View>
        {topic ? (
          <View style={styles.topic}>
            {photo ? (
              <Image source={{ uri: photo }} style={styles.topicPhoto} contentFit="cover" />
            ) : topic.course ? (
              <BookOpen size={12} color={colors.brand} />
            ) : null}
            <Text style={styles.topicText} numberOfLines={1}>
              {topic.label}
            </Text>
          </View>
        ) : null}
        <View style={styles.previewRow}>
          <Text style={[styles.preview, strong ? styles.previewStrong : null]} numberOfLines={1}>
            {sentByYou(chat, role) ? <Text style={styles.you}>You: </Text> : null}
            {preview}
          </Text>
          {chat.unread ? (
            <View style={styles.count}>
              <Text style={styles.countText}>{chat.unread > 99 ? "99+" : String(chat.unread)}</Text>
            </View>
          ) : null}
        </View>
        {waiting ? (
          <View style={styles.waiting}>
            <Text style={styles.waitingText}>Waiting for your reply</Text>
          </View>
        ) : null}
      </View>
    </Pressable>
  );
}

function Empty({ role, onGo }: { role: Role; onGo: (href: Href) => void }) {
  const words = EMPTY[role];
  return (
    <View style={styles.empty}>
      <View style={styles.emptyMark}>
        <WatchingMark size={44} />
      </View>
      <Text variant="heading" style={{ textAlign: "center" }}>
        {words.title}
      </Text>
      <Text variant="small" style={{ textAlign: "center" }}>
        {words.body}
      </Text>
      {role === "buying" ? (
        <View style={{ alignSelf: "stretch", gap: space.sm, marginTop: space.sm }}>
          <Button label="Find a workshop" onPress={() => onGo("/explore")} />
          <Button label="Browse the marketplace" tone="soft" onPress={() => onGo("/shop")} />
        </View>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  tabs: {
    flexDirection: "row",
    gap: 4,
    marginHorizontal: space.md,
    marginBottom: space.sm,
    padding: 3,
    borderRadius: radius.lg,
    backgroundColor: colors.muted,
  },
  tab: {
    flex: 1,
    minHeight: 38,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 6,
    borderRadius: radius.md,
  },
  tabOn: { backgroundColor: colors.card },
  tabText: { fontFamily: fonts.semibold, fontSize: 13, color: colors.mutedForeground },
  tabTextOn: { color: colors.foreground, fontFamily: fonts.bold },
  filters: { flexDirection: "row", gap: 6, paddingHorizontal: space.md, paddingBottom: space.sm },
  filter: {
    minHeight: 32,
    justifyContent: "center",
    paddingHorizontal: 12,
    borderRadius: radius.pill,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.card,
  },
  filterOn: { backgroundColor: colors.brandDeep, borderColor: colors.brandDeep },
  filterText: { fontFamily: fonts.bold, fontSize: 12, color: colors.mutedForeground },
  filterTextOn: { color: "#ffffff" },
  list: { borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: colors.border },
  heading: {
    paddingHorizontal: space.lg,
    paddingTop: space.md,
    paddingBottom: 2,
    fontFamily: fonts.extrabold,
    fontSize: 10.5,
    letterSpacing: 1.2,
    color: colors.mutedForeground,
  },
  none: { padding: space.xl, textAlign: "center" },
  row: { flexDirection: "row", gap: space.md, paddingHorizontal: space.lg, paddingVertical: space.md },
  rowStrong: { backgroundColor: "#f8f5ff" },
  edge: { position: "absolute", left: 0, top: 12, bottom: 12, width: 3, borderRadius: 3, backgroundColor: colors.brand },
  avatar: { width: 44, height: 44, borderRadius: 22, alignItems: "center", justifyContent: "center" },
  initials: { fontFamily: fonts.extrabold, fontSize: 14, color: colors.brandDeep },
  kind: {
    position: "absolute",
    right: -3,
    bottom: -3,
    width: 19,
    height: 19,
    borderRadius: 10,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: colors.card,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
  },
  top: { flexDirection: "row", alignItems: "baseline", gap: space.sm },
  name: { flex: 1, fontFamily: fonts.semibold, fontSize: 15, color: colors.foreground },
  nameStrong: { fontFamily: fonts.extrabold },
  time: { fontFamily: fonts.regular, fontSize: 11.5, color: colors.mutedForeground },
  timeStrong: { fontFamily: fonts.bold, color: colors.brand },
  topic: {
    alignSelf: "flex-start",
    maxWidth: "100%",
    flexDirection: "row",
    alignItems: "center",
    gap: 5,
    marginTop: 4,
    paddingVertical: 2,
    paddingLeft: 3,
    paddingRight: 7,
    borderRadius: 6,
    backgroundColor: colors.muted,
  },
  topicPhoto: { width: 16, height: 16, borderRadius: 4 },
  topicText: { flexShrink: 1, fontFamily: fonts.semibold, fontSize: 11.5, color: colors.foreground },
  previewRow: { flexDirection: "row", alignItems: "center", gap: space.sm, marginTop: 4 },
  preview: { flex: 1, fontFamily: fonts.regular, fontSize: 13, color: colors.mutedForeground },
  previewStrong: { fontFamily: fonts.semibold, color: colors.foreground },
  you: { fontFamily: fonts.regular, color: colors.mutedForeground },
  count: {
    minWidth: 20,
    height: 20,
    paddingHorizontal: 6,
    borderRadius: radius.pill,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: colors.brandPink,
  },
  countText: { fontFamily: fonts.bold, fontSize: 11, color: "#ffffff" },
  waiting: { alignSelf: "flex-start", marginTop: 5, paddingHorizontal: 7, paddingVertical: 2, borderRadius: 6, backgroundColor: colors.warnBg },
  waitingText: { fontFamily: fonts.extrabold, fontSize: 11, color: colors.warn },
  empty: { flex: 1, alignItems: "center", justifyContent: "center", gap: space.sm, padding: space.xl },
  emptyMark: {
    width: 68,
    height: 68,
    borderRadius: 34,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: colors.brandSoft,
    marginBottom: space.xs,
  },
});
