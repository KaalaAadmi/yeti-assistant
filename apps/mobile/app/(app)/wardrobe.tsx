import { Redirect, useFocusEffect, useRouter } from "expo-router";
import { useCallback, useEffect, useRef, useState } from "react";
import { Pressable, ScrollView, Switch, Text, TextInput, View } from "react-native";
import type { components } from "@yeti/api-client";
import { ChevronLeft } from "lucide-react-native";

import { Garment, type OutfitData, OutfitView, opinionLine, verdictWord } from "../../src/OutfitView";
import { useSession } from "../../src/session";
import { color, radius, space, ty } from "../../src/theme";
import { Button, IconButton, Screen, Section } from "../../src/ui";

type Data = components["schemas"]["WardrobeOut"];
type Item = components["schemas"]["WardrobeItem"];
type Past = components["schemas"]["History"];
type Patch = components["schemas"]["ClothingPatch"];
type Form = { item: Item; changed: Record<string, string> };

const TABS = ["Items", "Outfits", "History"] as const;
const PAST = [["outfits", "Outfits worn and suggested"], ["verdicts", "Verdicts"]] as const;
const GROUPS = [["all", "All"], ["tops", "Tops"], ["trousers", "Trousers"], ["shoes", "Shoes"], ["layers", "Layers"]] as const;
const TOGGLES = [
  ["office_days", "On office days", "In the morning brief"],
  ["before_events", "Before calendar events", "Dinners, weddings, interviews"],
  ["every_morning", "Every morning", "Even on home days"],
] as const;
const FIELDS = [["name", "Name"], ["category", "Category"], ["subtype", "Type"], ["colour", "Colour"], ["season", "Season"], ["formality", "Formality"]] as const;
const ADD_HINT = "To add clothes, take a photo of one item with the camera, then add it to “Clothes” in Immich.";
const OFFLINE = "I can't reach YETI right now.";

const day = (iso: string) => new Date(iso).toLocaleDateString("en-IE", { weekday: "short", day: "numeric", month: "short" });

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

const input = [ty.body, { backgroundColor: color.surface.card, borderRadius: radius.button, padding: space[3], minHeight: 44 }];

