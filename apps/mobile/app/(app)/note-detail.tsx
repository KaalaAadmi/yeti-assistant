import { useLocalSearchParams, useRouter } from "expo-router";
import { useCallback, useEffect, useState } from "react";
import {
  ActivityIndicator,
  ScrollView,
  Text,
  TextInput,
  View,
} from "react-native";
import { ChevronLeft, Trash2 } from "lucide-react-native";

import { useSession } from "../../src/session";
import { color, radius, space, ty } from "../../src/theme";
import { Button, IconButton, Screen } from "../../src/ui";

type Note = {
  id: string;
  title: string | null;
  body: string;
  scope: "personal" | "shared";
  created_at: string;
  updated_at: string;
  mine: boolean;
};

export default function NoteDetail() {
  const { id, new: isNew } = useLocalSearchParams<{ id?: string; new?: string }>();
  const { api } = useSession();
  const router = useRouter();

  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [scope, setScope] = useState<"personal" | "shared">("personal");
  const [loading, setLoading] = useState(!!id);
  const [saving, setSaving] = useState(false);
  const [noteMsg, setNoteMsg] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!id) return;
    try {
      const res = await api.GET("/v1/notes");
      if (res.data) {
        const found = (res.data as unknown as Note[]).find((n) => n.id === id);
        if (found) {
          setTitle(found.title ?? "");
          setBody(found.body);
          setScope(found.scope);
        }
      }
    } catch {
      setNoteMsg("Could not load note.");
    } finally {
      setLoading(false);
    }
  }, [api, id]);

  useEffect(() => {
    void load();
  }, [load]);

  const save = async () => {
    if (!body.trim()) return;
    setSaving(true);
    try {
      if (id) {
        await api.PATCH("/v1/notes/{note_id}", {
          params: { path: { note_id: id } },
          body: { title: title.trim() || null, body: body.trim(), scope, deleted: false },
        });
      } else {
        await api.POST("/v1/notes", {
          body: { title: title.trim() || null, body: body.trim(), scope },
        });
      }
      router.back();
    } catch {
      setNoteMsg("Could not save note.");
    } finally {
      setSaving(false);
    }
  };

  const deleteNote = async () => {
    if (!id) return;
    try {
      await api.PATCH("/v1/notes/{note_id}", {
        params: { path: { note_id: id } },
        body: { deleted: true },
      });
      router.back();
    } catch {
      setNoteMsg("Could not delete note.");
    }
  };

  return (
    <Screen>
      <View style={{ flexDirection: "row", alignItems: "center", paddingHorizontal: space[2], paddingTop: space[2] }}>
        <IconButton icon={ChevronLeft} label="Back to Notes" onPress={() => router.back()} />
        <Text style={[ty.h3, { flex: 1, textAlign: "center" }]} accessibilityRole="header">
          {id ? "Edit Note" : "New Note"}
        </Text>
        {id ? (
          <IconButton icon={Trash2} label="Delete note" tint={color.state.danger} onPress={() => void deleteNote()} />
        ) : (
          <View style={{ width: 44 }} />
        )}
      </View>

      <ScrollView contentContainerStyle={{ padding: space[5], gap: space[4] }} keyboardShouldPersistTaps="handled">
        {noteMsg && <Text accessibilityRole="alert" style={ty.small}>{noteMsg}</Text>}

        {loading ? (
          <View style={{ paddingVertical: space[8], alignItems: "center" }}>
            <ActivityIndicator size="large" color={color.accent.primary} />
          </View>
        ) : (
          <>
            <TextInput
              accessibilityLabel="Note title"
              placeholder="Title (optional)"
              placeholderTextColor={color.text.muted}
              value={title}
              onChangeText={setTitle}
              style={[ty.h2, { color: color.text.primary, borderBottomWidth: 1, borderBottomColor: color.border.subtle, paddingBottom: space[2] }]}
            />

            <TextInput
              accessibilityLabel="Note content"
              placeholder="Start typing your note..."
              placeholderTextColor={color.text.muted}
              value={body}
              onChangeText={setBody}
              multiline
              style={[ty.body, { minHeight: 180, color: color.text.primary, textAlignVertical: "top" }]}
            />

            <Button
              title={saving ? "Saving..." : "Save Note"}
              disabled={saving || !body.trim()}
              onPress={() => void save()}
            />
          </>
        )}
      </ScrollView>
    </Screen>
  );
}
