import { KeyboardEvent, useEffect, useId, useState } from "react";
import { ErrorBox, plural } from "./App";
import { Coll, Field, api, go, label, seg, useApp } from "./api";

const PAGE = 50;
const COLUMN_KINDS = ["text", "enum", "lookup", "ref", "parent", "number", "datetime"];
const META = ["revision", "created_at", "updated_at"];

const fmtDate = (iso: string | null) => (iso ? new Date(iso).toLocaleString() : "");

// ---- list --------------------------------------------------------------------

export function ListPage({ coll }: { coll: Coll }) {
  const { can } = useApp();
  const [q, setQ] = useState("");
  const [offset, setOffset] = useState(0);
  const [data, setData] = useState<{ items: any[]; total: number } | null>(null);
  const [error, setError] = useState<unknown>(null);
  const columns = coll.fields
    .filter((f) => COLUMN_KINDS.includes(f.kind) && !["id", "description"].includes(f.name))
    .slice(0, 4);

  useEffect(() => {
    let live = true;
    const t = setTimeout(() => {
      api("GET", `/v1/${coll.collection}?limit=${PAGE}&offset=${offset}&q=${seg(q)}`)
        .then((d) => live && (setData(d), setError(null)))
        .catch((e) => live && setError(e));
    }, 200);
    return () => {
      live = false;
      clearTimeout(t);
    };
  }, [coll.collection, q, offset]);

  return (
    <div className="pad">
      <div className="toolbar">
        <h1>{plural(coll.object)}</h1>
        <span className="muted">
          {coll.model} model · {coll.part ? `IEC 62264-${coll.part} clause ${coll.clause}` : "not in IEC 62264"}
        </span>
        <span className="grow" />
        <input
          type="search"
          placeholder="Search ID or description"
          value={q}
          onChange={(e) => (setQ(e.target.value), setOffset(0))}
        />
        {can(coll.area, "create") && (
          <button className="primary" onClick={() => go(`/c/${coll.collection}/new`)}>
            New
          </button>
        )}
      </div>
      <ErrorBox error={error} />
      {data && (
        <>
          <div className="scroll">
            <table className="rows">
              <thead>
                <tr>
                  <th>ID</th>
                  <th>Description</th>
                  {columns.map((c) => (
                    <th key={c.name}>{label(c.name)}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {data.items.map((o) => (
                  <tr key={o.id} onClick={() => go(`/c/${coll.collection}/e/${seg(o.id)}`)}>
                    <td>
                      <a href={`#/c/${coll.collection}/e/${seg(o.id)}`}>{o.id}</a>
                    </td>
                    <td>{o.description}</td>
                    {columns.map((c) => (
                      <td key={c.name}>{c.kind === "datetime" ? fmtDate(o[c.name]) : String(o[c.name] ?? "")}</td>
                    ))}
                  </tr>
                ))}
                {data.items.length === 0 && (
                  <tr className="empty">
                    <td colSpan={2 + columns.length}>{q ? "Nothing matches." : "Nothing here yet."}</td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
          <div className="toolbar">
            <span className="muted">
              {data.total === 0 ? "0" : `${offset + 1}–${offset + data.items.length}`} of {data.total}
            </span>
            <button disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>
              Previous
            </button>
            <button disabled={offset + PAGE >= data.total} onClick={() => setOffset(offset + PAGE)}>
              Next
            </button>
          </div>
        </>
      )}
    </div>
  );
}

// ---- field editors -----------------------------------------------------------

function RefInput(props: {
  collection: string;
  value: string;
  onChange: (v: string) => void;
  disabled?: boolean;
  onEnter?: () => void;
}) {
  const [options, setOptions] = useState<any[]>([]);
  const listId = useId();
  const search = (text: string) => {
    api("GET", `/v1/${props.collection}?limit=20&q=${seg(text)}`)
      .then((d) => setOptions(d.items))
      .catch(() => setOptions([])); // no read permission for that collection: plain text entry
  };
  return (
    <>
      <input
        list={listId}
        value={props.value}
        disabled={props.disabled}
        placeholder={`${props.collection} ID`}
        onFocus={() => search(props.value)}
        onChange={(e) => (props.onChange(e.target.value), search(e.target.value))}
        onKeyDown={(e: KeyboardEvent) => e.key === "Enter" && props.onEnter && (e.preventDefault(), props.onEnter())}
      />
      <datalist id={listId}>
        {options.map((o) => (
          <option key={o.id} value={o.id}>
            {o.description ?? o.name ?? ""}
          </option>
        ))}
      </datalist>
    </>
  );
}

function IdList(props: { f: Field; value: string[]; onChange: (v: string[]) => void; disabled?: boolean }) {
  const { f, value, disabled } = props;
  const [draft, setDraft] = useState("");
  const add = () => {
    const v = draft.trim();
    if (v && !value.includes(v)) props.onChange([...value, v]);
    setDraft("");
  };
  return (
    <div className="chips">
      {value.map((v) => (
        <span className="chip" key={v}>
          {f.ref ? <a href={`#/c/${f.ref}/e/${seg(v)}`}>{v}</a> : v}
          {!disabled && (
            <button type="button" aria-label={`Remove ${v}`} onClick={() => props.onChange(value.filter((x) => x !== v))}>
              ×
            </button>
          )}
        </span>
      ))}
      {value.length === 0 && disabled && <span className="muted">None</span>}
      {!disabled && (
        <span className="adder">
          {f.ref ? (
            <RefInput collection={f.ref} value={draft} onChange={setDraft} onEnter={add} />
          ) : (
            <input
              value={draft}
              placeholder="ID"
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && (e.preventDefault(), add())}
            />
          )}
          <button type="button" onClick={add}>
            Add
          </button>
        </span>
      )}
    </div>
  );
}

// A property value is any JSON value: numbers and true/false are stored as such.
const anyToText = (v: unknown) => (v == null ? "" : typeof v === "string" ? v : JSON.stringify(v));
function textToAny(s: string): unknown {
  const t = s.trim();
  if (t === "") return null;
  if (t === "true" || t === "false") return t === "true";
  return /^-?\d+(\.\d+)?$/.test(t) ? Number(t) : s;
}

// Keeps what was typed, so "1.0" is not rewritten to "1" mid-entry.
function AnyInput(props: { value: unknown; onChange: (v: unknown) => void; disabled?: boolean }) {
  const [draft, setDraft] = useState(anyToText(props.value));
  return (
    <input
      value={draft}
      disabled={props.disabled}
      onChange={(e) => (setDraft(e.target.value), props.onChange(textToAny(e.target.value)))}
    />
  );
}

const pad = (n: number) => String(n).padStart(2, "0");
function isoToLocal(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  return (
    `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}` +
    `T${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`
  );
}

function Scalar(props: { f: Field; value: any; onChange: (v: any) => void; disabled?: boolean }) {
  const { f, value, onChange, disabled } = props;
  const { enums } = useApp();
  switch (f.kind) {
    case "enum":
    case "lookup": {
      const options =
        f.kind === "enum"
          ? f.values!
          : (enums[f.enumeration!]?.values ?? []).filter((v) => v.is_active || v.value === value).map((v) => v.value);
      return (
        <select value={value ?? ""} disabled={disabled} onChange={(e) => onChange(e.target.value || null)}>
          <option value="" />
          {value && !options.includes(value) && <option>{value}</option>}
          {options.map((o) => (
            <option key={o}>{o}</option>
          ))}
        </select>
      );
    }
    case "ref":
    case "parent":
      return <RefInput collection={f.ref!} value={value ?? ""} disabled={disabled} onChange={(v) => onChange(v || null)} />;
    case "number":
    case "integer":
      return (
        <input
          type="number"
          step={f.kind === "integer" ? 1 : "any"}
          value={value ?? ""}
          disabled={disabled}
          onChange={(e) => onChange(e.target.value === "" ? null : e.target.value)}
        />
      );
    case "datetime":
      return (
        <input
          type="datetime-local"
          step={1}
          value={isoToLocal(value)}
          disabled={disabled}
          onChange={(e) => onChange(e.target.value ? new Date(e.target.value).toISOString() : null)}
        />
      );
    case "any":
      return <AnyInput value={value} disabled={disabled} onChange={onChange} />;
    default:
      return <input value={value ?? ""} disabled={disabled} onChange={(e) => onChange(e.target.value || null)} />;
  }
}

function Testables(props: { f: Field; value: any[]; onChange: (v: any[]) => void; disabled?: boolean }) {
  const { f, value, onChange, disabled } = props;
  const types = f.object_types ?? {};
  const set = (i: number, patch: object) => onChange(value.map((t, j) => (j === i ? { ...t, ...patch } : t)));
  return (
    <div className="stack">
      {value.map((t, i) => (
        <div className="inline" key={i}>
          <select value={t.object_type} disabled={disabled} onChange={(e) => set(i, { object_type: e.target.value })}>
            {Object.keys(types).map((k) => (
              <option key={k}>{k}</option>
            ))}
          </select>
          <RefInput
            collection={types[t.object_type]}
            value={t.object_id ?? ""}
            disabled={disabled}
            onChange={(v) => set(i, { object_id: v })}
          />
          {!disabled && (
            <button type="button" onClick={() => onChange(value.filter((_, j) => j !== i))}>
              Remove
            </button>
          )}
        </div>
      ))}
      {!disabled && (
        <div>
          <button type="button" onClick={() => onChange([...value, { object_type: Object.keys(types)[0], object_id: "" }])}>
            Add testable object
          </button>
        </div>
      )}
    </div>
  );
}

// For an item with no description or value: the objects it refers to, e.g. the person of a personnel actual.
function firstIds(item: Record<string, unknown>): string {
  const ids = Object.values(item).filter((v) => Array.isArray(v) && v.length > 0 && v.every((x) => typeof x === "string"));
  return (ids as string[][]).flat().join(", ");
}

function ItemList(props: {
  f: Field;
  itemFields: Field[];
  value: any[];
  onChange: (v: any[]) => void;
  disabled?: boolean;
}) {
  const { f, itemFields, value, onChange, disabled } = props;
  const [open, setOpen] = useState<number | null>(null);
  const one = label(f.name).replace(/ies$/, "y").replace(/s$/, "").toLowerCase();
  return (
    <div className="stack">
      {value.map((item, i) => (
        <details key={i} className="item" open={open === i} onToggle={(e) => (e.currentTarget.open ? setOpen(i) : open === i && setOpen(null))}>
          <summary>
            <strong>{item.id || "(no ID)"}</strong>
            <span className="muted">{item.description ?? (item.value != null ? anyToText(item.value) : firstIds(item))}</span>
            {!disabled && (
              <button
                type="button"
                onClick={(e) => (e.preventDefault(), setOpen(null), onChange(value.filter((_, j) => j !== i)))}
              >
                Remove
              </button>
            )}
          </summary>
          {open === i && (
            <Fields
              fields={itemFields}
              value={item}
              disabled={disabled}
              onChange={(v) => onChange(value.map((x, j) => (j === i ? v : x)))}
            />
          )}
        </details>
      ))}
      {!disabled && (
        <div>
          <button type="button" onClick={() => (onChange([...value, {}]), setOpen(value.length))}>
            Add {one}
          </button>
        </div>
      )}
    </div>
  );
}

const WIDE = ["refs", "ids", "children", "members", "testables", "list", "object"];

export function Fields(props: {
  fields: Field[];
  value: any;
  onChange: (v: any) => void;
  disabled?: boolean;
  lockId?: boolean;
}) {
  const { fields, value, onChange, disabled } = props;
  const set = (name: string, v: any) => onChange({ ...value, [name]: v });
  return (
    <div className="fields">
      {fields.map((f) => {
        const v = value?.[f.name];
        const derived = f.doc?.startsWith("Derived");
        let editor;
        if (f.kind === "refs" || f.kind === "ids" || f.kind === "children" || f.kind === "members")
          editor = <IdList f={f} value={v ?? []} onChange={(x) => set(f.name, x)} disabled={disabled || derived} />;
        else if (f.kind === "testables")
          editor = <Testables f={f} value={v ?? []} onChange={(x) => set(f.name, x)} disabled={disabled} />;
        else if (f.kind === "list")
          editor = (
            <ItemList f={f} itemFields={f.fields ?? fields} value={v ?? []} onChange={(x) => set(f.name, x)} disabled={disabled} />
          );
        else if (f.kind === "object")
          editor = <Fields fields={f.fields!} value={v ?? {}} onChange={(x) => set(f.name, x)} disabled={disabled} />;
        else
          editor = (
            <Scalar f={f} value={v} onChange={(x) => set(f.name, x)} disabled={disabled || (f.name === "id" && props.lockId)} />
          );
        const wide = WIDE.includes(f.kind) || f.name === "description";
        return (
          <div key={f.name} className={`field${wide ? " wide" : ""}${f.kind === "object" || f.kind === "list" ? " group" : ""}`}>
            <span className="name" title={f.doc}>
              {label(f.name)}
              {f.required && <b className="req"> *</b>}
            </span>
            {editor}
            {f.doc && wide && <small className="muted">{f.doc}</small>}
          </div>
        );
      })}
    </div>
  );
}

// ---- editor ------------------------------------------------------------------

export function EditorPage({ coll, id }: { coll: Coll; id?: string }) {
  const { can } = useApp();
  const [doc, setDoc] = useState<any>(id ? null : {});
  const [error, setError] = useState<unknown>(null);
  const [saved, setSaved] = useState(false);
  const [history, setHistory] = useState<any[] | null>(null);
  const url = `/v1/${coll.collection}`;
  const canSave = can(coll.area, id ? "update" : "create");

  useEffect(() => {
    if (id) api("GET", `${url}/${seg(id)}`).then(setDoc).catch(setError);
  }, [id, url]);

  const save = async () => {
    setSaved(false);
    try {
      const body = Object.fromEntries(Object.entries(doc).filter(([k]) => !META.includes(k)));
      if (id) {
        setDoc(await api("PUT", `${url}/${seg(id)}`, body, { "If-Match": String(doc.revision) }));
        setHistory(null);
        setSaved(true);
      } else {
        const made = await api("POST", url, body);
        go(`/c/${coll.collection}/e/${seg(made.id)}`);
      }
      setError(null);
    } catch (e) {
      setError(e);
    }
  };
  const remove = async () => {
    if (!window.confirm(`Delete ${coll.object.toLowerCase()} '${id}'? This cannot be undone.`)) return;
    try {
      await api("DELETE", `${url}/${seg(id!)}`);
      go(`/c/${coll.collection}`);
    } catch (e) {
      setError(e);
    }
  };

  return (
    <div className="pad">
      <div className="toolbar">
        <h1>
          <a href={`#/c/${coll.collection}`}>{plural(coll.object)}</a> / {id ?? `New ${coll.object.toLowerCase()}`}
        </h1>
        <span className="grow" />
        {saved && <span className="ok">Saved</span>}
        {id && can(coll.area, "delete") && (
          <button className="danger" onClick={remove}>
            Delete
          </button>
        )}
        {canSave && doc && (
          <button className="primary" onClick={save}>
            {id ? "Save" : "Create"}
          </button>
        )}
      </div>
      <ErrorBox error={error} />
      {doc && (
        <div className="card">
          <Fields fields={coll.fields} value={doc} onChange={(v) => (setDoc(v), setSaved(false))} disabled={!canSave} lockId={!!id} />
        </div>
      )}
      {id && doc && (
        <p className="muted">
          Revision {doc.revision} · created {fmtDate(doc.created_at)} · last changed {fmtDate(doc.updated_at)} ·{" "}
          <button
            className="link"
            onClick={() => (history ? setHistory(null) : api("GET", `${url}/${seg(id)}/history`).then(setHistory).catch(setError))}
          >
            {history ? "Hide history" : "Show history"}
          </button>
        </p>
      )}
      {history && (
        <table className="rows static">
          <thead>
            <tr>
              <th>When</th>
              <th>Who</th>
              <th>Change</th>
              <th>Revision</th>
              <th>Document</th>
            </tr>
          </thead>
          <tbody>
            {history.map((h) => (
              <tr key={h.seq}>
                <td>{fmtDate(h.at)}</td>
                <td>{h.actor}</td>
                <td>{h.operation}</td>
                <td>{h.revision}</td>
                <td>
                  {h.doc && (
                    <details>
                      <summary>View</summary>
                      <pre>{JSON.stringify(h.doc, null, 2)}</pre>
                    </details>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