export default function Wardrobe() {
  const { api, me } = useSession();
  const router = useRouter();
  const [data, setData] = useState<Data | null>(null);
  const [past, setPast] = useState<Past | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [tab, setTab] = useState<(typeof TABS)[number]>("Items");
  const [pastTab, setPastTab] = useState<(typeof PAST)[number][0]>("outfits");
  const [group, setGroup] = useState<string>("all");
  const [form, setForm] = useState<Form | null>(null);
  const [outfit, setOutfit] = useState<OutfitData | null>(null);
  const [occasion, setOccasion] = useState("");
  const [same, setSame] = useState<string | null>(null); // the pending item being matched
  const [redone, setRedone] = useState(0);
  const owner = me?.role === "owner";
  const [busy, setBusy] = useState(false);
  const running = useRef(false); // state alone lets a second tap through before the redraw

  const load = useCallback(async () => {
    try {
      const res = await api.GET("/v1/wardrobe");
      if (!res.data) return setNote(why(res.error));
      setData(res.data);
      const history = await api.GET("/v1/wardrobe/history");
      if (history.data) setPast(history.data);
    } catch {
      setNote(OFFLINE);
    }
  }, [api]);
  // the tab stays mounted: read again each time it is opened
  useFocusEffect(
    useCallback(() => {
      if (owner) void load();
    }, [owner, load]),
  );

  // shortcut: the Engine cuts out after it replies, so read once more; a slower one shows next visit
  const later = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(() => () => clearTimeout(later.current), []);
  const readAgain = () => {
    clearTimeout(later.current);
    later.current = setTimeout(() => void load(), 20_000);
  };

  if (!owner) return <Redirect href="/chat" />;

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

  const patch = (item_id: string, body: Patch) =>
    guard(async () => {
      const res = await api.PATCH("/v1/wardrobe/items/{item_id}", { params: { path: { item_id } }, body });
      if (!res.data) return setNote(why(res.error));
      setForm(null);
      setRedone((n) => n + 1);
      await load();
      if ("cutout" in body) readAgain();
    });

  const resolve = (item_id: string, body: components["schemas"]["Resolve"]) =>
    guard(async () => {
      const res = await api.POST("/v1/wardrobe/items/{item_id}/resolve", { params: { path: { item_id } }, body });
      if (!res.data) return setNote(why(res.error));
      setSame(null);
      await load();
    });

  const sync = () =>
    guard(async () => {
      const res = await api.POST("/v1/wardrobe/sync");
      if (!res.data) return setNote(why(res.error));
      await load();
      setNote(res.data.text);
      readAgain();
    });

  const suggest = () =>
    guard(async () => {
      const res = await api.POST("/v1/wardrobe/outfits", { body: { occasion } });
      if (res.data) setOutfit(res.data);
      else setNote(why(res.error));
    });

  const toggle = (key: (typeof TOGGLES)[number][0], on: boolean) =>
    guard(async () => {
      const res = await api.PATCH("/v1/wardrobe/settings", { body: { [key]: on } });
      if (res.data) setData((d) => d && { ...d, suggest: res.data });
      else setNote(why(res.error));
    });

  const pending = data?.items.filter((i) => i.status === "pending") ?? [];
  const mine = data?.items.filter((i) => i.status === "active" || i.status === "out") ?? [];
  const shown = mine.filter((i) => group === "all" || i.group === group);

  return (
    <Screen>
      <ScrollView contentContainerStyle={{ padding: space[5], gap: space[4] }} keyboardShouldPersistTaps="handled">
        <View style={{ flexDirection: "row", alignItems: "center", gap: space[2] }}>
          <IconButton icon={ChevronLeft} label={form ? "Back to Wardrobe" : "Back to More"} onPress={() => (form ? setForm(null) : router.navigate("/more"))} />
          <Text style={ty.h1} accessibilityRole="header">{form ? form.item.name : "Wardrobe"}</Text>
        </View>
        {busy && <Text style={ty.muted}>Working…</Text>}
        {note && <Text accessibilityRole="alert" style={ty.small}>{note}</Text>}

        {form ? (
          <>
            <Garment id={form.item.id} name={form.item.name} />
            {FIELDS.map(([key, text]) => (
              <View key={key} style={{ gap: space[1] }}>
                <Text style={ty.caption}>{text.toUpperCase()}</Text>
                <TextInput accessibilityLabel={text} value={form.changed[key] ?? form.item[key]} maxLength={60} onChangeText={(v) => setForm({ ...form, changed: { ...form.changed, [key]: v } })} style={input} />
              </View>
            ))}
            {/* only what he changed: an override wins over the Engine's own tag for good */}
            <Button title="Save tags" disabled={busy || Object.keys(form.changed).length === 0 || Object.values(form.changed).some((v) => !v.trim())} onPress={() => void patch(form.item.id, { overrides: form.changed })} />
            <Button title={form.item.status === "out" ? "Back" : "In the wash"} tone="secondary" disabled={busy} onPress={() => void patch(form.item.id, { status: form.item.status === "out" ? "back" : "out" })} />
          </>
        ) : (
          data && (
            <>
              <Chips options={TABS.map((t) => [t, t === "Items" ? `Items · ${mine.length}` : t] as const)} value={tab} onPick={setTab} />
              {data.demo && <Text style={ty.caption}>(demo data)</Text>}

              {tab === "Items" && (
                <>
                  <Text style={ty.caption}>{ADD_HINT}</Text>
                  <Button title="Sync" tone="secondary" disabled={busy} onPress={() => void sync()} />
                  {data.items.length === 0 && <Text style={ty.muted}>No clothes yet.</Text>}
                  {pending.length > 0 && (
                    <Section title="New from Immich">
                      {pending.map((i) => (
                        <View key={i.id} accessibilityLabel={`New: ${i.name}`} style={{ gap: space[2] }}>
                          <Garment id={i.id} name={i.name} version={`${i.cutout}${redone || ""}`} />
                          {i.uncertain.length > 0 && <Text style={ty.caption}>{`Not sure of: ${i.uncertain.join(", ")}.`}</Text>}
                          <Button title="Accept" onPress={() => void resolve(i.id, { action: "accept" })} />
                          <Button title="Same as…" tone="secondary" onPress={() => setSame(same === i.id ? null : i.id)} />
                          {same === i.id && (
                            <View style={{ gap: space[2] }}>
                              {[...mine].sort((a, b) => Number(b.id === i.possible_same_as) - Number(a.id === i.possible_same_as)).map((o) => (
                                <Button key={o.id} title={`Same as ${o.name}`} tone="secondary" onPress={() => void resolve(i.id, { action: "same", target: o.id })} />
                              ))}
                            </View>
                          )}
                          <Button title="Discard" tone="danger" onPress={() => void resolve(i.id, { action: "discard" })} />
                          <Button title="Use the photo instead" tone="secondary" onPress={() => void patch(i.id, { cutout: "use_crop" })} />
                          <Button title="Cut out again" tone="secondary" onPress={() => void patch(i.id, { cutout: "redo" })} />
                        </View>
                      ))}
                    </Section>
                  )}
                  <Chips options={GROUPS} value={group} onPick={setGroup} />
                  <View style={{ flexDirection: "row", flexWrap: "wrap", justifyContent: "space-between", rowGap: space[3] }}>
                    {shown.map((i) => (
                      <Pressable key={i.id} accessibilityRole="button" accessibilityLabel={`Edit ${i.name}`} onPress={() => setForm({ item: i, changed: {} })} style={{ width: "48%" }}>
                        <Garment id={i.id} name={i.name} full version={`${i.cutout}${redone || ""}`} />
                        {i.status === "out" && <Text style={ty.caption}>In the wash</Text>}
                      </Pressable>
                    ))}
                  </View>
                </>
              )}

              {tab === "Outfits" && (
                <>
                  <TextInput accessibilityLabel="What for" placeholder="What for? (today)" placeholderTextColor={color.text.muted} value={occasion} maxLength={200} onChangeText={setOccasion} style={input} />
                  <Button title="Suggest an outfit" disabled={busy} onPress={() => void suggest()} />
                  {outfit && <OutfitView outfit={outfit} />}
                  <Section title="Suggest an outfit unasked">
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
                  <Text style={ty.muted}>Should you buy something? Ask in Chat with the shop’s link, or send a photo to YETI in a Discord DM.</Text>
                </>
              )}

              {tab === "History" && (
                <>
                  <Chips options={PAST} value={pastTab} onPick={setPastTab} />
                  {pastTab === "outfits" &&
                    past?.outfit_sets.map((s) => (
                      <Section key={s.set_id} title={`${day(s.created_at)} · set ${s.set_id}${s.previous_set_id ? `, after set ${s.previous_set_id}` : ""}`}>
                        <Text style={ty.caption}>{`${s.request} · ${s.source}`}</Text>
                        {s.outfits.map((o) => (
                          <Text key={o.suggestion_id} style={ty.body}>{`${o.worn ? "Worn: " : ""}${o.items.map((i) => i.name).join(", ")}`}</Text>
                        ))}
                      </Section>
                    ))}
                  {pastTab === "verdicts" &&
                    past?.verdicts.map((v) => (
                      <Section key={v.id} title={`${day(v.created_at)}${v.decision ? ` · ${v.decision}` : ""}`}>
                        <Text style={ty.body}>{`${verdictWord(v.first_verdict)}: ${v.product_name}`}</Text>
                        {v.second_opinions.map((o) => (
                          <Text key={o.requested_at} style={ty.body}>{opinionLine(o)}</Text>
                        ))}
                      </Section>
                    ))}
                  {(pastTab === "outfits" ? past?.outfit_sets : past?.verdicts)?.length === 0 && <Text style={ty.muted}>None yet.</Text>}
                </>
              )}
            </>
          )
        )}
      </ScrollView>
    </Screen>
  );
}
