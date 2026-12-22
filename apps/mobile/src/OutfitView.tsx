import { useEffect, useState } from "react";
import { Image, Text, View } from "react-native";
import type { components } from "@yeti/api-client";

import { API_URL } from "./config";
import { useSession } from "./session";
import { color, radius, space, ty } from "./theme";
import { Button } from "./ui";

export type OutfitData = components["schemas"]["Outfit"];

/** A wardrobe photo: core serves it only to its owner, so the request carries the sign-in. */
export function Garment({ id, name, full = false }: { id: string; name: string; full?: boolean }) {
  const { me } = useSession();
  return (
    <View style={{ width: full ? "100%" : "48%", gap: space[1] }}>
      <Image
        accessibilityRole="image"
        accessibilityLabel={name}
        source={{ uri: `${API_URL}/v1/wardrobe/items/${encodeURIComponent(id)}/photo`, headers: { "X-Dev-User": me!.role } }}
        style={{ width: "100%", aspectRatio: 1, borderRadius: radius.card, backgroundColor: color.surface.elevated }}
      />
      <Text style={ty.caption}>{name}</Text>
    </View>
  );
}

/** One outfit: on the Wardrobe screen, on Today and under a chat reply. */
export function OutfitView({ outfit }: { outfit: OutfitData }) {
  const { api } = useSession();
  const [shown, setShown] = useState(outfit);
  const [option, setOption] = useState(0);
  const [note, setNote] = useState<string | null>(null);
  // a reload that brings the same outfit keeps the option the person chose
  const same = `${outfit.title}|${outfit.why}|${outfit.items.map((i) => i.id).join()}`;
  useEffect(() => {
    setShown(outfit);
    setOption(0);
    setNote(null);
  }, [same]); // eslint-disable-line react-hooks/exhaustive-deps

  async function worn() {
    try {
      const { response } = await api.POST("/v1/wardrobe/worn", { body: { item_ids: shown.items.map((i) => i.id) } });
      setNote(response.ok ? "Noted." : "That didn't save.");
    } catch {
      setNote("I can't reach YETI right now.");
    }
  }

  // shortcut: asks for another of today's outfit, so an occasion named in chat is not carried over
  async function another() {
    setNote(null);
    try {
      const { data } = await api.GET("/v1/wardrobe", { params: { query: { option: option + 1 } } });
      if (!data) return setNote("I couldn't get another one.");
      setOption(option + 1);
      setShown(data.outfit);
    } catch {
      setNote("I can't reach YETI right now.");
    }
  }

  return (
    <View
      accessibilityLabel="Outfit"
      style={{ alignSelf: "stretch", backgroundColor: color.surface.card, borderRadius: radius.card, borderWidth: 1, borderColor: color.border.subtle, padding: space[4], gap: space[3] }}
    >
      <Text style={ty.h3}>{shown.title}</Text>
      <View style={{ flexDirection: "row", flexWrap: "wrap", justifyContent: "space-between", rowGap: space[3] }}>
        {shown.items.map((i) => (
          <Garment key={i.id} id={i.id} name={i.name} />
        ))}
      </View>
      <Text style={ty.body}>{shown.why}</Text>
      {shown.demo && <Text style={ty.caption}>(demo data)</Text>}
      {note && <Text accessibilityRole="alert" style={ty.small}>{note}</Text>}
      <Button title="Wore this" onPress={() => void worn()} />
      <Button title="Another option" tone="secondary" onPress={() => void another()} />
    </View>
  );
}
