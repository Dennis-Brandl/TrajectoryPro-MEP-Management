import { ReactNode, useState } from "react";
import { ErrorBox, plural } from "./App";
import { EnumValue, api, seg, useApp } from "./api";

const BLANK: EnumValue = { value: "", description: null, sort_order: 0, is_active: true };

export function EnumPage({ name }: { name: string }) {
  const { enums, reloadEnums, can } = useApp();
  const [editing, setEditing] = useState<string | null>(null); // current value, or "" for a new one
  const [draft, setDraft] = useState<EnumValue>(BLANK);
  const [error, setError] = useState<unknown>(null);
  const en = enums[name];
  if (!en) return <p className="pad">No such enumeration.</p>;
  const url = `/v1/enumerations/${name}`;

  const run = async (fn: () => Promise<unknown>) => {
    try {
      await fn();
      await reloadEnums();
      setEditing(null);
      setError(null);
    } catch (e) {
      setError(e);
    }
  };
  const save = () => run(() => (editing === "" ? api("POST", url, draft) : api("PUT", `${url}/${seg(editing!)}`, draft)));
  const remove = (v: string) =>
    window.confirm(`Delete the value '${v}'?`) && run(() => api("DELETE", `${url}/${seg(v)}`));

  const form = (
    <tr className="static">
      <td>
        <input autoFocus value={draft.value} onChange={(e) => setDraft({ ...draft, value: e.target.value })} />
      </td>
      <td>
        <input value={draft.description ?? ""} onChange={(e) => setDraft({ ...draft, description: e.target.value })} />
      </td>
      <td>
        <input
          type="number"
          value={draft.sort_order}
          onChange={(e) => setDraft({ ...draft, sort_order: Number(e.target.value) })}
        />
      </td>
      <td>
        <input type="checkbox" checked={draft.is_active} onChange={(e) => setDraft({ ...draft, is_active: e.target.checked })} />
      </td>
      <td className="actions">
        <button className="primary" onClick={save}>
          Save
        </button>
        <button onClick={() => setEditing(null)}>Cancel</button>
      </td>
    </tr>
  );

  return (
    <div className="pad">
      <div className="toolbar">
        <h1>{plural(en.title)}</h1>
        <span className="grow" />
        {can("enumerations", "create") && editing === null && (
          <button className="primary" onClick={() => (setDraft(BLANK), setEditing(""))}>
            New value
          </button>
        )}
      </div>
      <p className="muted">
        Renaming a value updates every object that uses it. A value in use cannot be deleted; make it inactive to
        stop it being offered for new objects.
      </p>
      <ErrorBox error={error} />
      <table className="rows static">
        <thead>
          <tr>
            <th>Value</th>
            <th>Description</th>
            <th>Order</th>
            <th>Active</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {en.values.map((v) =>
            editing === v.value ? (
              <FragmentRow key={v.value}>{form}</FragmentRow>
            ) : (
              <tr key={v.value}>
                <td>{v.value}</td>
                <td>{v.description}</td>
                <td>{v.sort_order}</td>
                <td>{v.is_active ? "Yes" : "No"}</td>
                <td className="actions">
                  {can("enumerations", "update") && <button onClick={() => (setDraft(v), setEditing(v.value))}>Edit</button>}
                  {can("enumerations", "delete") && (
                    <button className="danger" onClick={() => remove(v.value)}>
                      Delete
                    </button>
                  )}
                </td>
              </tr>
            ),
          )}
          {editing === "" && form}
        </tbody>
      </table>
    </div>
  );
}

function FragmentRow({ children }: { children: ReactNode }) {
  return <>{children}</>;
}
