"use client";

import { Plus, Search } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";

import { api } from "@/api/client";
import type { Me } from "@/session";

const KINDS = ["movie", "series", "anime", "music", "book", "comic", "manga"] as const;
const KIND_LABEL: Record<string, string> = { movie: "Film", series: "Series", anime: "Anime", music: "Music", book: "Book", comic: "Comic", manga: "Manga" };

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

// The media routes are typed as free-form objects in the schema, so each shape is checked here
// instead of cast.
const rec = (x: unknown): x is Record<string, unknown> => typeof x === "object" && x !== null;
const isResult = (x: unknown): x is Result => rec(x) && typeof x.ref === "string" && typeof x.display === "string" && typeof x.kind === "string";
const isRow = (x: unknown): x is Row => rec(x) && typeof x.id === "number" && typeof x.title === "string";
const isDownload = (x: unknown): x is Download => rec(x) && typeof x.title === "string" && typeof x.progress === "number";
const isSpace = (x: unknown): x is Space => rec(x) && typeof x.total_bytes === "number" && Array.isArray(x.people) && Array.isArray(x.delete_first);
const items = <T,>(v: unknown, ok: (x: unknown) => x is T): T[] => (Array.isArray(v) ? v.filter(ok) : []);
const detailOf = (e: unknown, fallback: string) => (rec(e) && typeof e.detail === "string" ? e.detail : fallback);

// Core passes Sherpa's status through. One it has no word for here is shown capitalised.
const STATUS: Record<string, string> = { requested: "Requested", downloading: "Downloading", available: "Available", failed: "Failed", deleted: "Removed", pending: "Waiting" };
const statusText = (s: string) => STATUS[s] ?? s.charAt(0).toUpperCase() + s.slice(1);

const gb = (n: number) => `${Math.round(n / 1e9)} GB`;

