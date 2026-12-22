import { useRouter } from "expo-router";
import { useState } from "react";
import { Text, View } from "react-native";
import { clockTime, type RoutineCard } from "@yeti/api-client";

import { decide, Settled } from "./approvals";
import { useSession } from "./session";
import { color, radius, space, ty } from "./theme";
import { Button } from "./ui";

/** A routine asked for in Chat. It shows the approval's own words; Save signs that approval. */
export function RoutineCardView({ card }: { card: RoutineCard }) {
  const { api } = useSession();
  const router = useRouter();
  const [note, setNote] = useState<string | null>(null);
  const [over, setOver] = useState(false);
  const lapsed = Date.parse(card.expires_at) <= Date.now();
  const [busy, setBusy] = useState(false);

  async function save() {
    setBusy(true);
    try {
      setNote((await decide(api, "approval", card.approval_id, "approve")) || "Saved.");
      setOver(true);
    } catch (e) {
      if (e instanceof Settled) {
        setOver(true);
        setNote(e.message);
      } else setNote("Not saved yet. It is waiting in Approvals for 10 minutes: approve it there.");
    }
    setBusy(false);
  }

  const edit = () =>
    router.navigate({
      pathname: "/routine",
      params: { asked: JSON.stringify({ id: card.routine_id, unsaved: true, definition: card.definition }), t: card.approval_id },
    });

  return (
    <View style={{ gap: space[2], borderWidth: 1, borderColor: color.border.strong, borderRadius: radius.card, padding: space[3] }}>
      <Text style={ty.body}>{card.summary}</Text>
      {!card.mine && <Text style={ty.muted}>Waiting for {card.approver} in Approvals until {clockTime(card.expires_at)}.</Text>}
      {note && <Text accessibilityRole="alert" style={ty.muted}>{note}</Text>}
      {!over && lapsed && <Text style={ty.muted}>This has expired. Ask again, or edit it.</Text>}
      {!over && !lapsed && card.mine && <Button title="Save" disabled={busy} onPress={() => void save()} />}
      {!over && <Button title="Edit" tone="secondary" onPress={edit} />}
    </View>
  );
}
