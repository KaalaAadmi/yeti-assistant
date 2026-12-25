import { useFocusEffect, useRouter } from "expo-router";
import { useCallback, useRef, useState } from "react";
import {
  ActivityIndicator,
  LayoutAnimation,
  Pressable,
  RefreshControl,
  ScrollView,
  Text,
  TextInput,
  View,
} from "react-native";
import { Check, ChevronLeft, Plus, Trash2 } from "lucide-react-native";
import Swipeable, { type SwipeableMethods } from "react-native-gesture-handler/ReanimatedSwipeable";
import type { components } from "@yeti/api-client";

import { detailOf, refused } from "../../src/refused";
import { useSession } from "../../src/session";
import { color, motion, radius, space, ty } from "../../src/theme";
import { IconButton, Screen } from "../../src/ui";

type ListItem = components["schemas"]["ItemOut"];

type ListData = components["schemas"]["ListOut"];

// Swipe right to tick, left to delete. The checkbox and trash button stay: a swipe is not reachable by a screen reader.
function SwipeRow({ onTick, onDelete, children }: { onTick: () => void; onDelete: () => void; children: React.ReactNode }) {
  const ref = useRef<SwipeableMethods>(null);
  const panel = (bg: string, Icon: typeof Check, side: "flex-start" | "flex-end") => () => (
    <View style={{ flex: 1, backgroundColor: bg, borderRadius: radius.card, justifyContent: "center", alignItems: side, paddingHorizontal: space[5] }}>
      <Icon size={20} color={color.text.primary} strokeWidth={2} />
    </View>
  );
  return (
    <Swipeable
      ref={ref}
      renderLeftActions={panel(color.state.successSubtle, Check, "flex-start")}
      renderRightActions={panel(color.state.dangerSubtle, Trash2, "flex-end")}
      onSwipeableOpen={(direction) => {
        // "right" means the left panel opened: the user swiped right.
        (direction === "right" ? onTick : onDelete)();
        ref.current?.close();
      }}
    >
      {children}
    </Swipeable>
  );
}

