import { useFocusEffect, useLocalSearchParams, useRouter } from "expo-router";
import { useCallback, useState, useRef } from "react";
import {
  ActivityIndicator,
  ScrollView,
  Text,
  TextInput,
  View,
} from "react-native";
import { ChevronLeft, Trash2 } from "lucide-react-native";
import type { components } from "@yeti/api-client";

import { refused } from "../../src/refused";
import { useSession } from "../../src/session";
import { color, radius, space, ty } from "../../src/theme";
import { Button, IconButton, Screen } from "../../src/ui";

type Note = components["schemas"]["NoteOut"];

export default function NoteDetail() {
  const { id, new: isNew } = useLocalSearchParams<{ id?: string; new?: string }>();
  const { api } = useSession();
  const router = useRouter();

  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [scope, setScope] = useState<"personal" | "shared">("personal");
  const [mine, setMine] = useState(true); // only the author edits (Q50)
  const [canDelete, setCanDelete] = useState(true); // the author, Arnav, or a shared_notes grantee
  const [loading, setLoading] = useState(!!id);
  const [saving, setSaving] = useState(false);
  const [noteMsg, setNoteMsg] = useState<string | null>(null);
  const draft = useRef<string | null>(null); // the note with unsaved typing in it
  const typed = (set: (text: string) => void) => (text: string) => {
    draft.current = id ?? "new";
    set(text);
  };
  const leave = () => {
    draft.current = null;
    router.back();
  };

  const load = useCallback(async () => {
    if (!id) return;
    try {
      const res = await api.GET("/v1/notes/{note_id}", { params: { path: { note_id: id } } });
      if (res.data) {
        setTitle(res.data.title ?? "");
        setBody(res.data.body);
        setScope(res.data.scope);
        setMine(res.data.mine);
        setCanDelete(res.data.can_delete);
      } else {
        setNoteMsg("That note is not there any more.");
      }
    } catch {
      setNoteMsg("Could not load note.");
    } finally {
      setLoading(false);
    }
  }, [api, id]);

  // one mounted screen serves every note: start clean each time it is opened
  useFocusEffect(
    useCallback(() => {
      if (draft.current === (id ?? "new")) return; // back from somewhere else: keep what was typed
      draft.current = null;
      setTitle("");
      setBody("");
      setScope("personal");
      setMine(true);
      setCanDelete(true);
      setNoteMsg(null);
      setLoading(!!id);
      void load();
    }, [id, load]),
  );

  const save = async () => {
    if (!body.trim()) return;
    setSaving(true);
    try {
      const sent = id
        ? api.PATCH("/v1/notes/{note_id}", { params: { path: { note_id: id } }, body: { title: title.trim(), body: body.trim(), scope, deleted: false } })
        : api.POST("/v1/notes", { body: { title: title.trim() || null, body: body.trim(), scope } });
      const problem = await refused(sent, "Could not save note.");
      if (problem) return setNoteMsg(problem);
      leave();
    } catch {
      setNoteMsg("Could not save note.");
    } finally {
      setSaving(false);
    }
  };

  const deleteNote = async () => {
    if (!id) return;
    try {
      const problem = await refused(api.PATCH("/v1/notes/{note_id}", { params: { path: { note_id: id } }, body: { deleted: true } }), "Could not delete note.");
      if (problem) return setNoteMsg(problem);
      leave();
    } catch {
      setNoteMsg("Could not delete note.");
    }
  };

  return (
    <Screen>
      <View style={{ flexDirection: "row", alignItems: "center", paddingHorizontal: space[2], paddingTop: space[2] }}>
        <IconButton icon={ChevronLeft} label="Back to Notes" onPress={leave} />
        <Text style={[ty.h3, { flex: 1, textAlign: "center" }]} accessibilityRole="header">
          {!id ? "New Note" : mine ? "Edit Note" : "Note"}
        </Text>
        {id && canDelete ? (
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
              onChangeText={typed(setTitle)}
              editable={mine}
              style={[ty.h2, { color: color.text.primary, borderBottomWidth: 1, borderBottomColor: color.border.subtle, paddingBottom: space[2] }]}
            />

            <TextInput
              accessibilityLabel="Note content"
              placeholder="Start typing your note..."
              placeholderTextColor={color.text.muted}
              value={body}
              onChangeText={typed(setBody)}
              editable={mine}
              multiline
              style={[ty.body, { minHeight: 180, color: color.text.primary, textAlignVertical: "top" }]}
            />

            {mine ? (
              <Button
                title={saving ? "Saving..." : "Save Note"}
                disabled={saving || !body.trim()}
                onPress={() => void save()}
              />
            ) : (
              <Text style={ty.muted}>Shared by someone else. Only they can change it.</Text>
            )}
          </>
        )}
      </ScrollView>
    </Screen>
  );
}
