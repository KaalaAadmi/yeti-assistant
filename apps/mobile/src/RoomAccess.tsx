// Who can use a room: the owner says whose it is; its person (or the owner) says who else is in it.
import { useState } from "react";
import { Pressable, Text, View } from "react-native";
import type { components } from "@yeti/api-client";

import { Shut, useAway } from "./Away";
import { useSession } from "./session";
import { color, radius, space, ty } from "./theme";

type Room = components["schemas"]["RoomOut"];
type Person = components["schemas"]["PersonName"];

export function RoomAccess({ room, people, myId, onChanged, onFailed }: { room: Room; people: Person[]; myId: string | null; onChanged: () => void; onFailed: () => void }) {
  const { api, me } = useSession();
  const [open, setOpen] = useState(false);
  const owner = me?.role === "owner";
  const away = useAway(); // whose a room is, and other people's rooms, change over Tailscale only
  const inside = room.access ?? [];
  const nameOf = (id: string) => people.find((p) => p.id === id)?.display_name ?? "Someone";

  const send = async (request: () => Promise<{ response: { ok: boolean } }>) => {
    try {
      if (!(await request()).response.ok) return onFailed();
      onChanged();
    } catch {
      onFailed();
    }
  };
  const room_id = room.id;
  const setPrivate = (private_to: string | null) => void send(() => api.PATCH("/v1/home/rooms/{room_id}", { params: { path: { room_id } }, body: { private_to } }));
  const toggle = (person_id: string) =>
    void send(() =>
      inside.includes(person_id)
        ? api.DELETE("/v1/home/rooms/{room_id}/access/{person_id}", { params: { path: { room_id, person_id } } })
        : api.PUT("/v1/home/rooms/{room_id}/access", { params: { path: { room_id } }, body: { user_id: person_id } }),
    );

  const chip = (key: string, label: string, role: "radio" | "checkbox", selected: boolean, onPress: () => void, text: string) => (
    <Pressable
      key={key}
      accessibilityRole={role}
      accessibilityLabel={label}
      accessibilityState={{ checked: selected }}
      onPress={onPress}
      style={{ minHeight: 44, justifyContent: "center", paddingHorizontal: space[4], borderRadius: radius.full, borderWidth: 1, borderColor: selected ? color.accent.primary : color.border.subtle, backgroundColor: selected ? color.accent.subtle : "transparent" }}
    >
      <Text style={ty.small}>{text}</Text>
    </Pressable>
  );
  // the global "room" is the devices with no area: it has no privacy
  const mayEdit = room.id !== "global" && (owner || (!!room.private_to && room.private_to === myId));

  return (
    <View style={{ gap: space[2] }}>
      {room.private_to && <Text style={[ty.caption, { color: color.state.private }]}>Private to {[room.private_to, ...inside].map(nameOf).join(", ")}</Text>}
      {mayEdit && (
        <Pressable accessibilityRole="button" accessibilityLabel={`Who can use ${room.name}`} accessibilityState={{ expanded: open }} onPress={() => setOpen(!open)} style={{ minHeight: 44, justifyContent: "center" }}>
          <Text style={[ty.small, { color: color.accent.text }]}>Who can use it</Text>
        </Pressable>
      )}
      {mayEdit && open && away && <Shut />}
      {mayEdit && open && owner && !away && (
        <View accessibilityRole="radiogroup" style={{ flexDirection: "row", flexWrap: "wrap", gap: space[2] }}>
          {chip("all", "Everyone", "radio", !room.private_to, () => setPrivate(null), "Everyone")}
          {people.map((p) => chip(p.id, `Private to ${p.display_name}`, "radio", room.private_to === p.id, () => setPrivate(p.id), p.display_name))}
        </View>
      )}
      {mayEdit && open && room.private_to && (!away || room.private_to === myId) && (
        <View style={{ gap: space[2] }}>
          <Text style={ty.muted}>Also in this room</Text>
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space[2] }}>
            {people.filter((p) => p.id !== room.private_to).map((p) => chip(p.id, `${p.display_name} is in ${room.name}`, "checkbox", inside.includes(p.id), () => toggle(p.id), p.display_name))}
          </View>
        </View>
      )}
    </View>
  );
}
