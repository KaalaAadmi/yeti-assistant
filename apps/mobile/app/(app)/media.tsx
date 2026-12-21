import { useRouter } from "expo-router";
import { useCallback, useEffect, useState } from "react";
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
import { Check, ChevronLeft, Download, Film, HardDrive, Plus, Search } from "lucide-react-native";

import { useSession } from "../../src/session";
import { color, radius, space, ty } from "../../src/theme";
import { Button, IconButton, Screen } from "../../src/ui";

type Kind = components["schemas"]["MediaRequest"]["kind"];

type MediaReq = { id: number; title: string; kind: string; status: string; requested_by_name?: string };
type DownloadItem = { title: string; progress: number; eta?: string; state?: string };
type SearchResult = { title: string; kind: Kind; ref: string };
type SpaceInfo = { delete_first?: { title: string; size_bytes?: number; is_owner?: boolean }[] };

const GB = 1_000_000_000;

type Chip = { label: string; fg: string; bg: string };

// Seerr's status plus the download queue decide the chip. Core has no "not released yet" or "needs you" signal for media yet.
function chipOf(r: MediaReq, downloads: DownloadItem[]): Chip {
  const status = r.status.toLowerCase();
  const dl = downloads.find((d) => d.title === r.title);
  if (status === "ready" || status === "available")
    return { label: "Ready", fg: color.state.success, bg: color.state.successSubtle };
  if (dl) return { label: `Downloading ${Math.round(dl.progress)}%`, fg: color.accent.text, bg: color.bg.raised };
  if (status === "pending")
    return { label: "Waiting for approval", fg: color.state.warning, bg: color.bg.raised };
  return { label: r.status, fg: color.text.muted, bg: color.bg.raised };
}

export default function Media() {
  const { api, me } = useSession();
  const router = useRouter();
  const [requests, setRequests] = useState<MediaReq[]>([]);
  const [downloads, setDownloads] = useState<DownloadItem[]>([]);
  const [spaceInfo, setSpaceInfo] = useState<SpaceInfo | null>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [searchResults, setSearchResults] = useState<SearchResult[]>([]);
  const [searching, setSearching] = useState(false);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [note, setNote] = useState<string | null>(null);

  const isOwner = me?.role === "owner";

  const load = useCallback(async () => {
    try {
      const [reqRes, downRes] = await Promise.all([
        api.GET("/v1/media/requests"),
        api.GET("/v1/media/downloads"),
      ]);
      if (reqRes.data) setRequests((reqRes.data.requests ?? []) as MediaReq[]);
      if (downRes.data) setDownloads((downRes.data.downloads ?? []) as DownloadItem[]);
      if (isOwner) {
        try {
          const spRes = await api.GET("/v1/media/space");
          if (spRes.data) {
            setSpaceInfo(spRes.data as SpaceInfo);
          }
        } catch {}
      }
    } catch {
      setNote("I can't reach YETI right now. Is core running?");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [api, isOwner]);

  useEffect(() => {
    void load();
  }, [load]);

  const onRefresh = () => {
    setRefreshing(true);
    void load();
  };

  const doSearch = async () => {
    if (!searchQuery.trim()) return;
    setSearching(true);
    try {
      const res = await api.GET("/v1/media/search", {
        params: { query: { kind: "movie", q: searchQuery.trim() } },
      });
      if (res.data) {
        setSearchResults((res.data.results ?? []) as SearchResult[]);
      }
    } catch {
      setNote("Search failed.");
    } finally {
      setSearching(false);
    }
  };

  const requestMedia = async (item: SearchResult) => {
    try {
      await api.POST("/v1/media/requests", { body: { kind: item.kind, ref: item.ref } });
      setSearchResults([]);
      setSearchQuery("");
      setNote(`Requested ${item.title}.`);
      void load();
    } catch {
      setNote("Could not request media.");
    }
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
            onSubmitEditing={() => void doSearch()}
            returnKeyType="search"
            style={[ty.body, { flex: 1, color: color.text.primary }]}
          />
        </View>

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
                  <Text style={ty.bodyMedium}>{sr.title}</Text>
                  <Text style={ty.caption}>{sr.kind}</Text>
                </View>
                <Button
                  title="Request"
                  tone="primary"
                  style={{ minHeight: 36, paddingHorizontal: space[3] }}
                  onPress={() => void requestMedia(sr)}
                />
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

        {/* Low Space Alert for Owner */}
        {isOwner && deleteFirst.length > 0 && (
          <View
            style={{
              backgroundColor: color.surface.card,
              borderRadius: radius.card,
              borderWidth: 1,
              borderColor: color.state.warning,
              padding: space[4],
              gap: space[3],
            }}
          >
            <View style={{ flexDirection: "row", alignItems: "center", gap: space[2] }}>
              <HardDrive size={18} color={color.state.warning} strokeWidth={1.75} />
              <Text style={ty.h3}>Low disk space</Text>
            </View>
            <Text style={ty.small}>Suggested items to remove first if space is needed:</Text>
            {deleteFirst.map((item, idx) => (
              <View key={idx} style={{ flexDirection: "row", justifyContent: "space-between" }}>
                <Text style={ty.body}>{item.title}</Text>
                {item.size_bytes ? <Text style={ty.muted}>{Math.round(item.size_bytes / GB)} GB</Text> : null}
              </View>
            ))}
          </View>
        )}
      </ScrollView>
    </Screen>
  );
}