// Search, request, your requests, what is downloading, and (Arnav only) the disk. Every request
// goes to core as the signed-in person; core tells Sherpa who it is for.
export function Media({ me }: { me: Me }) {
  const [kind, setKind] = useState<(typeof KINDS)[number]>("movie");
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<Result[] | null>(null);
  const [asking, setAsking] = useState<Result | null>(null); // a book waiting for its format
  const [mine, setMine] = useState<Row[]>([]);
  const [downloads, setDownloads] = useState<Download[]>([]);
  const [space, setSpace] = useState<Space | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [demo, setDemo] = useState(false);
  const box = useRef<HTMLInputElement>(null);

  const load = useCallback(async () => {
    try {
      const client = api(me.role);
      const [r, d] = await Promise.all([client.GET("/v1/media/requests"), client.GET("/v1/media/downloads")]);
      if (r.data) {
        setMine(items(r.data.requests, isRow));
        setDemo(Boolean(r.data.fake));
      }
      if (d.data) setDownloads(items(d.data.downloads, isDownload));
      if (me.role === "owner") {
        const s = await client.GET("/v1/media/space");
        if (s.data && isSpace(s.data)) setSpace(s.data);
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
    const { data, error } = await api(me.role).GET("/v1/media/search", { params: { query: { kind, q: query } } });
    if (!data) return setNote(detailOf(error, "That search didn't work."));
    setResults(items(data.results, isResult));
  }

  async function request(r: Result, format?: "ebook" | "audiobook") {
    setNote(null);
    const k = KINDS.find((x) => x === r.kind);
    if (!k) return;
    const { response, error } = await api(me.role).POST("/v1/media/requests", { body: { kind: k, ref: r.ref, query, ...(format ? { format } : {}) } });
    if (!response.ok) return setNote(detailOf(error, "That request didn't work."));
    setAsking(null);
    setNote(`Requested ${r.display}.`);
    void load();
  }

  const pick = (r: Result) => (r.kind === "book" ? setAsking(r) : void request(r));
  const progressOf = (title: string) => downloads.find((d) => d.title === title)?.progress;
  const statusChip = (r: Row) => {
    const p = progressOf(r.title);
    if (r.status === "available") return <span className="chip ok">Available</span>;
    if (p !== undefined) return <span className="chip">Downloading {p}%</span>;
    return <span className="chip">{statusText(r.status)}</span>;
  };
  const poster = (img: string, title: string) => (
    <div className="poster">
      {img && <img src={img} alt={`Poster for ${title}`} onError={(e) => (e.currentTarget.hidden = true)} />}
    </div>
  );

  return (
    <section>
      <div className="page-head">
        <div>
          <h1>Media{demo && <span className="chip">Demo data</span>}</h1>
          <p className="muted">Requests go through Seerr. Everything else is on Jellyfin.</p>
        </div>
        <button className="primary" onClick={() => box.current?.focus()}><Plus size={16} /> Request</button>
      </div>
      <form className="media-search" onSubmit={(e) => void search(e)}>
        <select aria-label="Kind" value={kind} onChange={(e) => setKind(KINDS.find((k) => k === e.target.value) ?? "movie")}>
          {KINDS.map((k) => (
            <option key={k}>{k}</option>
          ))}
        </select>
        <div className="search">
          <Search size={16} />
          <input ref={box} aria-label="Search" placeholder="Search films and shows" value={query} onChange={(e) => setQuery(e.target.value)} />
        </div>
        <button type="submit" disabled={!query.trim()}>Search</button>
      </form>
      {note && <p role="status" className="notice">{note}</p>}

      {results && (
        <section aria-label="Results">
          <h2 className="caption">Results</h2>
          {results.length === 0 && <p className="muted">Nothing found.</p>}
          <div className="posters">
            {results.map((r) => (
              <div key={r.ref} className="card media-card">
                {poster(r.image, r.display)}
                <h3>{r.display}</h3>
                <p className="muted">{KIND_LABEL[r.kind] ?? r.kind}{r.overview ? ` · ${r.overview}` : ""}</p>
                {r.in_library ? (
                  <span className="chip ok">Already requested</span>
                ) : (
                  <button onClick={() => pick(r)} aria-label={`Request ${r.display}`}>Request</button>
                )}
                {asking?.ref === r.ref && (
                  <div role="group" aria-label="Which format?" className="acts">
                    <span>Ebook or audiobook?</span>
                    <button onClick={() => void request(r, "ebook")}>Ebook</button>
                    <button onClick={() => void request(r, "audiobook")}>Audiobook</button>
                  </div>
                )}
              </div>
            ))}
          </div>
        </section>
      )}

      <section aria-label="My requests">
        <h2 className="caption">Requests</h2>
        {mine.length === 0 ? <p className="muted">You haven't requested anything yet.</p> : (
          <div className="posters">
            {mine.map((r) => (
              <div key={r.id} className="card media-card">
                {poster("", r.title)}
                <h3>{r.title}</h3>
                <p className="muted">{KIND_LABEL[r.kind] ?? r.kind}{r.year ? ` · ${r.year}` : ""}</p>
                {statusChip(r)}
              </div>
            ))}
          </div>
        )}
        <p className="caption">A flatmate's request waits for Arnav's approval.</p>
      </section>

      <section aria-label="Downloads">
        <h2 className="caption">Downloads</h2>
        {downloads.length === 0 ? <p className="muted">Nothing is downloading.</p> : (
          <div className="rows">
            {downloads.map((d, i) => (
              <div key={i} className="row">{d.title}: {d.progress}%, about {d.eta} left</div>
            ))}
          </div>
        )}
      </section>

      {me.role === "owner" && space && (
        <section aria-label="Space">
          <h2 className="caption">Space</h2>
          <div className="card">
            <p>Used {gb(space.used_bytes)} of {gb(space.total_bytes)}, {gb(space.free_bytes)} free.</p>
            <ul>
              {space.people.map((p) => (
                <li key={p.requested_by_name}>{p.requested_by_name}: {p.items} items, {gb(p.bytes)}</li>
              ))}
            </ul>
            <h3>Delete first</h3>
            <ul>
              {space.delete_first.filter((r) => !r.is_owner).slice(0, 5).map((r) => (
                <li key={r.id}>{r.title} ({gb(r.size_bytes)})</li>
              ))}
            </ul>
          </div>
        </section>
      )}
    </section>
  );
}
