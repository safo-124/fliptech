import { useQueryClient } from "@tanstack/react-query";
import Constants from "expo-constants";
import { Image } from "expo-image";
import * as ImagePicker from "expo-image-picker";
import { router, type Href } from "expo-router";
import { Bell, BellRing, BookOpen, Camera, ChevronRight, FileText, Heart, Inbox, KeyRound, Languages, LogOut, MessageSquare, Package, RotateCcw, Settings, ShieldCheck, Store, Trash2, UserRound, Video, Wallet, type LucideIcon } from "lucide-react-native";
import { useState } from "react";
import { ActivityIndicator, Alert, Pressable, StyleSheet, View } from "react-native";

import { Button } from "@/components/Form";
import { NotificationsBanner } from "@/components/NotificationAsk";
import { Screen } from "@/components/Screen";
import { Text } from "@/components/Text";
import { ApiError, request, uploadAccountPhoto } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { openOnSite } from "@/lib/open";
import { showPhone } from "@/lib/phone";
import { mayOpenGallery } from "@/lib/store-rules";
import { colors, fonts, radius, shadow, space } from "@/theme/tokens";

/** A row opens an app screen (`to`) or, until the app has one, the website (`site`). */
/** `sellerOnly`: shown only to (true) or only to anyone but (false) a seller. `businessOnly`: to a seller or a trainer. `trainerOnly`: to a trainer. */
/** `signedIn`: asks a signed-out person to sign in first. `accountOnly`: not shown at all until signed in. */
type Row = {
  icon: LucideIcon;
  label: string;
  to?: Href;
  site?: string;
  signedIn?: boolean;
  accountOnly?: boolean;
  sellerOnly?: boolean;
  businessOnly?: boolean;
  trainerOnly?: boolean;
};

const GROUPS: { title: string; rows: Row[] }[] = [
  {
    title: "Your things",
    rows: [
      { icon: BookOpen, label: "My courses", to: "/my-courses", signedIn: true },
      { icon: Package, label: "My orders", to: "/orders", signedIn: true },
      // Every chat, with a tab for each role (buying, selling, teaching).
      // (Typed as a route by hand until the next `expo start` lists the new screen.)
      { icon: MessageSquare, label: "Messages", to: "/messages" as Href, signedIn: true },
      { icon: BellRing, label: "Saved searches", to: "/saved-searches", signedIn: true },
      { icon: Heart, label: "Saved", to: "/saved" },
      { icon: Bell, label: "Notifications", to: "/notices", signedIn: true },
    ],
  },
  {
    title: "Work with us",
    rows: [
      { icon: UserRound, label: "Teach a course or list your workshop", site: "/join" },
      { icon: Store, label: "Sell on the marketplace", site: "/sell", sellerOnly: false },
      { icon: Inbox, label: "Business messages", to: "/inbox", signedIn: true, businessOnly: true },
      { icon: BookOpen, label: "My workshop: courses", to: "/trainer/courses", signedIn: true, trainerOnly: true },
      { icon: Video, label: "My workshop: videos", to: "/trainer/videos", signedIn: true, trainerOnly: true },
      { icon: Wallet, label: "My shop: sales and stock", to: "/seller", signedIn: true, sellerOnly: true },
    ],
  },
  {
    title: "About",
    rows: [
      { icon: Settings, label: "Settings and data saver", to: "/settings" },
      { icon: KeyRound, label: "Password", to: "/change-password", signedIn: true, accountOnly: true },
      // The app's own pages of the website's words (content/), typed as
      // routes by hand until the next `expo start` lists the new screens.
      { icon: Languages, label: "Language", to: "/language" as Href },
      { icon: ShieldCheck, label: "Privacy", to: "/privacy" as Href },
      { icon: FileText, label: "Marketplace terms", to: "/terms" as Href },
      { icon: RotateCcw, label: "Returns and refunds", to: "/returns" as Href },
    ],
  },
];

