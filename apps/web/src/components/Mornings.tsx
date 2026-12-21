"use client";

import { useEffect, useState } from "react";

import { api } from "@/api/client";
import type { components } from "@yeti/api-client";
import type { Me } from "@/session";

type Routine = components["schemas"]["RoutineOut"];
const LABELS: Record<string, string> = {
  morning: "Morning brief and leave-by reminders",
  night_checkin: "Night-before check-in (office or home tomorrow)",
  evening_check: "Evening check (was it an office day)",
};

// Each routine is yours. They are off until you turn them on, apart from Arnav's.
export function Mornings({ me }: { me: Me }) {
  const [rows, setRows] = useState<Routine[]>([]);
  const [note, setNote] = useState<string | null>(null);

  useEffect(() => {
    void api(me.role)
      .GET("/v1/routines")
      .then(({ data }) => (data ? setRows(data) : setNote("Something went wrong on the server. Please try again.")));
  }, [me.role]);

  async function toggle(r: Routine) {
    const { data } = await api(me.role).PATCH("/v1/routines/{name}", { params: { path: { name: r.name } }, body: { enabled: !r.enabled } });
    if (!data) return setNote("That didn't save. Please try again.");
    setRows((all) => all.map((x) => (x.name === r.name ? data : x)));
    setNote(null);
  }

  return (
    <div className="card settings">
      <h2>Mornings</h2>
      {note && <p role="alert">{note}</p>}
      <ul>
        {rows.map((r) => (
          <li key={r.name}>
            <label>
              <input type="checkbox" checked={r.enabled} onChange={() => void toggle(r)} /> {LABELS[r.name] ?? r.name.charAt(0).toUpperCase() + r.name.slice(1).replace(/_/g, " ")}
            </label>
          </li>
        ))}
      </ul>
    </div>
  );
}
