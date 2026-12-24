import { useFocusEffect } from "expo-router";
import { useCallback, useEffect, useState } from "react";
import { Image, Pressable, Share, Text, TextInput, View } from "react-native";
import type { components } from "@yeti/api-client";

import { useSession } from "./session";
import { color, radius, space, ty } from "./theme";
import { Button } from "./ui";

type Invite = components["schemas"]["InviteOut"];
type Link = components["schemas"]["InviteLink"];
type Role = components["schemas"]["InviteIn"]["role"];
const ROLES: [Role, string][] = [["partner", "Partner"], ["flatmate", "Flatmate"], ["guest", "Guest"]];
export const GRANTS = [["shared_calendar", "Calendar"], ["shared_lists", "Lists"], ["shared_notes", "Notes"], ["house_routines", "Routines"], ["house_devices", "Devices"]] as const;
type Grant = (typeof GRANTS)[number][0];
const OFFLINE = "I can't reach YETI right now.";
const card = { gap: space[3], backgroundColor: color.surface.card, borderRadius: radius.card, padding: space[4] };

function Chip({ label, a11y = label, on, press }: { label: string; a11y?: string; on: boolean; press: () => void }) {
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={a11y} accessibilityState={{ selected: on }} onPress={press} style={{ minHeight: 44, justifyContent: "center", paddingHorizontal: space[4], borderRadius: radius.full, backgroundColor: on ? color.accent.primary : color.bg.raised }}>
      <Text style={[ty.small, { color: on ? color.text.onAccent : color.text.primary }]}>{label}</Text>
    </Pressable>
  );
}

/** Add someone, and the invites not used yet. Arnav only: the People screen mounts it for him. */
export function Invites({ refresh }: { refresh: number }) {
  const { api } = useSession();
  const [invites, setInvites] = useState<Invite[]>([]);
  const [links, setLinks] = useState<Record<string, Link>>({});
  const [name, setName] = useState("");
  const [role, setRole] = useState<Role>("flatmate");
  const [grants, setGrants] = useState<Grant[]>([]);
  const [note, setNote] = useState<string | null>(null);
  const [asking, setAsking] = useState(false);

  const load = useCallback(async () => {
    try {
      const { data } = await api.GET("/v1/people/invites");
      if (data) setInvites(data);
    } catch {
      setNote(OFFLINE);
    }
  }, [api]);
  useEffect(() => void load(), [load, refresh]);
  // approving happens on another tab, and this screen stays mounted
  useFocusEffect(useCallback(() => void load(), [load]));

  async function guard(run: () => Promise<void>) {
    setNote(null);
    try {
      await run();
    } catch {
      setNote(OFFLINE);
    }
  }

  const add = () =>
    guard(async () => {
      setAsking(true); // a second tap would ask for a second invite
      const { data } = await api.POST("/v1/people/invites", { body: { display_name: name.trim(), role, grants } });
      if (!data) return setNote("Could not ask for that invite.");
      setNote(`Approve it in Approvals. Then show ${name.trim()}'s link here.`);
      setName("");
      setGrants([]);
    }).finally(() => setAsking(false));

  const show = (i: Invite) =>
    guard(async () => {
      const { data } = await api.POST("/v1/people/invites/{invite_id}/link", { params: { path: { invite_id: i.id } } });
      if (data) return setLinks((l) => ({ ...l, [i.id]: data }));
      setNote("That invite is closed.");
      await load();
    });

  const cancel = (i: Invite) =>
    guard(async () => {
      const { data } = await api.DELETE("/v1/people/invites/{invite_id}", { params: { path: { invite_id: i.id } } });
      setNote(data ? "Approve the cancel in Approvals." : "That invite is closed.");
    });

  return (
    <View style={{ gap: space[3] }}>
      <View style={card}>
        <Text style={ty.h3} accessibilityRole="header">Add someone</Text>
        <TextInput accessibilityLabel="Name" placeholder="Name" placeholderTextColor={color.text.muted} value={name} onChangeText={setName} maxLength={80} style={[ty.body, { minHeight: 44, borderRadius: radius.button, backgroundColor: color.bg.raised, paddingHorizontal: space[4] }]} />
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space[2] }}>
          {ROLES.map(([value, label]) => <Chip key={value} label={label} on={role === value} press={() => setRole(value)} />)}
        </View>
        <Text style={ty.caption}>CAN APPROVE</Text>
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space[2] }}>
          {GRANTS.map(([value, label]) => <Chip key={value} label={label} a11y={`Can approve ${label}`} on={grants.includes(value)} press={() => setGrants((all) => (all.includes(value) ? all.filter((g) => g !== value) : [...all, value]))} />)}
        </View>
        <Button title="Create invite" disabled={asking || !name.trim()} onPress={() => void add()} />
        <Text style={ty.caption}>One use, 24 hours. You approve it on this phone first.</Text>
      </View>
      {note && <Text accessibilityRole="alert" style={ty.small}>{note}</Text>}
      {invites.map((i) => (
        <View key={i.id} style={card}>
          <Text style={ty.bodyMedium}>{i.display_name}</Text>
          <Text style={ty.caption}>{`Invited as ${i.role} · ends in ${Math.max(0, Math.floor((Date.parse(i.expires_at) - Date.now()) / 3600_000))} h`}</Text>
          {links[i.id] && (
            <View style={{ gap: space[2], alignItems: "center" }}>
              <Image accessibilityRole="image" accessibilityLabel={`QR code for ${i.display_name}'s invite`} source={{ uri: links[i.id].qr }} style={{ width: 220, height: 220, borderRadius: radius.button }} />
              <Text style={ty.code} selectable>{links[i.id].url}</Text>
              <Button title="Share link" onPress={() => void Share.share({ message: links[i.id].url })} />
              <Text style={ty.caption}>Works once. Showing it again makes a new link and the old one stops.</Text>
            </View>
          )}
          <Button title="Show link" accessibilityLabel={`Show ${i.display_name}'s link`} tone="secondary" onPress={() => void show(i)} />
          <Button title="Cancel invite" accessibilityLabel={`Cancel ${i.display_name}'s invite`} tone="danger" onPress={() => void cancel(i)} />
        </View>
      ))}
    </View>
  );
}