export default function MeScreen() {
  const auth = useAuth();
  const client = useQueryClient();
  const [uploading, setUploading] = useState(false);
  const name = auth.account?.display_name || "";

  function open(row: Row) {
    if (row.signedIn && !auth.signedIn) {
      router.push({ pathname: "/sign-in", params: { why: `to see ${row.label.toLowerCase()}` } });
    } else if (row.to) {
      router.push(row.to);
    } else if (row.site) {
      void openOnSite(row.site);
    }
  }

  /** Pick a photo from the phone (cropped square), or take the current one off. */
  function choosePhoto() {
    const options: { text: string; style?: "cancel" | "destructive"; onPress?: () => void }[] = [
      { text: "Choose from photos", onPress: () => void pick("library") },
      { text: "Take a photo", onPress: () => void pick("camera") },
    ];
    if (auth.account?.photo) options.push({ text: "Remove photo", style: "destructive", onPress: () => void remove() });
    options.push({ text: "Cancel", style: "cancel" });
    Alert.alert("Your photo", "Only you see it, here and at the top of the website.", options);
  }

  async function pick(from: "library" | "camera") {
    const allowed = from === "camera" ? (await ImagePicker.requestCameraPermissionsAsync()).granted : await mayOpenGallery();
    if (!allowed) {
      Alert.alert("Allow access", "Fliiptech needs permission to use your photos for this. You can allow it in your phone's settings.");
      return;
    }
    const options: ImagePicker.ImagePickerOptions = { mediaTypes: ["images"], allowsEditing: true, aspect: [1, 1], quality: 0.8 };
    const result =
      from === "camera" ? await ImagePicker.launchCameraAsync(options) : await ImagePicker.launchImageLibraryAsync(options);
    const asset = result.canceled ? null : result.assets[0];
    if (!asset) return;
    setUploading(true);
    try {
      const reply = await uploadAccountPhoto(asset.uri, asset.mimeType ?? "image/jpeg");
      client.setQueryData(["account"], reply);
    } catch (error) {
      Alert.alert("That did not work", error instanceof ApiError ? error.message : "Try another photo.");
    } finally {
      setUploading(false);
    }
  }

  async function remove() {
    setUploading(true);
    try {
      client.setQueryData(["account"], await request("DELETE", "/api/account/photo/"));
    } catch (error) {
      Alert.alert("That did not work", error instanceof ApiError ? error.message : "Try again.");
    } finally {
      setUploading(false);
    }
  }

  function confirmSignOut() {
    Alert.alert("Sign out?", "You can sign in again any time with your phone number.", [
      { text: "Stay signed in", style: "cancel" },
      { text: "Sign out", style: "destructive", onPress: () => void auth.signOut() },
    ]);
  }

  return (
    <Screen>
      <View style={styles.head}>
        <Text variant="eyebrow">YOUR ACCOUNT</Text>
        <Text variant="display" style={{ marginTop: 4 }}>
          Me
        </Text>
      </View>
      {auth.signedIn ? <NotificationsBanner battery /> : null}

      {auth.signedIn && auth.account ? (
        <View style={styles.card}>
          <Pressable
            onPress={choosePhoto}
            disabled={uploading}
            accessibilityRole="button"
            accessibilityLabel={auth.account.photo ? "Change your photo" : "Add a photo"}
            style={styles.avatar}
          >
            {auth.account.photo ? (
              <Image source={auth.account.photo} style={[StyleSheet.absoluteFill, { borderRadius: 32 }]} contentFit="cover" transition={150} />
            ) : (
              <Text style={styles.initial}>{(name || "?").slice(0, 1).toUpperCase()}</Text>
            )}
            {uploading ? (
              <View style={styles.avatarBusy}>
                <ActivityIndicator color="#fff" />
              </View>
            ) : null}
            <View style={styles.camera}>
              <Camera size={13} color="#fff" />
            </View>
          </Pressable>
          <View style={{ flex: 1 }}>
            <Text variant="heading">{name || "Welcome"}</Text>
            <Text variant="small">{showPhone(auth.account.phone)}</Text>
            <Pressable onPress={choosePhoto} disabled={uploading} hitSlop={6} accessibilityRole="button">
              <Text style={styles.photoLink}>{auth.account.photo ? "Change photo" : "Add a photo"}</Text>
            </Pressable>
          </View>
        </View>
      ) : (
        <View style={[styles.card, styles.signIn]}>
          <View style={styles.avatarLight}>
            <UserRound size={28} color={colors.brand} />
          </View>
          <View style={{ flex: 1, gap: space.sm }}>
            <Text variant="heading">Sign in with your phone</Text>
            <Text variant="small">Your courses, orders and saved things, on any phone.</Text>
            <Button
              label={auth.ready ? "Sign in" : "…"}
              disabled={!auth.ready}
              onPress={() => router.push("/sign-in")}
              style={{ alignSelf: "flex-start", minHeight: 44, paddingHorizontal: space.lg }}
            />
          </View>
        </View>
      )}

      {GROUPS.map((group) => (
        <View key={group.title} style={styles.group}>
          <Text variant="label" style={styles.groupTitle}>
            {group.title}
          </Text>
          <View style={styles.list}>
            {group.rows
              .filter((row) =>
                row.accountOnly && !auth.signedIn
                  ? false
                  : row.trainerOnly
                  ? Boolean(auth.roles?.trainer)
                  : row.businessOnly
                  ? Boolean(auth.roles?.seller || auth.roles?.trainer)
                  : row.sellerOnly === undefined
                    ? true
                    : row.sellerOnly
                      ? Boolean(auth.roles?.seller)
                      : !auth.roles?.seller,
              )
              .map((row, index) => (
              <Pressable
                key={row.label}
                onPress={() => open(row)}
                accessibilityRole="link"
                style={({ pressed }) => [
                  styles.row,
                  index > 0 ? styles.divider : null,
                  pressed ? { backgroundColor: colors.muted } : null,
                ]}
              >
                <View style={styles.icon}>
                  <row.icon size={18} color={colors.brand} />
                </View>
                <Text style={styles.rowText}>{row.label}</Text>
                <ChevronRight size={18} color={colors.mutedForeground} />
              </Pressable>
            ))}
          </View>
        </View>
      ))}

      {auth.signedIn ? (
        <View style={styles.group}>
          <Pressable onPress={confirmSignOut} style={[styles.list, styles.row]} accessibilityRole="button">
            <View style={[styles.icon, { backgroundColor: "#fdecec" }]}>
              <LogOut size={18} color={colors.destructive} />
            </View>
            <Text style={[styles.rowText, { color: colors.destructive }]}>Sign out</Text>
          </Pressable>
          <Pressable
            onPress={() => router.push("/delete-account")}
            style={[styles.list, styles.row]}
            accessibilityRole="button"
          >
            <View style={[styles.icon, { backgroundColor: "#fdecec" }]}>
              <Trash2 size={18} color={colors.destructive} />
            </View>
            <Text style={[styles.rowText, { color: colors.destructive }]}>Delete my account</Text>
          </Pressable>
        </View>
      ) : null}

      <Text variant="small" style={styles.version}>
        Fliiptech {Constants.expoConfig?.version ?? ""}
      </Text>
      <Text variant="small" style={styles.maker}>
        © {new Date().getFullYear()} Fliiptech Skills Hub · A platform developed by Fliiptech Engineering Solutions. All rights
        reserved.
      </Text>
    </Screen>
  );
}

