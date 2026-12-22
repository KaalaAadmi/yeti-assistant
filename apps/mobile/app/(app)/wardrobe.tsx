import * as ImagePicker from "expo-image-picker";
import { Redirect, useRouter } from "expo-router";
import { useCallback, useEffect, useRef, useState } from "react";
import { Image, Pressable, ScrollView, Switch, Text, TextInput, View } from "react-native";
import type { components } from "@yeti/api-client";
import { ChevronLeft } from "lucide-react-native";

import { Garment, OutfitView } from "../../src/OutfitView";
import { useSession } from "../../src/session";
import { color, radius, space, ty } from "../../src/theme";
import { Button, IconButton, Screen, Section } from "../../src/ui";

type Data = components["schemas"]["WardrobeOut"];
type Tags = components["schemas"]["Tags"];
type Form = { id?: string; photo?: string; name: string; tags: Tags };

const TABS = ["Items", "Outfits", "Verdicts"] as const;
const GROUPS = [["all", "All"], ["tops", "Tops"], ["trousers", "Trousers"], ["shoes", "Shoes"], ["layers", "Layers"]] as const;
const TOGGLES = [
  ["office_days", "On office days", "In the morning brief"],
  ["before_events", "Before calendar events", "Dinners, weddings, interviews"],
  ["every_morning", "Every morning", "Even on home days"],
] as const;
const FIELDS = [["kind", "Type"], ["colour", "Colour"], ["season", "Season"], ["formality", "Formality"]] as const;
const OFFLINE = "I can't reach YETI right now.";

const why = (error: unknown) => {
  const detail = (error as { detail?: unknown } | undefined)?.detail;
  return typeof detail === "string" ? detail : "That didn't work.";
};

function Chips<T extends string>({ options, value, onPick }: { options: readonly (readonly [T, string])[]; value: T; onPick: (v: T) => void }) {
  return (
    <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space[2] }}>
      {options.map(([v, text]) => (
        <Pressable
          key={v}
          accessibilityRole="tab"
          accessibilityState={{ selected: v === value }}
          onPress={() => onPick(v)}
          style={{ minHeight: 44, justifyContent: "center", paddingHorizontal: space[4], borderRadius: radius.full, backgroundColor: v === value ? color.surface.elevated : color.surface.card }}
        >
          <Text style={[ty.small, { color: v === value ? color.text.primary : color.text.muted }]}>{text}</Text>
        </Pressable>
      ))}
    </View>
  );
}