export default function Lists() {
  const { api } = useSession();
  const router = useRouter();
  const [lists, setLists] = useState<ListData[]>([]);
  const [selectedListIndex, setSelectedListIndex] = useState(0);
  const [newItemText, setNewItemText] = useState("");
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [note, setNote] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await api.GET("/v1/lists");
      if (res.data) {
        setLists(res.data);
      }
    } catch {
      setNote("I can't reach YETI right now. Is core running?");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [api]);

  useFocusEffect(useCallback(() => void load(), [load])); // a hidden tab stays mounted: read again

  const onRefresh = () => {
    setRefreshing(true);
    void load();
  };

  const currentList = lists[selectedListIndex] ?? lists[0];

  // `typed` is what the keyboard holds at Enter; state can be a redraw behind it
  const addItem = async (typed = newItemText) => {
    const text = typed.trim();
    if (!text || !currentList) return;
    const problem = await refused(api.POST("/v1/lists/{list_id}/items", { params: { path: { list_id: currentList.id } }, body: { text } }), "Could not add item.");
    setNote(problem);
    if (!problem) setNewItemText("");
    void load();
  };

  const toggleItem = async (item: ListItem) => {
    const problem = await refused(api.PATCH("/v1/lists/items/{item_id}", { params: { path: { item_id: item.id } }, body: { done: !item.done } }), "Could not update item.");
    setNote(problem);
    LayoutAnimation.configureNext({ duration: motion.standardMs, update: { type: "easeInEaseOut" } });
    void load();
  };

  const deleteItem = async (itemId: string) => {
    try {
      const { data, error } = await api.DELETE("/v1/lists/items/{item_id}", { params: { path: { item_id: itemId } } });
      if (!data) setNote(detailOf(error, "Could not delete item."));
      else setNote(data.waiting_approval ? "Asked for approval to remove that item from the shared list." : null);
    } catch {
      setNote("Could not delete item.");
    }
    void load();
  };

  return (
    <Screen>
      <View style={{ flexDirection: "row", alignItems: "center", paddingHorizontal: space[2], paddingTop: space[2] }}>
        <IconButton icon={ChevronLeft} label="Back to More" onPress={() => router.back()} />
        <Text style={[ty.h3, { flex: 1, textAlign: "center", marginRight: 44 }]} accessibilityRole="header">
          {currentList?.name ?? "Lists"}
        </Text>
      </View>

      <ScrollView
        contentContainerStyle={{ padding: space[5], gap: space[4] }}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={color.accent.primary} />}
        keyboardShouldPersistTaps="handled"
      >
        {lists.length > 1 && (
          <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: space[2] }}>
            {lists.map((l, idx) => {
              const active = idx === selectedListIndex;
              return (
                <Pressable
                  key={l.id}
                  accessibilityRole="button"
                  accessibilityLabel={l.name}
                  accessibilityState={{ selected: active }}
                  onPress={() => setSelectedListIndex(idx)}
                  style={{
                    paddingHorizontal: space[4],
                    paddingVertical: space[2],
                    borderRadius: radius.full,
                    backgroundColor: active ? color.accent.primary : color.surface.card,
                  }}
                >
                  <Text style={[ty.small, { color: active ? color.text.onAccent : color.text.primary }]}>
                    {l.name}
                  </Text>
                </Pressable>
              );
            })}
          </ScrollView>
        )}

        <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
          <Text style={ty.h1} accessibilityRole="header">{currentList?.name ?? "Shopping"}</Text>
          {currentList?.shared && (
            <View style={{ backgroundColor: color.bg.raised, paddingHorizontal: space[3], paddingVertical: 4, borderRadius: radius.full }}>
              <Text style={[ty.caption, { color: color.text.muted }]}>Shared</Text>
            </View>
          )}
        </View>

        {currentList?.place && <Text style={ty.muted}>Reminds you at {currentList.place}</Text>}

        {note && <Text accessibilityRole="alert" style={ty.small}>{note}</Text>}

        {/* Add item input */}
        <View
          style={{
            flexDirection: "row",
            alignItems: "center",
            gap: space[3],
            paddingHorizontal: space[4],
            paddingVertical: space[3],
            borderRadius: radius.card,
            borderWidth: 1,
            borderStyle: "dashed",
            borderColor: color.border.strong,
          }}
        >
          <Plus size={20} color={color.text.muted} strokeWidth={1.75} />
          <TextInput
            accessibilityLabel="Add an item"
            placeholder="Add an item"
            placeholderTextColor={color.text.muted}
            value={newItemText}
            onChangeText={setNewItemText}
            onSubmitEditing={(e) => void addItem(e?.nativeEvent?.text)}
            returnKeyType="done"
            style={[ty.body, { flex: 1, color: color.text.primary }]}
          />
        </View>

        {loading && lists.length === 0 ? (
          <View style={{ paddingVertical: space[8], alignItems: "center" }}>
            <ActivityIndicator size="large" color={color.accent.primary} />
          </View>
        ) : !currentList || !currentList.items || currentList.items.length === 0 ? (
          <Text style={[ty.muted, { textAlign: "center", paddingVertical: space[6] }]}>No items in this list.</Text>
        ) : (
          <View style={{ gap: space[2] }}>
            {[...currentList.items].sort((a, b) => Number(a.done) - Number(b.done)).map((item) => (
              <SwipeRow key={item.id} onTick={() => void toggleItem(item)} onDelete={() => void deleteItem(item.id)}>
              <View
                style={{
                  flexDirection: "row",
                  alignItems: "center",
                  gap: space[3],
                  backgroundColor: color.surface.card,
                  borderRadius: radius.card,
                  paddingHorizontal: space[4],
                  paddingVertical: space[3],
                }}
              >
                <Pressable
                  accessibilityRole="checkbox"
                  accessibilityLabel={item.text}
                  accessibilityState={{ checked: item.done }}
                  onPress={() => void toggleItem(item)}
                  style={{
                    width: 24,
                    height: 24,
                    borderRadius: radius.sm,
                    borderWidth: 1.5,
                    borderColor: item.done ? color.accent.primary : color.border.strong,
                    backgroundColor: item.done ? color.accent.primary : "transparent",
                    alignItems: "center",
                    justifyContent: "center",
                  }}
                >
                  {item.done && <Check size={16} color={color.text.onAccent} strokeWidth={2.5} />}
                </Pressable>
                <Text
                  style={[
                    ty.body,
                    {
                      flex: 1,
                      color: item.done ? color.text.muted : color.text.primary,
                      textDecorationLine: item.done ? "line-through" : "none",
                    },
                  ]}
                >
                  {item.text}
                </Text>
                <IconButton
                  icon={Trash2}
                  label={`Delete ${item.text}`}
                  size={18}
                  tint={color.text.muted}
                  onPress={() => void deleteItem(item.id)}
                />
              </View>
              </SwipeRow>
            ))}
          </View>
        )}
      </ScrollView>
    </Screen>
  );
}
