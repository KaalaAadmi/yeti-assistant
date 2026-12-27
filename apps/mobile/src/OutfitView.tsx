import { useEffect, useRef, useState } from "react";
import { Image, Text, View } from "react-native";
import type { components, VerdictCard } from "@yeti/api-client";

import { API_URL } from "./config";
import { Shut, useAway } from "./Away";
import { useSession } from "./session";
import { color, radius, space, ty } from "./theme";
import { Button } from "./ui";

/** Core's own plain reason; a list of validation errors is not one. */
export function why(error: unknown, otherwise = "That didn't work."): string {
  const detail = (error as { detail?: unknown } | undefined)?.detail;
  return typeof detail === "string" ? detail : otherwise;
}

export type OutfitData = components["schemas"]["OutfitSet"];
type Opinion = components["schemas"]["Opinion"];

const OFFLINE = "I can't reach YETI right now.";
const CARD = { alignSelf: "stretch", backgroundColor: color.surface.card, borderRadius: radius.card, borderWidth: 1, borderColor: color.border.subtle, padding: space[4], gap: space[3] } as const;

/** A wardrobe picture: core serves it only to its owner, so the request carries the sign-in. */
function useSource(path: string) {
  const { imageHeaders } = useSession();
  const [headers, setHeaders] = useState<Record<string, string> | null>(null);
  useEffect(() => {
    let live = true;
    void imageHeaders().then((h) => live && setHeaders(h));
    return () => {
      live = false;
    };
  }, [imageHeaders, path]);
  return headers ? { uri: `${API_URL}/v1/wardrobe/${path}`, headers } : undefined;
}

/** An item's cut-out. `version` fetches it again after a new one is made. */
export function Garment({ id, name, full = false, version = "" }: { id: string; name: string; full?: boolean; version?: string }) {
  const source = useSource(`items/${encodeURIComponent(id)}/photo${version ? `?v=${encodeURIComponent(version)}` : ""}`);
  return (
    <View style={{ width: full ? "100%" : "48%", gap: space[1] }}>
      <Image accessibilityRole="image" accessibilityLabel={name} source={source} resizeMode="contain" style={{ width: "100%", aspectRatio: 1, borderRadius: radius.card, backgroundColor: color.surface.elevated }} />
      <Text style={ty.caption}>{name}</Text>
    </View>
  );
}

function Collage({ file, names }: { file: string; names: string }) {
  const source = useSource(`collages/${encodeURIComponent(file)}`);
  return <Image accessibilityRole="image" accessibilityLabel={`Collage: ${names}`} source={source} resizeMode="contain" style={{ width: "100%", aspectRatio: 1080 / 1350, borderRadius: radius.card, backgroundColor: color.surface.elevated }} />;
}

