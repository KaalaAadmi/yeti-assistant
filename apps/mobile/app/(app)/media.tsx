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
import { Check, ChevronLeft, Download, Film, HardDrive, Plus, Search } from "lucide-react-native";

import { useSession } from "../../src/session";
import { color, radius, space, ty } from "../../src/theme";
import { Button, IconButton, Screen } from "../../src/ui";

type MediaReq = {
  id: string;
  title: string;
  kind: string;
  status: string;
  requested_by?: string;
};

type DownloadItem = {
  id: string;
  title: string;
  progress: number;
  speed?: string;
};

type SpaceInfo = {
  free_gb?: number;
  total_gb?: number;
  delete_first?: { title: string; size_gb?: number }[];
};

export default function Media() {
  const { api, me } = useSession();
  const router = useRouter();
  const [requests, setRequests] = useState<MediaReq[]>([]);
  const [downloads, setDownloads] = useState<DownloadItem[]>([]);
  const [spaceInfo, setSpaceInfo] = useState<SpaceInfo | null>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [searchResults, setSearchResults] = useState<{ title: string; kind: string; ref: string }[]>([]);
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
      if (reqRes.data) {
        const arr = Array.isArray(reqRes.data) ? reqRes.data : (reqRes.data as { requests?: MediaReq[] }).requests ?? [];
        setRequests(arr as MediaReq[]);
      }
      if (downRes.data) {
        const arr = Array.isArray(downRes.data) ? downRes.data : (downRes.data as { downloads?: DownloadItem[] }).downloads ?? [];
        setDownloads(arr as DownloadItem[]);
      }
      if (isOwner) {
        try {
          const spRes = await api.GET("/v1/media/space");
          if (spRes.data) {
            setSpaceInfo(spRes.data as unknown as SpaceInfo);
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
        setSearchResults(((res.data as { results?: { title: string; kind: string; ref: string }[] }).results ?? []));
      }
    } catch {
      setNote("Search failed.");
    } finally {
      setSearching(false);
    }
  };

  const requestMedia = async (item: { title: string; kind: string; ref: string }) => {
    try {
      await api.POST("/v1/media/requests", {
        body: { kind: item.kind, ref: item.ref, title: item.title } as never,
      });
      setSearchResults([]);
      setSearchQuery("");
      setNote(`Requested ${item.title}.`);
      void load();
    } catch {
      setNote("Could not request media.");
    }
  };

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
            {downloads.map((d) => (
              <View
                key={d.id}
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
                  <Text style={ty.caption}>{Math.round(d.progress * 100)}%</Text>
                </View>
                <View style={{ height: 6, borderRadius: 3, backgroundColor: color.bg.raised, overflow: "hidden" }}>
                  <View style={{ width: `${Math.round(d.progress * 100)}%`, height: "100%", backgroundColor: color.accent.primary }} />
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
              const isReady = r.status.toLowerCase() === "ready";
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
                      {r.kind}{r.requested_by ? ` · requested by ${r.requested_by}` : ""}
                    </Text>
                    <View style={{ flexDirection: "row", gap: space[2], marginTop: 2 }}>
                      <View
                        style={{
                          paddingHorizontal: space[2],
                          paddingVertical: 2,
                          borderRadius: radius.full,
                          backgroundColor: isReady ? color.state.successSubtle : color.bg.raised,
                        }}
                      >
                        <Text style={[ty.caption, { color: isReady ? color.state.success : color.text.muted }]}>
                          {r.status}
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
        {isOwner && spaceInfo?.delete_first && spaceInfo.delete_first.length > 0 && (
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
            {spaceInfo.delete_first.map((item, idx) => (
              <View key={idx} style={{ flexDirection: "row", justifyContent: "space-between" }}>
                <Text style={ty.body}>{item.title}</Text>
                {item.size_gb && <Text style={ty.muted}>{item.size_gb} GB</Text>}
              </View>
            ))}
          </View>
        )}
      </ScrollView>
    </Screen>
  );
}
