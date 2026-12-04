"use client";

import { useCallback, useEffect, useState } from "react";

import { CORE_URL } from "@/api/client";
import type { Me } from "@/session";

const KINDS = ["movie", "series", "anime", "music", "book", "comic", "manga"] as const;

interface Result {
  kind: string;
  ref: string;
  title: string;
  year: number | null;
  overview: string;
  image: string;
  in_library: boolean;
  display: string;
}
interface Row {
  id: number;
  kind: string;
  title: string;
  year: number | null;
  status: string;
}
interface Download {
  app: string;
  title: string;
  progress: number;
  eta: string;
}
interface Space {
  total_bytes: number;
  used_bytes: number;
  free_bytes: number;
  people: { requested_by_name: string; items: number; bytes: number }[];
  delete_first: (Row & { is_owner: boolean; size_bytes: number })[];
}

const gb = (n: number) => `${Math.round(n / 1e9)} GB`;

// Search, request, your requests, what is downloading, and (Arnav only) the disk. Every request
// goes to core as the signed-in person; core tells Sherpa who it is for.
export function Media({ me }: { me: Me }) {
  const headers = { "X-Dev-User": me.role };
  const [kind, setKind] = useState<string>("movie");
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<Result[] | null>(null);
  const [asking, setAsking] = useState<Result | null>(null); // a book waiting for its format
  const [mine, setMine] = useState<Row[]>([]);
  const [downloads, setDownloads] = useState<Download[]>([]);
  const [space, setSpace] = useState<Space | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [demo, setDemo] = useState(false);

  const load = useCallback(async () => {
    try {
      const [r, d] = await Promise.all([
        fetch(`${CORE_URL}/v1/media/requests`, { headers: { "X-Dev-User": me.role } }),
        fetch(`${CORE_URL}/v1/media/downloads`, { headers: { "X-Dev-User": me.role } }),
      ]);
      if (r.ok) {
        const body = await r.json();
        setMine(body.requests);
        setDemo(Boolean(body.fake));
      }
      if (d.ok) setDownloads((await d.json()).downloads);
      if (me.role === "owner") {
        const s = await fetch(`${CORE_URL}/v1/media/space`, { headers: { "X-Dev-User": me.role } });
        if (s.ok) setSpace(await s.json());
      }
    } catch {
      setNote("I can't reach Sherpa right now.");
    }
  }, [me.role]);

  useEffect(() => {
    void load();
    const again = () => void load();
    window.addEventListener("yeti:media", again);
    return () => window.removeEventListener("yeti:media", again);
  }, [load]);

  async function search(e: React.FormEvent) {
    e.preventDefault();
    setNote(null);
    setAsking(null);
    const res = await fetch(`${CORE_URL}/v1/media/search?${new URLSearchParams({ kind, q: query })}`, { headers });
    if (!res.ok) return setNote((await res.json()).detail ?? "That search didn't work.");
    setResults((await res.json()).results);
  }

  async function request(r: Result, format?: string) {
    setNote(null);
    const res = await fetch(`${CORE_URL}/v1/media/requests`, {
      method: "POST",
      headers: { ...headers, "Content-Type": "application/json" },
      body: JSON.stringify({ kind: r.kind, ref: r.ref, query, ...(format ? { format } : {}) }),
    });
    const body = await res.json();
    if (!res.ok) return setNote(body.detail ?? "That request didn't work.");
    setAsking(null);
    setNote(`Requested ${r.display}.`);
    void load();
  }

  const pick = (r: Result) => (r.kind === "book" ? setAsking(r) : void request(r));

  return (
    <main>
      <h2>Media {demo && <span className="muted">(demo data)</span>}</h2>
      <form onSubmit={(e) => void search(e)}>
        <label>
          Kind
          <select value={kind} onChange={(e) => setKind(e.target.value)}>
            {KINDS.map((k) => (
              <option key={k}>{k}</option>
            ))}
          </select>
        </label>{" "}
        <label>
          Search
          <input value={query} onChange={(e) => setQuery(e.target.value)} />
        </label>{" "}
        <button type="submit" disabled={!query.trim()}>Search</button>
      </form>
      {note && <p role="status">{note}</p>}

      {results && (
        <section aria-label="Results">
          {results.length === 0 && <p>Nothing found.</p>}
          <ul>
            {results.map((r) => (
              <li key={r.ref}>
                {r.image && <img src={r.image} alt={`Poster for ${r.display}`} width={60} onError={(e) => (e.currentTarget.hidden = true)} />}{" "}
                <strong>{r.display}</strong> <span className="muted">{r.overview}</span>{" "}
                {r.in_library ? (
                  <span>Already requested</span>
                ) : (
                  <button onClick={() => pick(r)} aria-label={`Request ${r.display}`}>Request</button>
                )}
                {asking?.ref === r.ref && (
                  <span role="group" aria-label="Which format?">
                    {" "}Ebook or audiobook?{" "}
                    <button onClick={() => void request(r, "ebook")}>Ebook</button>
                    <button onClick={() => void request(r, "audiobook")}>Audiobook</button>
                  </span>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      <section aria-label="My requests">
        <h3>My requests</h3>
        {mine.length === 0 ? <p>You haven't requested anything yet.</p> : (
          <ul>
            {mine.map((r) => (
              <li key={r.id}>{r.title} {r.year ? `(${r.year})` : ""}: {r.status}</li>
            ))}
          </ul>
        )}
      </section>

      <section aria-label="Downloads">
        <h3>Downloads</h3>
        {downloads.length === 0 ? <p>Nothing is downloading.</p> : (
          <ul>
            {downloads.map((d, i) => (
              <li key={i}>{d.title}: {d.progress}%, about {d.eta} left</li>
            ))}
          </ul>
        )}
      </section>

      {me.role === "owner" && space && (
        <section aria-label="Space">
          <h3>Space</h3>
          <p>Used {gb(space.used_bytes)} of {gb(space.total_bytes)}, {gb(space.free_bytes)} free.</p>
          <ul>
            {space.people.map((p) => (
              <li key={p.requested_by_name}>{p.requested_by_name}: {p.items} items, {gb(p.bytes)}</li>
            ))}
          </ul>
          <h4>Delete first</h4>
          <ul>
            {space.delete_first.filter((r) => !r.is_owner).slice(0, 5).map((r) => (
              <li key={r.id}>{r.title} ({gb(r.size_bytes)})</li>
            ))}
          </ul>
        </section>
      )}
    </main>
  );
}