const styles = StyleSheet.create({
  head: { paddingHorizontal: space.lg, paddingTop: space.sm },
  card: {
    marginTop: space.xl,
    marginHorizontal: space.lg,
    flexDirection: "row",
    alignItems: "center",
    gap: space.md,
    padding: space.lg,
    borderRadius: radius.lg,
    backgroundColor: colors.card,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
    ...shadow.card,
  },
  signIn: { backgroundColor: colors.brandSoft, borderColor: colors.brandSoft, alignItems: "flex-start" },
  avatar: {
    width: 64,
    height: 64,
    borderRadius: 32,
    backgroundColor: colors.brand,
    alignItems: "center",
    justifyContent: "center",
  },
  initial: { fontFamily: fonts.extrabold, fontSize: 22, color: "#ffffff" },
  avatarBusy: { position: "absolute", top: 0, right: 0, bottom: 0, left: 0, borderRadius: 32, alignItems: "center", justifyContent: "center", backgroundColor: "rgba(0,0,0,0.4)" },
  camera: {
    position: "absolute",
    right: 0,
    bottom: 0,
    width: 22,
    height: 22,
    borderRadius: 11,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: colors.brand,
    borderWidth: 2,
    borderColor: colors.card,
  },
  photoLink: { marginTop: 4, fontFamily: fonts.semibold, fontSize: 13, color: colors.brand },
  avatarLight: {
    width: 56,
    height: 56,
    borderRadius: 28,
    backgroundColor: colors.card,
    alignItems: "center",
    justifyContent: "center",
  },
  group: { marginTop: space.xl, paddingHorizontal: space.lg },
  groupTitle: { color: colors.mutedForeground, marginBottom: space.sm, marginLeft: 4 },
  list: {
    borderRadius: radius.lg,
    backgroundColor: colors.card,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
    overflow: "hidden",
    ...shadow.card,
  },
  row: { flexDirection: "row", alignItems: "center", gap: space.md, minHeight: 56, paddingHorizontal: space.lg },
  divider: { borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: colors.border },
  icon: {
    width: 34,
    height: 34,
    borderRadius: 10,
    backgroundColor: colors.brandSoft,
    alignItems: "center",
    justifyContent: "center",
  },
  rowText: { flex: 1, fontFamily: fonts.medium, fontSize: 15, color: colors.foreground },
  version: { textAlign: "center", marginTop: space.xl },
  maker: { textAlign: "center", marginTop: space.xs, paddingHorizontal: space.xl },
});
