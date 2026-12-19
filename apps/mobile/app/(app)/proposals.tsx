import { useRouter } from "expo-router";
import { useCallback, useEffect, useState } from "react";
import {
  ActivityIndicator,
  RefreshControl,
  ScrollView,
  Text,
  View,
} from "react-native";
import { Check, ChevronLeft, Sparkles, X } from "lucide-react-native";

import { useSession } from "../../src/session";
import { color, radius, space, ty } from "../../src/theme";
import { Button, IconButton, Screen } from "../../src/ui";

type Proposal = {
  id: string;
  title?: string;
  target_path?: string;
  summary?: string;
  reason?: string;
  description?: string;
  diff?: string | null;
  source?: string | null;
  status?: string;
};

export default function Proposals() {
  const { api, me } = useSession();
  const router = useRouter();
  const [proposals, setProposals] = useState<Proposal[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [note, setNote] = useState<string | null>(null);

  const isOwner = me?.role === "owner";

  const load = useCallback(async () => {
    try {
      const res = await api.GET("/v1/proposals");
      if (res.data) {
        setProposals(res.data as unknown as Proposal[]);
      }
    } catch {
      setNote("I can't reach YETI right now. Is core running?");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [api]);

  useEffect(() => {
    if (isOwner) {
      void load();
    } else {
      setLoading(false);
    }
  }, [isOwner, load]);

  const onRefresh = () => {
    setRefreshing(true);
    void load();
  };

  const decide = async (id: string, decision: "approve" | "reject") => {
    try {
      await api.POST("/v1/proposals/{proposal_id}/decision", {
        params: { path: { proposal_id: id } },
        body: { decision },
      });
      void load();
    } catch {
      setNote("Could not record decision.");
    }
  };

  if (!isOwner) {
    return (
      <Screen>
        <View style={{ flexDirection: "row", alignItems: "center", paddingHorizontal: space[2], paddingTop: space[2] }}>
          <IconButton icon={ChevronLeft} label="Back to More" onPress={() => router.back()} />
          <Text style={[ty.h3, { flex: 1, textAlign: "center", marginRight: 44 }]} accessibilityRole="header">Proposals</Text>
        </View>
        <View style={{ padding: space[5], gap: space[3], alignItems: "center" }}>
          <Text style={ty.body}>Only the house owner can review proposals.</Text>
        </View>
      </Screen>
    );
  }

  const openProposals = proposals.filter((p) => p.status === "open" || p.status === "pending" || !p.status);

  return (
    <Screen>
      <View style={{ flexDirection: "row", alignItems: "center", paddingHorizontal: space[2], paddingTop: space[2] }}>
        <IconButton icon={ChevronLeft} label="Back to More" onPress={() => router.back()} />
        <Text style={[ty.h3, { flex: 1, textAlign: "center", marginRight: 44 }]} accessibilityRole="header">
          Proposals
        </Text>
      </View>

      <ScrollView
        contentContainerStyle={{ padding: space[5], gap: space[4] }}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={color.accent.primary} />}
      >
        <View style={{ gap: space[1] }}>
          <Text style={ty.h1} accessibilityRole="header">Proposals</Text>
          <Text style={ty.muted}>Nothing changes until you approve.</Text>
        </View>

        {note && <Text accessibilityRole="alert" style={ty.small}>{note}</Text>}

        {loading && proposals.length === 0 ? (
          <View style={{ paddingVertical: space[8], alignItems: "center" }}>
            <ActivityIndicator size="large" color={color.accent.primary} />
          </View>
        ) : openProposals.length === 0 ? (
          <Text style={[ty.muted, { textAlign: "center", paddingVertical: space[6] }]}>No open proposals right now.</Text>
        ) : (
          <View style={{ gap: space[3] }}>
            {openProposals.map((p) => {
              const title = p.title || p.target_path || "Proposal";
              const desc = p.summary || p.reason || p.description || "";
              return (
                <View
                  key={p.id}
                  style={{
                    backgroundColor: color.surface.card,
                    borderRadius: radius.card,
                    borderWidth: 1,
                    borderColor: color.border.subtle,
                    padding: space[4],
                    gap: space[3],
                  }}
                >
                  <View style={{ flexDirection: "row", alignItems: "center", gap: space[2] }}>
                    <Sparkles size={18} color={color.accent.text} strokeWidth={1.75} />
                    <Text style={ty.h3}>{title}</Text>
                  </View>

                  {desc ? <Text style={ty.body}>{desc}</Text> : null}

                  {p.diff && (
                    <View style={{ backgroundColor: color.bg.raised, padding: space[3], borderRadius: radius.sm }}>
                      <Text style={[ty.code, { color: color.text.secondary }]}>{p.diff}</Text>
                    </View>
                  )}

                  {p.source && <Text style={ty.caption}>Source: {p.source}</Text>}

                  <View style={{ flexDirection: "row", gap: space[2], marginTop: space[1] }}>
                    <Button
                      title="Approve"
                      accessibilityLabel={`Approve proposal ${title}`}
                      tone="primary"
                      style={{ flex: 1 }}
                      onPress={() => void decide(p.id, "approve")}
                    />
                    <Button
                      title="Reject"
                      accessibilityLabel={`Reject proposal ${title}`}
                      tone="secondary"
                      style={{ flex: 1 }}
                      onPress={() => void decide(p.id, "reject")}
                    />
                  </View>
                </View>
              );
            })}
          </View>
        )}
      </ScrollView>
    </Screen>
  );
}
