import { useRef, useState } from "react";
import { ErrorBox } from "./App";
import { ApiError, label, useApp } from "./api";

interface Report {
  objects: number;
  created: Record<string, number>;
  updated: Record<string, number>;
  unchanged: Record<string, number>;
  warnings: string[];
  dry_run: boolean;
}

async function base64(file: File): Promise<string> {
  const bytes = new Uint8Array(await file.arrayBuffer());
  let binary = "";
  for (let i = 0; i < bytes.length; i += 0x8000) binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(binary);
}

async function send(files: File[], dryRun: boolean): Promise<Report> {
  const zips = files.filter((f) => f.name.toLowerCase().endsWith(".zip"));
  if (zips.length && files.length > 1) throw new ApiError(400, "Import a zip archive on its own, not together with other files.");
  const init: RequestInit = zips.length
    ? { headers: { "Content-Type": "application/zip" }, body: files[0] }
    : {
        headers: { "Content-Type": "application/json" },
        // The file's own bytes: the XML declaration names the encoding, which need not be UTF-8.
        body: JSON.stringify({ files: await Promise.all(files.map(async (f) => ({ name: f.name, content_base64: await base64(f) }))) }),
      };
  const res = await fetch(`/v1/b2mml${dryRun ? "?dry_run=true" : ""}`, { method: "POST", credentials: "same-origin", ...init });
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, data?.message ?? `Request failed (${res.status})`, data?.details ?? []);
  return data;
}

export function B2mmlPage() {
  const { models, can } = useApp();
  const input = useRef<HTMLInputElement>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [report, setReport] = useState<Report | null>(null);
  const areas = models.b2mml_areas.filter((a) => can(a, "read"));
  const mayImport = models.b2mml_areas.some((a) => can(a, "create") || can(a, "update"));

  const run = async (dryRun: boolean) => {
    setBusy(true);
    setReport(null);
    try {
      setReport(await send(files, dryRun));
      setError(null);
    } catch (e) {
      setError(e);
    }
    setBusy(false);
  };
  const names = models.collections.map((c) => c.collection);
  const rows = report ? names.filter((n) => report.created[n] || report.updated[n] || report.unchanged[n]) : [];

  return (
    <div className="pad">
      <div className="toolbar">
        <h1>B2MML import and export</h1>
      </div>
      <p className="muted">
        B2MML V7.0 XML. Attributes that B2MML has no element for, such as the status of a person, are written in the B2MML
        extension namespace.
      </p>

      <div className="card">
        <h2>Export</h2>
        <p className="muted">
          One document per model area, holding every object in it. Work schedule and work performance have no
          single B2MML document, so they download as a zip archive with one document per schedule or performance.
        </p>
        <div className="inline">
          {areas.map((a) => (
            <a key={a} href={`/v1/b2mml/${a}`} download>
              {label(a)}
            </a>
          ))}
          {areas.length > 1 && (
            <a href="/v1/b2mml" download>
              <strong>Everything (zip)</strong>
            </a>
          )}
        </div>
      </div>

      {mayImport && (
        <div className="card">
          <h2>Import</h2>
          <p className="muted">
            Choose one or more XML files, or one zip archive of them. The files are imported together, so they may refer to
            each other in any order. Objects are created or updated by ID; an attribute a file does not mention is left as it
            is. If anything cannot be stored, nothing is imported.
          </p>
          <div className="inline">
            <input
              ref={input}
              type="file"
              multiple
              accept=".xml,.zip,application/xml,text/xml,application/zip"
              aria-label="B2MML files"
              onChange={(e) => (setFiles([...(e.target.files ?? [])]), setReport(null), setError(null))}
            />
          </div>
          <div className="toolbar">
            <button disabled={busy || !files.length} onClick={() => run(true)}>
              Check only
            </button>
            <button className="primary" disabled={busy || !files.length} onClick={() => run(false)}>
              Import
            </button>
            {busy && <span className="muted">Working…</span>}
          </div>
        </div>
      )}

      <ErrorBox error={error} />
      {report && (
        <div className="card">
          <h2>
            {report.dry_run ? "Check passed: nothing was stored" : "Imported"} ({report.objects} objects)
          </h2>
          <table className="rows static matrix">
            <thead>
              <tr>
                <th>Collection</th>
                <th>{report.dry_run ? "Would create" : "Created"}</th>
                <th>{report.dry_run ? "Would update" : "Updated"}</th>
                <th>Unchanged</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((n) => (
                <tr key={n}>
                  <td>
                    <a href={`#/c/${n}`}>{label(n)}</a>
                  </td>
                  <td>{report.created[n] ?? 0}</td>
                  <td>{report.updated[n] ?? 0}</td>
                  <td>{report.unchanged[n] ?? 0}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {report.warnings.length > 0 && (
            <>
              <strong>Parts of the files that were not stored</strong>
              <ul>
                {report.warnings.map((w) => (
                  <li key={w}>{w}</li>
                ))}
              </ul>
            </>
          )}
        </div>
      )}
    </div>
  );
}
