import { useFocusEffect, useRouter } from "expo-router";
import { useCallback, useState } from "react";
import {
  ActivityIndicator,
  Pressable,
  RefreshControl,
  ScrollView,
  Text,
  TextInput,
  View,
} from "react-native";
import type { components } from "@yeti/api-client";
import { lowSpace, MEDIA_KIND_LABEL, MEDIA_KINDS } from "@yeti/api-client";
import { Check, ChevronLeft, Download, Film, HardDrive, Plus, Search } from "lucide-react-native";

import { detailOf, refused } from "../../src/refused";
import { Shut, useAway } from "../../src/Away";
import { useSession } from "../../src/session";
import { color, radius, space, ty } from "../../src/theme";
import { Button, IconButton, Screen } from "../../src/ui";

type Kind = components["schemas"]["MediaRequest"]["kind"];

type MediaReq = components["schemas"]["MediaRow"];
type DownloadItem = components["schemas"]["Download"];
type SearchResult = components["schemas"]["MediaResult"];
type SpaceInfo = components["schemas"]["MediaSpace"];

const gb = (bytes: number) => `${Math.round(bytes / 1_000_000_000)} GB`;

type Chip = { label: string; fg: string; bg: string };

// Seerr's status plus the download queue decide the chip. Core has no "not released yet" or "needs you" signal for media yet.
function chipOf(r: MediaReq, downloads: DownloadItem[]): Chip {
  const status = r.status.toLowerCase();
  const dl = downloads.find((d) => d.title === r.title);
  if (status === "ready" || status === "available")
    return { label: "Ready", fg: color.state.success, bg: color.state.successSubtle };
  if (dl) return { label: `Downloading ${Math.round(dl.progress)}%`, fg: color.accent.text, bg: color.bg.raised };
  return { label: r.status.charAt(0).toUpperCase() + r.status.slice(1), fg: color.text.muted, bg: color.bg.raised };
}