/** One at a time: a second tap before the redraw must not send twice. */
function useOnce() {
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const running = useRef(false);
  async function once(run: () => Promise<void>) {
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
  return { busy, note, setNote, once };
}

/** A set of outfits: on the Wardrobe screen, on Today and under a chat reply. */
export function OutfitView({ outfit }: { outfit: OutfitData }) {
  const { api } = useSession();
  // "Another set" shows the new one in place, until the server sends a different set
  const [moved, setMoved] = useState<{ from: number; set: OutfitData } | null>(null);
  const shown = moved?.from === outfit.set_id ? moved.set : outfit;
  const away = useAway(); // the outfit reads from anywhere; acting on it is Tailscale only
  const { busy, note, setNote, once } = useOnce();
  const [worn, setWorn] = useState<number[]>([]);
  const [spent, setSpent] = useState<number | null>(null); // the set with nothing after it

  const wore = (suggestion_id: number) =>
    once(async () => {
      const { response } = await api.POST("/v1/wardrobe/worn", { body: { suggestion_id } });
      setNote(response.ok ? "Noted." : "That didn't save.");
      if (response.ok) setWorn((w) => [...w, suggestion_id]);
    });

  const another = () =>
    once(async () => {
      const { data } = await api.POST("/v1/wardrobe/outfits/{set_id}/another", { params: { path: { set_id: shown.set_id } } });
      if (!data) setNote("I couldn't get another set.");
      else if (data.outfits.length) setMoved({ from: outfit.set_id, set: data });
      else {
        setSpent(shown.set_id);
        setNote(data.text);
      }
    });

  return (
    <View accessibilityLabel="Outfit" style={CARD}>
      <Text style={ty.h3}>{shown.title}</Text>
      {shown.outfits.length === 0 && <Text style={ty.body}>{shown.text}</Text>}
      {shown.outfits.map((o) => {
        const names = o.items.map((i) => i.name).join(", ");
        return (
          <View key={o.suggestion_id} style={{ gap: space[2] }}>
            {o.collage ? (
              <Collage file={o.collage} names={names} />
            ) : (
              <View style={{ flexDirection: "row", flexWrap: "wrap", justifyContent: "space-between", rowGap: space[3] }}>
                {o.items.map((i) => (
                  <Garment key={i.id} id={i.id} name={i.name} />
                ))}
              </View>
            )}
            <Text style={ty.body}>{`${o.rank}. ${names}`}</Text>
            {o.why ? <Text style={ty.muted}>{o.why}</Text> : null}
            {!away && <Button title={worn.includes(o.suggestion_id) ? "Worn" : "Wore this"} disabled={busy || worn.includes(o.suggestion_id)} onPress={() => void wore(o.suggestion_id)} />}
          </View>
        );
      })}
      {shown.demo && <Text style={ty.caption}>(demo data)</Text>}
      {note && <Text accessibilityRole="alert" style={ty.small}>{note}</Text>}
      {away && <Shut />}
      {!away && shown.outfits.length > 0 && spent !== shown.set_id && <Button title="Another set" tone="secondary" disabled={busy} onPress={() => void another()} />}
    </View>
  );
}

export const verdictWord = (v: string) => (v === "buy" ? "Buy" : v === "skip" ? "Skip" : v);

export const opinionLine = (o: Opinion) => `Second opinion: ${verdictWord(o.verdict)}, ${o.agree ? "agrees" : "disagrees"}. ${o.reason ?? ""}`;

/** The local verdict, with Bought, Skipped and the second opinion, which only this tap asks for. */
export function VerdictView({ check }: { check: VerdictCard }) {
  const { api } = useSession();
  const away = useAway();
  const [opinion, setOpinion] = useState<Opinion | null>(null);
  const [decided, setDecided] = useState<string | null>(null);
  const { busy, note, setNote, once } = useOnce();
  const path = { check_id: check.id };

  const ask = () =>
    once(async () => {
      const { data, error } = await api.POST("/v1/wardrobe/buy-checks/{check_id}/second-opinion", { params: { path } });
      if (data) setOpinion(data);
      else setNote(why(error, "I couldn't get a second opinion."));
    });

  const decide = (decision: "bought" | "skipped") =>
    once(async () => {
      const { response } = await api.POST("/v1/wardrobe/buy-checks/{check_id}/decision", { params: { path }, body: { decision } });
      if (response.ok) setDecided(decision);
      else setNote("That didn't save.");
    });

  return (
    <View accessibilityLabel="Verdict" style={CARD}>
      <Text style={ty.h3}>{check.name}</Text>
      <Text style={ty.body}>{`${verdictWord(check.verdict)}. ${check.reason}`}</Text>
      {opinion && <Text style={ty.body}>{opinionLine(opinion)}</Text>}
      {check.demo && <Text style={ty.caption}>(demo data)</Text>}
      {note && <Text accessibilityRole="alert" style={ty.small}>{note}</Text>}
      {away ? (
        <Shut />
      ) : decided ? (
        <Text style={ty.muted}>{`Noted: ${decided}.`}</Text>
      ) : (
        <>
          <Button title="Bought" tone="secondary" disabled={busy} onPress={() => void decide("bought")} />
          <Button title="Skipped" tone="secondary" disabled={busy} onPress={() => void decide("skipped")} />
        </>
      )}
      {!away && !opinion && (
        <>
          <Button title="Second opinion" disabled={busy} onPress={() => void ask()} />
          <Text style={ty.caption}>Sends your profile and these photos to a cloud model.</Text>
        </>
      )}
    </View>
  );
}
