import React, { useEffect, useRef, useState } from "react";
import { request } from "./manager_api";
import { useManagerStrings } from "./manager_strings";

// A bundle can have two parts, each with its own installer lane: PDFs, which
// are indexed together, and whole Kiwix libraries. They share an ID.
type Pack = { pack_id: string; title: string; release_id: string; document_count: number; bytes: number };
type Installed = { pack_id: string; title: string; document_count: number; offered: boolean; update_available: boolean };
type Job = { id?: string; phase: string; reason?: string; error?: string; download_bytes?: number; received_bytes?: number };
type Lane = { configured: boolean; blocked_reason?: string; has_more?: boolean; job?: Job; free_bytes?: number;
  publication_sha256?: string; rollback_available?: boolean };
type Packs = Lane & { packs: Pack[]; installed?: Installed[]; received_bytes?: number; current?: string; checked_at?: number };
type LibraryFile = { id: string; title: string; edition: string; bytes: number; licence: string; licence_url: string;
  attribution: string; source_url: string };
type FileBundle = { id: string; title: string; state: string; file_count: number; bytes: number; files: LibraryFile[] };
type Files = Lane & { bundles: FileBundle[] };
type Detail = { pack_id: string; page: number; has_more: boolean; documents: {
  id: string; title: string; authors: string; publisher: string; licence: string; licence_url: string;
  source_url: string; rights_notes: string; review: { subject: { scope: string } };
}[] };
type Row = { id: string; title: string; state: string; pack?: Pack; installed?: Installed; files?: FileBundle };

const API = "/api/oasis/packs/";
const finished = new Set(["active", "failed", "rolled_back", "recovery_required"]);
const isBusy = (lane?: Lane) => !!lane?.job && !finished.has(lane.job.phase);
const bytes = (value = 0) => value >= 1024 ** 3 ? `${(value / 1024 ** 3).toFixed(1)} GB` : `${(value / 1024 ** 2).toFixed(1)} MB`;
const MAX_PAGES = 8;

/** A box has at most 32 bundles, so every bounded page is read and joined here. */
async function readAll(lane: string, list: "packs" | "bundles") {
  const first = await request(`${API}?${lane}page=1`);
  let more = first.has_more;
  for (let page = 2; more && page <= MAX_PAGES; page++) {
    const next = await request(`${API}?${lane}page=${page}`);
    first[list] = [...first[list], ...next[list]]; more = next.has_more;
  }
  return first;
}

function rowsOf(packs?: Packs, files?: Files): Row[] {
  const rows = new Map<string, Row>();
  const row = (id: string, title: string) => {
    if (!rows.has(id)) rows.set(id, {id, title, state: "available"});
    return rows.get(id)!;
  };
  packs?.packs?.forEach(pack => { row(pack.pack_id, pack.title).pack = pack; });
  packs?.installed?.forEach(item => { row(item.pack_id, item.title).installed = item; });
  files?.bundles?.forEach(item => { row(item.id, item.title).files = item; });
  rows.forEach(item => {
    const states: string[] = [];
    if (item.installed) states.push(!item.installed.offered ? "withdrawn" : item.installed.update_available ? "update" : "installed");
    else if (item.pack) states.push("available");
    if (item.files) states.push(item.files.state);
    item.state = states.includes("withdrawn") ? "withdrawn" : states.includes("update") ? "update"
      : states.every(state => state === states[0]) ? states[0] : "partly";
  });
  return Array.from(rows.values());
}