export default function Media() {
  const { api, me } = useSession();
  const router = useRouter();
  const [requests, setRequests] = useState<MediaReq[]>([]);
  const [downloads, setDownloads] = useState<DownloadItem[]>([]);
  const [spaceInfo, setSpaceInfo] = useState<SpaceInfo | null>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [kind, setKind] = useState<(typeof MEDIA_KINDS)[number]>("movie");
  const [asking, setAsking] = useState<string | null>(null); // a book waiting for its format
  const [searchResults, setSearchResults] = useState<SearchResult[]>([]);
  const [searching, setSearching] = useState(false);
  const [searched, setSearched] = useState(""); // the words behind the results, not what is in the box now
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const [demo, setDemo] = useState(false);

  const isOwner = me?.role === "owner";
  const away = useAway();

  const load = useCallback(async () => {
    try {
      const [reqRes, downRes] = await Promise.all([
        api.GET("/v1/media/requests"),
        api.GET("/v1/media/downloads"),
      ]);
      if (reqRes.data) {
        setRequests(reqRes.data.requests ?? []);
        setDemo(reqRes.data.fake);
      }
      if (downRes.data) setDownloads((downRes.data.downloads ?? []));
      if (isOwner && !away) {
        try {
          const spRes = await api.GET("/v1/media/space");
          if (spRes.data) {
            setSpaceInfo(spRes.data);
          }
        } catch {}
      }
    } catch {
      setNote("I can't reach YETI right now. Is core running?");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [api, isOwner, away]);

  useFocusEffect(useCallback(() => void load(), [load])); // a hidden tab stays mounted: read again

  const onRefresh = () => {
    setRefreshing(true);
    void load();
  };

  const doSearch = async (typed = searchQuery) => {
    const words = typed.trim();
    if (!words) return;
    setSearching(true);
    try {
      const res = await api.GET("/v1/media/search", {
        params: { query: { kind, q: words } },
      });
      setSearchResults(res.data?.results ?? []);
      setSearched(words);
      setNote(res.data ? null : detailOf(res.error, "Search failed."));
    } catch {
      setNote("Search failed.");
    } finally {
      setSearching(false);
    }
  };

  const requestMedia = async (item: SearchResult, format?: "ebook" | "audiobook") => {
    const body = { kind: item.kind as Kind, ref: item.ref, query: searched, ...(format ? { format } : {}) };
    const problem = await refused(api.POST("/v1/media/requests", { body }), "Could not request media.");
    setNote(problem ?? `Requested ${item.title}.`);
    if (problem) return;
    setAsking(null);
    setSearchResults([]);
    setSearchQuery("");
    void load();
  };

  const deleteFirst = (spaceInfo?.delete_first ?? []).filter((r) => !r.is_owner).slice(0, 5);

  return (
    <Screen>
      <View style={{ flexDirection: "row", alignItems: "center", paddingHorizontal: space[2], paddingTop: space[2] }}>
        <IconButton icon={ChevronLeft} label="Back to More" onPress={() => router.back()} />
        <Text style={[ty.h3, { flex: 1, textAlign: "center", marginRight: 44 }]} accessibilityRole="header">
          Media
        </Text>
      </View>

      <ScrollView
        contentContainerStyle={{ padding: space[5], gap: space[4] }}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={color.accent.primary} />}
        keyboardShouldPersistTaps="handled"
      >
        <View style={{ gap: space[1] }}>
          <Text style={ty.h1} accessibilityRole="header">Media</Text>
          <Text style={ty.muted}>Requests go through Seerr. Watching is in Jellyfin.</Text>
          {demo && <Text style={ty.caption}>(demo data)</Text>}
        </View>

        {note && <Text accessibilityRole="alert" style={ty.small}>{note}</Text>}

        {/* Search */}
        <View
          style={{
            flexDirection: "row",
            alignItems: "center",
            gap: space[2],
            paddingHorizontal: space[3],
            minHeight: 44,
            borderRadius: radius.card,
            backgroundColor: color.surface.card,
          }}
        >
          <Search size={18} color={color.text.muted} strokeWidth={1.75} />
          <TextInput
            accessibilityLabel="Search films and shows"
            placeholder="Search films and shows"
            placeholderTextColor={color.text.muted}
            value={searchQuery}
            onChangeText={setSearchQuery}
            onSubmitEditing={(e) => void doSearch(e?.nativeEvent?.text)}
            returnKeyType="search"
            style={[ty.body, { flex: 1, color: color.text.primary }]}
          />
        </View>

        <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: space[2] }}>
          {MEDIA_KINDS.map((k) => (
            <Pressable
              key={k}
              accessibilityRole="button"
              accessibilityLabel={MEDIA_KIND_LABEL[k]}
              accessibilityState={{ selected: kind === k }}
              onPress={() => setKind(k)}
              style={{ minHeight: 36, justifyContent: "center", paddingHorizontal: space[3], borderRadius: radius.full, backgroundColor: kind === k ? color.surface.elevated : color.bg.raised }}
            >
              <Text style={[ty.caption, { color: kind === k ? color.text.primary : color.text.muted }]}>{MEDIA_KIND_LABEL[k]}</Text>
            </Pressable>
          ))}
        </ScrollView>

        {/* Search results */}
        {searchResults.length > 0 && (
          <View style={{ gap: space[2] }}>
            <Text style={ty.caption}>SEARCH RESULTS</Text>
            {searchResults.map((sr, idx) => (
              <View
                key={idx}
                style={{
                  flexDirection: "row",
                  alignItems: "center",
                  justifyContent: "space-between",
                  backgroundColor: color.surface.card,
                  borderRadius: radius.card,
                  padding: space[4],
                }}
              >
                <View style={{ flex: 1, gap: 2 }}>
                  <Text style={ty.bodyMedium}>{sr.display || sr.title}</Text>
                  <Text style={ty.caption}>{MEDIA_KIND_LABEL[sr.kind] ?? sr.kind}</Text>
                </View>
                {sr.in_library ? (
                  <Text style={ty.caption}>Already requested</Text>
                ) : asking === sr.ref ? (
                  <View style={{ gap: space[2] }} accessibilityLabel="Ebook or audiobook?">
                    <Button title="Ebook" tone="secondary" onPress={() => void requestMedia(sr, "ebook")} />
                    <Button title="Audiobook" tone="secondary" onPress={() => void requestMedia(sr, "audiobook")} />
                  </View>
                ) : (
                  <Button
                    title="Request"
                    tone="primary"
                    style={{ minHeight: 36, paddingHorizontal: space[3] }}
                    onPress={() => (sr.kind === "book" ? setAsking(sr.ref) : void requestMedia(sr))}
                  />
                )}
              </View>
            ))}
          </View>
        )}

        {/* Active downloads */}
        {downloads.length > 0 && (
          <View style={{ gap: space[2] }}>
            <Text style={ty.caption}>ACTIVE DOWNLOADS</Text>
            {downloads.map((d, i) => (
              <View
                key={`${d.title}-${i}`}
                style={{
                  backgroundColor: color.surface.card,
                  borderRadius: radius.card,
                  padding: space[4],
                  gap: space[2],
                }}
              >
                <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
                  <View style={{ flexDirection: "row", alignItems: "center", gap: space[2] }}>
                    <Download size={18} color={color.accent.text} strokeWidth={1.75} />
                    <Text style={ty.bodyMedium}>{d.title}</Text>
                  </View>
                  <Text style={ty.caption}>{Math.round(d.progress)}%</Text>
                </View>
                <View style={{ height: 6, borderRadius: 3, backgroundColor: color.bg.raised, overflow: "hidden" }}>
                  <View style={{ width: `${Math.round(d.progress)}%`, height: "100%", backgroundColor: color.accent.primary }} />
                </View>
              </View>
            ))}
          </View>
        )}

        {/* Requests */}
        <View style={{ gap: space[2] }}>
          <Text style={ty.caption}>REQUESTS</Text>
          {loading && requests.length === 0 ? (
            <View style={{ paddingVertical: space[8], alignItems: "center" }}>
              <ActivityIndicator size="large" color={color.accent.primary} />
            </View>
          ) : requests.length === 0 ? (
            <Text style={[ty.muted, { textAlign: "center", paddingVertical: space[4] }]}>No media requests yet.</Text>
          ) : (
            requests.map((r) => {
              const chip = chipOf(r, downloads);
              return (
                <View
                  key={r.id}
                  style={{
                    flexDirection: "row",
                    alignItems: "center",
                    gap: space[3],
                    backgroundColor: color.surface.card,
                    borderRadius: radius.card,
                    padding: space[4],
                  }}
                >
                  <View
                    style={{
                      width: 44,
                      height: 60,
                      borderRadius: radius.sm,
                      backgroundColor: color.bg.raised,
                      alignItems: "center",
                      justifyContent: "center",
                    }}
                  >
                    <Film size={22} color={color.text.muted} strokeWidth={1.75} />
                  </View>
                  <View style={{ flex: 1, gap: 2 }}>
                    <Text style={ty.bodyMedium}>{r.title}</Text>
                    <Text style={ty.caption}>
                      {r.kind}{r.requested_by_name ? ` · requested by ${r.requested_by_name}` : ""}
                    </Text>
                    <View style={{ flexDirection: "row", gap: space[2], marginTop: 2 }}>
                      <View
                        style={{
                          paddingHorizontal: space[2],
                          paddingVertical: 2,
                          borderRadius: radius.full,
                          backgroundColor: chip.bg,
                        }}
                      >
                        <Text style={[ty.caption, { color: chip.fg }]}>
                          {chip.label}
                        </Text>
                      </View>
                    </View>
                  </View>
                </View>
              );
            })
          )}
        </View>

        {/* Disk space, the owner's: the same figures and delete-first list as the web */}
        {away && (
          <View style={{ gap: space[2] }}>
            <Text style={ty.h3} accessibilityRole="header">Space</Text>
            <Shut />
          </View>
        )}
        {!away && isOwner && spaceInfo && (
          <View style={{ backgroundColor: color.surface.card, borderRadius: radius.card, borderWidth: 1, borderColor: color.border.subtle, padding: space[4], gap: space[3] }}>
            <View style={{ flexDirection: "row", alignItems: "center", gap: space[2] }}>
              <HardDrive size={18} color={color.text.muted} strokeWidth={1.75} />
              <Text style={ty.h3} accessibilityRole="header">Space</Text>
            </View>
            <Text style={ty.body}>{`Used ${gb(spaceInfo.used_bytes)} of ${gb(spaceInfo.total_bytes)}, ${gb(spaceInfo.free_bytes)} free.`}</Text>
            {lowSpace(spaceInfo) && (
              <Text style={[ty.body, { color: color.state.danger }]} accessibilityRole="alert">{`Running low on space: ${gb(spaceInfo.used_bytes)} used, ${gb(spaceInfo.free_bytes)} free.`}</Text>
            )}
            {spaceInfo.people.map((p) => (
              <Text key={p.requested_by_name} style={ty.small}>{`${p.requested_by_name}: ${p.items} items, ${gb(p.bytes)}`}</Text>
            ))}
            {deleteFirst.length > 0 && <Text style={ty.caption}>DELETE FIRST</Text>}
            {deleteFirst.map((item) => (
              <View key={item.id} style={{ flexDirection: "row", justifyContent: "space-between" }}>
                <Text style={ty.body}>{item.title}</Text>
                <Text style={ty.muted}>{gb(item.size_bytes ?? 0)}</Text>
              </View>
            ))}
          </View>
        )}
      </ScrollView>
    </Screen>
  );
}
