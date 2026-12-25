"use client";

import { useState } from "react";

import { approveRoutine } from "@/approveRoutine";
import { clockTime, type Draft, type RoutineCard as Card } from "@yeti/api-client";

/** A routine asked for in Chat. It shows the approval's own words; Save signs that approval. */
export function RoutineCard({ role, card, onEdit }: { role: string; card: Card; onEdit: (d: Draft) => void }) {
  const [note, setNote] = useState<string | null>(null);
  const [over, setOver] = useState(false);
  const lapsed = Date.parse(card.expires_at) <= Date.now();
  const [busy, setBusy] = useState(false);

  async function save() {
    setBusy(true);
    const done = await approveRoutine(role, card.approval_id);
    setOver(done.over);
    setNote(done.note);
    setBusy(false);
  }

  return (
    <article className="card pending" aria-label="Routine">
      <p>{card.summary}</p>
      {!card.mine && <p className="muted">Waiting for {card.approver} in Approvals until {clockTime(card.expires_at)}.</p>}
      {note && <p role="status" className="muted">{note}</p>}
      {!over && lapsed && <p className="muted">This has expired. Ask again, or edit it.</p>}
      {!over && (
        <div className="acts">
          {card.mine && !lapsed && <button type="button" className="primary" disabled={busy} onClick={() => void save()}>Save</button>}
          <button type="button" onClick={() => onEdit({ id: card.routine_id, unsaved: true, definition: card.definition })}>Edit</button>
        </div>
      )}
    </article>
  );
}