export default function Wardrobe() {
  const { api, me } = useSession();
  const router = useRouter();
  const [data, setData] = useState<Data | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [tab, setTab] = useState<(typeof TABS)[number]>("Items");
  const [group, setGroup] = useState<string>("all");
  const [form, setForm] = useState<Form | null>(null);
  const owner = me?.role === "owner";
  const [busy, setBusy] = useState(false);
  const running = useRef(false); // state alone lets a second tap through before the redraw

  const load = useCallback(async () => {
    try {
      const res = await api.GET("/v1/wardrobe");
      if (res.data) setData(res.data);
      else setNote(why(res.error));
    } catch {
      setNote(OFFLINE);
    }
  }, [api]);
  useEffect(() => {
    if (owner) void load();
  }, [owner, load]);

  if (!owner) return <Redirect href="/chat" />;

  // one save or photo at a time: a second tap would add the item twice
  async function guard(run: () => Promise<void>) {
    if (running.current) return;
    running.current = true;
    setBusy(true);
    setNote(null);
    try {
      await run();
    } catch {
      setNote(OFFLINE);
    } finally {
      running.current = false;
      setBusy(false);
    }
  }

  /** A photo from the camera or the library, as base64 JPEG. Null when nothing was picked. */
  async function pick(camera: boolean): Promise<string | null> {
    if (camera && !(await ImagePicker.requestCameraPermissionsAsync()).granted) {
      setNote("YETI needs the camera for that. Allow it in iOS Settings, or choose a photo.");
      return null;
    }
    const options = { mediaTypes: ["images" as const], base64: true, quality: 0.5 };
    const got = await (camera ? ImagePicker.launchCameraAsync(options) : ImagePicker.launchImageLibraryAsync(options));
    return got.canceled ? null : (got.assets[0]?.base64 ?? null);
  }

  const add = (camera: boolean) =>
    guard(async () => {
      const photo = await pick(camera);
      if (!photo) return;
      const res = await api.POST("/v1/wardrobe/tags", { body: { photo } });
      if (res.data) setForm({ photo, name: "Add an item", tags: res.data });
      else setNote(why(res.error));
    });

  const judge = (camera: boolean) =>
    guard(async () => {
      const photo = await pick(camera);
      if (!photo) return;
      const res = await api.POST("/v1/wardrobe/verdicts", { body: { photo } });
      if (res.data) await load();
      else setNote(why(res.error));
    });

  const save = () =>
    guard(async () => {
      if (!form) return;
      const res = form.id
        ? await api.PATCH("/v1/wardrobe/items/{item_id}", { params: { path: { item_id: form.id } }, body: form.tags })
        : await api.POST("/v1/wardrobe/items", { body: { photo: form.photo!, tags: form.tags } });
      if (!res.data) return setNote(why(res.error));
      setForm(null);
      await load();
    });

  const toggle = (key: (typeof TOGGLES)[number][0], on: boolean) =>
    guard(async () => {
      const res = await api.PATCH("/v1/wardrobe/settings", { body: { [key]: on } });
      if (res.data) setData((d) => d && { ...d, suggest: res.data });
      else setNote(why(res.error));
    });

  const shown = data?.items.filter((i) => group === "all" || i.group === group) ?? [];

  return (
    <Screen>
      <ScrollView contentContainerStyle={{ padding: space[5], gap: space[4] }} keyboardShouldPersistTaps="handled">
        <View style={{ flexDirection: "row", alignItems: "center", gap: space[2] }}>
          <IconButton icon={ChevronLeft} label={form ? "Back to Wardrobe" : "Back to More"} onPress={() => (form ? setForm(null) : router.navigate("/more"))} />
          <Text style={ty.h1} accessibilityRole="header">{form ? form.name : "Wardrobe"}</Text>
        </View>
        {busy && <Text style={ty.muted}>Working…</Text>}
        {note && <Text accessibilityRole="alert" style={ty.small}>{note}</Text>}

        {form ? (
          <>
            {form.id ? (
              <Garment id={form.id} name={form.name} />
            ) : (
              <Image accessibilityLabel="The photo" source={{ uri: `data:image/jpeg;base64,${form.photo}` }} style={{ width: "48%", aspectRatio: 1, borderRadius: radius.card }} />
            )}
            {!form.id && <Text style={ty.muted}>Tagged by the Wardrobe Engine. Change anything it got wrong.</Text>}
            {FIELDS.map(([key, text]) => (
              <View key={key} style={{ gap: space[1] }}>
                <Text style={ty.caption}>{text.toUpperCase()}</Text>
                <TextInput
                  accessibilityLabel={text}
                  value={form.tags[key] ?? ""}
                  maxLength={30}
                  onChangeText={(v) => setForm({ ...form, tags: { ...form.tags, [key]: v } })}
                  style={[ty.body, { backgroundColor: color.surface.card, borderRadius: radius.button, padding: space[3], minHeight: 44 }]}
                />
              </View>
            ))}
            <Button title={form.id ? "Save tags" : "Save to “Clothes”"} disabled={busy || FIELDS.some(([k]) => !form.tags[k]?.trim())} onPress={() => void save()} />
          </>
        ) : (
          data && (
            <>
              <Chips options={TABS.map((t) => [t, t === "Items" ? `Items · ${data.items.length}` : t] as const)} value={tab} onPick={setTab} />
              {data.demo && <Text style={ty.caption}>(demo data)</Text>}

              {tab === "Items" && (
                <>
                  <Button title="Take a photo" onPress={() => void add(true)} />
                  <Button title="Choose a photo" tone="secondary" onPress={() => void add(false)} />
                  <Text style={ty.caption}>Photo of the item on its own, no one wearing it.</Text>
                  <Chips options={GROUPS} value={group} onPick={setGroup} />
                  <View style={{ flexDirection: "row", flexWrap: "wrap", justifyContent: "space-between", rowGap: space[3] }}>
                    {shown.map((i) => (
                      <Pressable
                        key={i.id}
                        accessibilityRole="button"
                        accessibilityLabel={`Edit ${i.name}`}
                        onPress={() => setForm({ id: i.id, name: i.name, tags: { kind: i.kind, colour: i.colour, season: i.season, formality: i.formality } })}
                        style={{ width: "48%" }}
                      >
                        <Garment id={i.id} name={i.name} full />
                      </Pressable>
                    ))}
                  </View>
                </>
              )}

              {tab === "Outfits" && (
                <>
                  <OutfitView outfit={data.outfit} />
                  <Section title="Suggest an outfit">
                    {TOGGLES.map(([key, text, sub]) => (
                      <View key={key} style={{ flexDirection: "row", alignItems: "center", gap: space[3] }}>
                        <View style={{ flex: 1 }}>
                          <Text style={ty.body}>{text}</Text>
                          <Text style={ty.caption}>{sub}</Text>
                        </View>
                        <Switch accessibilityLabel={text} value={data.suggest[key]} onValueChange={(on) => void toggle(key, on)} trackColor={{ true: color.accent.primary }} />
                      </View>
                    ))}
                  </Section>
                  <Text style={ty.muted}>Ask any time: “What should I wear?”. Say “wore this” and YETI won’t suggest it again too soon.</Text>
                </>
              )}

              {tab === "Verdicts" && (
                <>
                  <Button title="Should I buy this? Take a photo" onPress={() => void judge(true)} />
                  <Button title="Choose a photo to judge" tone="secondary" onPress={() => void judge(false)} />
                  {data.verdicts.length === 0 && <Text style={ty.muted}>None yet.</Text>}
                  {data.verdicts.map((v, n) => (
                    <Section key={n} title={v.buy ? "Buy" : "Skip"}>
                      <Text style={ty.body}>{v.why}</Text>
                    </Section>
                  ))}
                </>
              )}
            </>
          )
        )}
      </ScrollView>
    </Screen>
  );
}