export default function PackInstallation() {
  const s = useManagerStrings();
  const [open, setOpen] = useState(false), [working, setWorking] = useState(false), [accepted, setAccepted] = useState(false);
  const [packs, setPacks] = useState<Packs>(), [files, setFiles] = useState<Files>(), [detail, setDetail] = useState<Detail>();
  const [selected, setSelected] = useState<Set<string>>(new Set()), [error, setError] = useState("");
  // Kept apart so that polling does not wipe the message about a failed action.
  const [loadError, setLoadError] = useState("");
  const [removing, setRemoving] = useState(""), [reviewing, setReviewing] = useState("");
  // The Kiwix step that follows once the PDFs are in place.
  const [next, setNext] = useState<object | null>(null);
  const sequence = useRef(0), detailSequence = useRef(0), mounted = useRef(true);
  const known = useRef({packs: false, files: false});
  const busy = isBusy(packs) || isBusy(files) || !!next;
  useEffect(() => () => { mounted.current = false; sequence.current++; detailSequence.current++; }, []);

  const reasons: Record<string, string> = { access_refused: s("packs_reason_access_refused"), nothing_published: s("packs_reason_nothing_published"),
    unreachable: s("packs_reason_unreachable"), untrusted: s("packs_reason_untrusted"), catalogue_changed: s("packs_reason_catalogue_changed"),
    library_changed: s("packs_reason_catalogue_changed"), no_longer_offered: s("packs_reason_no_longer_offered"), busy: s("packs_reason_busy"),
    recovery_required: s("packs_recovery"), no_space: s("packs_reason_no_space"), too_large: s("packs_reason_too_large"),
    download: s("packs_reason_download"), indexing: s("packs_reason_indexing"), readers: s("packs_reason_readers") };
  const explain = (failure: any) => {
    const text = String(failure?.message || failure), code = /^pack:(\w+)$/.exec(text);
    return code ? reasons[code[1]] || s("packs_reason_other") : text;
  };

  async function load() {
    const id = ++sequence.current;
    // Each lane answers for itself: one being unavailable must not hide the other.
    const [first, second] = await Promise.all([readAll("", "packs").catch(failure => failure),
      readAll("lane=files&", "bundles").catch(failure => failure)]);
    if (!mounted.current || id !== sequence.current) return;
    // A failed read keeps what was last seen, so a running job is still
    // followed. A lane that never answered is simply not there.
    let problem = "";
    if (second?.configured && second.bundles) { known.current.files = true; setFiles(second); }
    else if (known.current.files) problem = second?.blocked_reason || explain(second);
    if (first?.configured && first.packs) { known.current.packs = true; setPacks(first); }
    else if (known.current.packs || !first?.packs) problem = first?.blocked_reason || explain(first);
    else setPacks(first);
    setLoadError(problem);
  }
  useEffect(() => {
    if (!open) return;
    load();
    if (!busy) return;
    const timer = window.setInterval(() => load(), 5000);
    return () => window.clearInterval(timer);
  }, [open, busy]);

  async function send(command: object) {
    setWorking(true); setError(""); sequence.current++;
    let failed = "";
    try { await request(API, "POST", command); }
    catch (failure) { failed = explain(failure); }
    if (!mounted.current) return false;
    // An unknown outcome is read back, never sent again.
    await load();
    if (!mounted.current) return false;
    if (failed) setError(failed);
    setWorking(false);
    return !failed;
  }
  async function refresh() {
    setWorking(true); setError(""); sequence.current++;
    const results = await Promise.all([{action: "refresh"}, ...(files ? [{action: "files-refresh"}] : [])]
      .map(command => request(API, "POST", command).then(() => null, failure => failure)));
    if (!mounted.current) return;
    await load();
    if (!mounted.current) return;
    setSelected(new Set()); setAccepted(false); setRemoving(""); setReviewing(""); setDetail(undefined); detailSequence.current++;
    const failures = results.filter(Boolean);
    // A release may hold only one kind of file, so one empty lane is normal.
    const real = failures.filter(failure => !/nothing_published$/.test(String(failure.message)));
    if (real.length || failures.length === results.length) setError(explain(real[0] || failures[0]));
    setWorking(false);
  }
  const requestId = (name: string) => `${name}-${crypto.randomUUID()}`;
  const packCommand = (ids: string[], removed: string[] = []) => ({action: "install", pack_ids: ids,
    ...(removed.length ? {remove_pack_ids: removed} : {}), publication_sha256: packs?.publication_sha256, request_id: requestId("install")});
  const fileCommand = (action: string, ids: string[]) => ({action, bundle_ids: ids,
    publication_sha256: files?.publication_sha256, request_id: requestId(action)});

  async function run(pdfStep: object | null, fileStep: object | null) {
    setAccepted(false); setSelected(new Set()); setRemoving("");
    if (!pdfStep) { if (fileStep) await send(fileStep); return; }
    // Set only after the PDFs were accepted, so a refusal starts nothing else.
    if (await send(pdfStep) && fileStep) setNext(fileStep);
  }
  useEffect(() => {
    if (!next || working || isBusy(packs) || isBusy(files)) return;
    const step = next;
    setNext(null);
    if (packs?.job?.phase === "active") send(step);
  }, [next, working, packs, files]);

  async function showDetail(row: Row, page = 1) {
    const number = ++detailSequence.current;
    setReviewing(row.id); setDetail(undefined);
    if (!row.pack) return;
    try {
      const value = await request(`${API}?pack_id=${encodeURIComponent(row.id)}&page=${page}`);
      if (mounted.current && number === detailSequence.current) setDetail(value);
    } catch (failure) { if (mounted.current && number === detailSequence.current) setError(explain(failure)); }
  }

  const rows = rowsOf(packs, files), reviewed = rows.find(row => row.id === reviewing);
  const labels: Record<string, string> = { queued: s("packs_queued"), downloading: s("packs_downloading"), indexing: s("packs_indexing"),
    checking: s("packs_checking_files"), activating: s("packs_activating"), active: s("packs_active"), rolling_back: s("packs_rolling_back"),
    restoring: s("packs_rolling_back"), rolled_back: s("packs_rolled_back"), failed: s("packs_failed"), recovery_required: s("packs_recovery") };
  const states: Record<string, string> = { installed: s("packs_state_installed"), update: s("packs_state_update"),
    partly: s("packs_state_partly"), withdrawn: s("packs_state_withdrawn"), available: s("packs_state_available") };
  const progress = (lane: Lane | undefined, title: string, received = 0) => lane?.job && <div role="status" aria-live="polite">
    <p><strong>{title}:</strong> {labels[lane.job.phase] || lane.job.phase}</p>
    {lane.job.phase === "downloading" && <p>{bytes(received)} / {bytes(lane.job.download_bytes)}</p>}
    {lane.job.phase === "failed" && <p>{reasons[lane.job.reason || ""] || lane.job.error}</p>}
  </div>;
  const install = () => {
    const chosen = rows.filter(row => selected.has(row.id));
    const pdfs = chosen.filter(row => row.pack && (!row.installed || row.installed.update_available)).map(row => row.id);
    const kiwix = chosen.filter(row => row.files && row.files.state !== "installed").map(row => row.id);
    return run(pdfs.length ? packCommand(pdfs) : null, kiwix.length ? fileCommand("files-install", kiwix) : null);
  };
  const remove = (row: Row) => run(row.installed ? packCommand([], [row.id]) : null,
    row.files && row.files.state !== "available" ? fileCommand("files-remove", [row.id]) : null);

  return <details className="manager-packs" open={open} onToggle={event => setOpen(event.currentTarget.open)}>
    <summary>{s("packs_heading")}</summary>
    {open && <section aria-label={s("packs_heading")}>
      <p>{s("packs_intro")}</p>
      <button className="manager-button" disabled={working || busy} onClick={refresh}>{working ? s("packs_checking") : s("packs_refresh")}</button>
      {(error || loadError) && <p role="alert">{error || loadError}</p>}
      {packs?.configured === false && <p>{packs.blocked_reason}</p>}
      {(packs?.configured || files) && <>
        <p>{s("packs_space")}: {bytes(packs?.free_bytes ?? files?.free_bytes)}{packs?.checked_at ? ` · ${s("packs_checked")} ${new Date(packs.checked_at * 1000).toLocaleString()}` : ""}</p>
        {progress(packs, s("packs_pdfs"), packs?.received_bytes)}
        {progress(files, s("packs_kiwix"), files?.job?.received_bytes)}
        {!rows.length && <p>{s("packs_no_results")}</p>}
        <ul className="manager-pack-list">{rows.map(row => {
          const choosable = row.state === "available" || row.state === "update" || row.state === "partly";
          return <li key={row.id}>
            <label>{choosable && <input type="checkbox" checked={selected.has(row.id)} disabled={working || busy} onChange={event => {
              const chosen = new Set(selected); if (event.target.checked) chosen.add(row.id); else chosen.delete(row.id); setSelected(chosen); setAccepted(false);
            }} />} <strong>{row.title}</strong></label> <span className={`manager-pack-state is-${row.state}`}>{states[row.state] || row.state}</span>
            {row.pack && <p>{s("packs_pdfs")}: {row.pack.document_count} · {bytes(row.pack.bytes)}</p>}
            {row.files && <p>{s("packs_kiwix")}: {row.files.file_count} · {bytes(row.files.bytes)}</p>}
            {row.state === "withdrawn" && <p>{s("packs_withdrawn_notice")}</p>}
            <div className="manager-pack-actions">
              {(row.pack || row.files) && <button className="manager-text-button" onClick={() => showDetail(row)}>{s("packs_review")}</button>}
              {row.state !== "available" && removing !== row.id && <button className="manager-text-button" disabled={working || busy || !packs?.publication_sha256 && !!row.installed}
                onClick={() => setRemoving(row.id)}>{s("packs_remove")}</button>}
            </div>
            {removing === row.id && <div className="manager-pack-review"><p>{s("packs_remove_notice", {title: row.title})}</p>
              <div className="manager-pack-actions"><button className="manager-button" disabled={working || busy} onClick={() => remove(row)}>{s("packs_remove_confirm")}</button>
                <button className="manager-text-button" onClick={() => setRemoving("")}>{s("packs_cancel")}</button></div></div>}
          </li>;
        })}</ul>
        {reviewed && <aside className="manager-pack-review" aria-label={s("packs_review")}>
          <button className="manager-text-button" onClick={() => { detailSequence.current++; setReviewing(""); setDetail(undefined); }}>{s("packs_close_review")}</button>
          {reviewed.files?.files.map(file => <article key={file.id}><h3>{file.title}</h3><p>{file.edition} · {bytes(file.bytes)}</p>
            <p><a href={file.licence_url} target="_blank" rel="noopener noreferrer">{file.licence}</a> · <a href={file.source_url} target="_blank" rel="noopener noreferrer">{s("packs_source")}</a></p>
            <p>{file.attribution}</p></article>)}
          {detail?.documents.map(document => <article key={document.id}><h3>{document.title}</h3><p>{document.authors} · {document.publisher}</p>
            <p><a href={document.licence_url} target="_blank" rel="noopener noreferrer">{document.licence}</a> · <a href={document.source_url} target="_blank" rel="noopener noreferrer">{s("packs_source")}</a></p>
            <p>{document.rights_notes}</p><h4>{s("packs_subject_review")}</h4><p>{document.review.subject.scope}</p>
          </article>)}
          {detail && (detail.page > 1 || detail.has_more) && <div className="manager-pack-pagination">
            <button className="manager-button" disabled={detail.page === 1} onClick={() => showDetail(reviewed, detail.page - 1)}>{s("previous_page")}</button><span>{detail.page}</span>
            <button className="manager-button" disabled={!detail.has_more} onClick={() => showDetail(reviewed, detail.page + 1)}>{s("next_page")}</button>
          </div>}
        </aside>}
        {selected.size > 0 && <p><label><input type="checkbox" checked={accepted} disabled={working || busy} onChange={event => setAccepted(event.target.checked)} /> {s("packs_install_notice")}</label></p>}
        <div className="manager-pack-actions">
          <button className="manager-button manager-button-primary" disabled={working || busy || !accepted || !selected.size} onClick={install}>{s("packs_install")}</button>
          <button className="manager-button" disabled={working || busy || !packs?.rollback_available}
            onClick={() => send({action: "rollback", expected_current: packs?.current, request_id: requestId("rollback")})}>{s("packs_rollback")}</button>
          {files?.rollback_available && <button className="manager-button" disabled={working || busy}
            onClick={() => send({action: "files-rollback", job_id: files.job?.id, request_id: requestId("files-rollback")})}>{s("packs_rollback_files")}</button>}
          <a href="https://oasis.kuwala.space/" target="_blank" rel="noopener noreferrer">{s("packs_open_oasis")}</a>
        </div>
      </>}
    </section>}
  </details>;
}
