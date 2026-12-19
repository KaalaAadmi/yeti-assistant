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
import { ChevronLeft, FileText, Lock, Plus, Search } from "lucide-react-native";

import { useSession } from "../../src/session";
import { color, radius, space, ty } from "../../src/theme";
import { IconButton, Screen } from "../../src/ui";

type Note = {
  id: string;
  title: string | null;
  body?: string;
  excerpt?: string;
  scope?: "personal" | "shared";
  is_shared?: boolean;
  created_at?: string;
  updated_at?: string;
  mine?: boolean;
};

export default function Notes() {
  const { api } = useSession();
  const router = useRouter();
  const [notes, setNotes] = useState<Note[]>([]);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [note, setNote] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await api.GET("/v1/notes");
      if (res.data) {
        setNotes(res.data as unknown as Note[]);
      }
    } catch {
      setNote("I can't reach YETI right now. Is core running?");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [api]);

  useEffect(() => {
    void load();
  }, [load]);

  const onRefresh = () => {
    setRefreshing(true);
    void load();
  };

  const filtered = notes.filter((n) => {
    if (!search.trim()) return true;
    const q = search.toLowerCase();
    const bodyText = n.body ?? n.excerpt ?? "";
    return ((n.title && n.title.toLowerCase().includes(q)) || bodyText.toLowerCase().includes(q));
  });

  const personal = filtered.filter((n) => n.scope === "personal" || (!n.scope && !n.is_shared));
  const shared = filtered.filter((n) => n.scope === "shared" || (!n.scope && !!n.is_shared));

  return (
    <Screen>
      <View style={{ flexDirection: "row", alignItems: "center", paddingHorizontal: space[2], paddingTop: space[2] }}>
        <IconButton icon={ChevronLeft} label="Back to More" onPress={() => router.back()} />
        <Text style={[ty.h3, { flex: 1, textAlign: "center" }]} accessibilityRole="header">Notes</Text>
        <IconButton
          icon={Plus}
          label="New note"
          tint={color.accent.text}
          onPress={() => router.push("/note-detail?new=true" as never)}
        />
      </View>

      <ScrollView
        contentContainerStyle={{ padding: space[5], gap: space[4] }}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={color.accent.primary} />}
        keyboardShouldPersistTaps="handled"
      >
        <Text style={ty.h1} accessibilityRole="header">Notes</Text>

        {note && <Text accessibilityRole="alert" style={ty.small}>{note}</Text>}

        {/* Search bar */}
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
            accessibilityLabel="Search notes"
            placeholder="Search notes"
            placeholderTextColor={color.text.muted}
            value={search}
            onChangeText={setSearch}
            style={[ty.body, { flex: 1, color: color.text.primary }]}
          />
        </View>

        {loading && notes.length === 0 ? (
          <View style={{ paddingVertical: space[8], alignItems: "center" }}>
            <ActivityIndicator size="large" color={color.accent.primary} />
          </View>
        ) : filtered.length === 0 ? (
          <Text style={[ty.muted, { textAlign: "center", paddingVertical: space[6] }]}>No notes found.</Text>
        ) : (
          <>
            {personal.length > 0 && (
              <View style={{ gap: space[2] }}>
                <Text style={ty.caption}>PERSONAL</Text>
                {personal.map((n) => {
                  const preview = n.body ?? n.excerpt ?? "";
                  return (
                    <Pressable
                      key={n.id}
                      accessibilityRole="button"
                      accessibilityLabel={n.title ?? preview.slice(0, 30)}
                      onPress={() => router.push(`/note-detail?id=${n.id}` as never)}
                      style={{
                        backgroundColor: color.surface.card,
                        borderRadius: radius.card,
                        padding: space[4],
                        gap: 4,
                      }}
                    >
                      <View style={{ flexDirection: "row", alignItems: "center", gap: space[2] }}>
                        <Text style={[ty.bodyMedium, { flex: 1 }]}>{n.title ?? "Untitled"}</Text>
                        <Lock size={14} color={color.state.private} strokeWidth={1.75} />
                      </View>
                      <Text numberOfLines={2} style={ty.muted}>
                        {preview}
                      </Text>
                    </Pressable>
                  );
                })}
              </View>
            )}

            {shared.length > 0 && (
              <View style={{ gap: space[2] }}>
                <Text style={ty.caption}>SHARED WITH HOUSE</Text>
                {shared.map((n) => {
                  const preview = n.body ?? n.excerpt ?? "";
                  return (
                    <Pressable
                      key={n.id}
                      accessibilityRole="button"
                      accessibilityLabel={n.title ?? preview.slice(0, 30)}
                      onPress={() => router.push(`/note-detail?id=${n.id}` as never)}
                      style={{
                        backgroundColor: color.surface.card,
                        borderRadius: radius.card,
                        padding: space[4],
                        gap: 4,
                      }}
                    >
                      <Text style={ty.bodyMedium}>{n.title ?? "Untitled"}</Text>
                      <Text numberOfLines={2} style={ty.muted}>
                        {preview}
                      </Text>
                    </Pressable>
                  );
                })}
              </View>
            )}
          </>
        )}
      </ScrollView>
    </Screen>
  );
}
