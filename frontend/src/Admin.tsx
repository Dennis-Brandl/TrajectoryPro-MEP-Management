import { ReactNode, useCallback, useEffect, useState } from "react";
import { ErrorBox } from "./App";
import { api, label, useApp } from "./api";

function useList(url: string) {
  const [items, setItems] = useState<any[]>([]);
  const [error, setError] = useState<unknown>(null);
  const reload = useCallback(() => api("GET", url).then(setItems).catch(setError), [url]);
  useEffect(() => {
    reload();
  }, [reload]);
  const run = async (fn: () => Promise<unknown>) => {
    try {
      const result = await fn();
      await reload();
      setError(null);
      return result ?? true;
    } catch (e) {
      setError(e);
      return null;
    }
  };
  return { items, error, run };
}

function Page(props: { title: string; onNew?: () => void; newLabel?: string; error: unknown; children: ReactNode }) {
  return (
    <div className="pad">
      <div className="toolbar">
        <h1>{props.title}</h1>
        <span className="grow" />
        {props.onNew && (
          <button className="primary" onClick={props.onNew}>
            {props.newLabel}
          </button>
        )}
      </div>
      <ErrorBox error={props.error} />
      {props.children}
    </div>
  );
}

function Text(props: { label: string; value: string; onChange: (v: string) => void; type?: string; hint?: string }) {
  return (
    <label className="field">
      <span className="name">{props.label}</span>
      <input
        type={props.type ?? "text"}
        value={props.value}
        autoComplete={props.type === "password" ? "new-password" : "off"}
        onChange={(e) => props.onChange(e.target.value)}
      />
      {props.hint && <small className="muted">{props.hint}</small>}
    </label>
  );
}

export function Users() {
  const users = useList("/api/admin/users");
  const roles = useList("/api/admin/roles");
  const [edit, setEdit] = useState<any | null>(null);
  const save = async () => {
    const done = await users.run(() =>
      edit.id ? api("PUT", `/api/admin/users/${edit.id}`, edit) : api("POST", "/api/admin/users", edit),
    );
    if (done) setEdit(null);
  };
  const toggle = (id: number) =>
    setEdit({ ...edit, roles: edit.roles.includes(id) ? edit.roles.filter((r: number) => r !== id) : [...edit.roles, id] });
  return (
    <Page
      title="Users"
      newLabel="New user"
      error={users.error}
      onNew={() => setEdit({ username: "", display_name: "", password: "", is_admin: false, is_active: true, roles: [] })}
    >
      {edit && (
        <div className="card">
          <div className="fields">
            <Text label="Username" value={edit.username} onChange={(v) => setEdit({ ...edit, username: v })} />
            <Text label="Display name" value={edit.display_name ?? ""} onChange={(v) => setEdit({ ...edit, display_name: v })} />
            <Text
              label="Password"
              type="password"
              value={edit.password ?? ""}
              hint={edit.id ? "Leave empty to keep the current password." : "At least 10 characters."}
              onChange={(v) => setEdit({ ...edit, password: v })}
            />
            <div className="field wide">
              <span className="name">Roles</span>
              <div className="inline">
                {roles.items.map((r) => (
                  <label key={r.id} className="check">
                    <input type="checkbox" checked={edit.roles.includes(r.id)} onChange={() => toggle(r.id)} /> {r.name}
                  </label>
                ))}
              </div>
            </div>
            <div className="field wide">
              <div className="inline">
                <label className="check">
                  <input type="checkbox" checked={edit.is_admin} onChange={(e) => setEdit({ ...edit, is_admin: e.target.checked })} />{" "}
                  Administrator (full access, manages accounts)
                </label>
                <label className="check">
                  <input type="checkbox" checked={edit.is_active} onChange={(e) => setEdit({ ...edit, is_active: e.target.checked })} />{" "}
                  Active
                </label>
              </div>
            </div>
          </div>
          <div className="toolbar">
            <button className="primary" onClick={save}>
              Save
            </button>
            <button onClick={() => setEdit(null)}>Cancel</button>
          </div>
        </div>
      )}
      <table className="rows static">
        <thead>
          <tr>
            <th>Username</th>
            <th>Display name</th>
            <th>Roles</th>
            <th>Administrator</th>
            <th>Active</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {users.items.map((u) => (
            <tr key={u.id}>
              <td>{u.username}</td>
              <td>{u.display_name}</td>
              <td>{u.roles.map((id: number) => roles.items.find((r) => r.id === id)?.name).join(", ")}</td>
              <td>{u.is_admin ? "Yes" : ""}</td>
              <td>{u.is_active ? "Yes" : "No"}</td>
              <td className="actions">
                <button onClick={() => setEdit({ ...u, password: "" })}>Edit</button>
                <button
                  className="danger"
                  onClick={() =>
                    window.confirm(`Delete the account '${u.username}'?`) &&
                    users.run(() => api("DELETE", `/api/admin/users/${u.id}`))
                  }
                >
                  Delete
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </Page>
  );
}

export function Roles() {
  const { models } = useApp();
  const roles = useList("/api/admin/roles");
  const [edit, setEdit] = useState<any | null>(null);
  const save = async () => {
    const done = await roles.run(() =>
      edit.id ? api("PUT", `/api/admin/roles/${edit.id}`, edit) : api("POST", "/api/admin/roles", edit),
    );
    if (done) setEdit(null);
  };
  const toggle = (area: string, action: string) => {
    const now: string[] = edit.permissions[area] ?? [];
    const next = now.includes(action) ? now.filter((a) => a !== action) : [...now, action];
    setEdit({ ...edit, permissions: { ...edit.permissions, [area]: next } });
  };
  const summary = (r: any) =>
    Object.entries(r.permissions as Record<string, string[]>)
      .filter(([, a]) => a.length)
      .map(([area, a]) => `${label(area)} (${a.length === models.actions.length ? "all" : a.join(", ")})`)
      .join("; ");
  return (
    <Page
      title="Roles"
      newLabel="New role"
      error={roles.error}
      onNew={() => setEdit({ name: "", description: "", permissions: {} })}
    >
      {edit && (
        <div className="card">
          <div className="fields">
            <Text label="Name" value={edit.name} onChange={(v) => setEdit({ ...edit, name: v })} />
            <Text label="Description" value={edit.description ?? ""} onChange={(v) => setEdit({ ...edit, description: v })} />
          </div>
          <table className="rows static matrix">
            <thead>
              <tr>
                <th>Area</th>
                {models.actions.map((a) => (
                  <th key={a}>{label(a)}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {models.areas.map((area) => (
                <tr key={area}>
                  <td>{label(area)}</td>
                  {models.actions.map((action) => (
                    <td key={action}>
                      {area === "enumerations" && action === "read" ? (
                        <span className="muted">everyone</span>
                      ) : (
                        <input
                          type="checkbox"
                          aria-label={`${area} ${action}`}
                          checked={(edit.permissions[area] ?? []).includes(action)}
                          onChange={() => toggle(area, action)}
                        />
                      )}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
          <div className="toolbar">
            <button className="primary" onClick={save}>
              Save
            </button>
            <button onClick={() => setEdit(null)}>Cancel</button>
          </div>
        </div>
      )}
      <table className="rows static">
        <thead>
          <tr>
            <th>Role</th>
            <th>Description</th>
            <th>Permissions</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {roles.items.map((r) => (
            <tr key={r.id}>
              <td>{r.name}</td>
              <td>{r.description}</td>
              <td>{summary(r)}</td>
              <td className="actions">
                <button onClick={() => setEdit(r)}>Edit</button>
                <button
                  className="danger"
                  onClick={() =>
                    window.confirm(`Delete the role '${r.name}'?`) && roles.run(() => api("DELETE", `/api/admin/roles/${r.id}`))
                  }
                >
                  Delete
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </Page>
  );
}

export function ApiKeys() {
  const keys = useList("/api/admin/api-keys");
  const roles = useList("/api/admin/roles");
  const [edit, setEdit] = useState<any | null>(null);
  const [made, setMade] = useState<any | null>(null);
  const create = async () => {
    const result = await keys.run(() => api("POST", "/api/admin/api-keys", edit));
    if (result) {
      setMade(result);
      setEdit(null);
    }
  };
  return (
    <Page
      title="API keys"
      newLabel="New API key"
      error={keys.error}
      onNew={() => (setMade(null), setEdit({ name: "", role_id: roles.items[0]?.id ?? "" }))}
    >
      <p className="muted">
        An API key lets a service such as a TrajectoryPro action call the REST interface with the permissions of one
        role. Send it as <code>Authorization: Bearer &lt;key&gt;</code>.
      </p>
      {made && (
        <div className="card">
          <strong>Key for '{made.name}'. Copy it now; it is not shown again.</strong>
          <pre>{made.key}</pre>
          <button onClick={() => setMade(null)}>Done</button>
        </div>
      )}
      {edit && (
        <div className="card">
          <div className="fields">
            <Text label="Name" value={edit.name} onChange={(v) => setEdit({ ...edit, name: v })} />
            <label className="field">
              <span className="name">Role</span>
              <select value={edit.role_id} onChange={(e) => setEdit({ ...edit, role_id: Number(e.target.value) })}>
                {roles.items.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.name}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <div className="toolbar">
            <button className="primary" onClick={create}>
              Create
            </button>
            <button onClick={() => setEdit(null)}>Cancel</button>
          </div>
        </div>
      )}
      <table className="rows static">
        <thead>
          <tr>
            <th>Name</th>
            <th>Key starts with</th>
            <th>Role</th>
            <th>Last used</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {keys.items.map((k) => (
            <tr key={k.id}>
              <td>{k.name}</td>
              <td>
                <code>{k.prefix}…</code>
              </td>
              <td>{roles.items.find((r) => r.id === k.role_id)?.name}</td>
              <td>{k.last_used_at ? new Date(k.last_used_at).toLocaleString() : "Never"}</td>
              <td className="actions">
                <button
                  className="danger"
                  onClick={() =>
                    window.confirm(`Revoke the key '${k.name}'? Services using it will stop working.`) &&
                    keys.run(() => api("DELETE", `/api/admin/api-keys/${k.id}`))
                  }
                >
                  Revoke
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </Page>
  );
}

export function Account() {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [done, setDone] = useState(false);
  const save = async () => {
    try {
      await api("POST", "/api/auth/password", { current, new: next });
      setDone(true);
      setError(null);
      setCurrent("");
      setNext("");
    } catch (e) {
      setDone(false);
      setError(e);
    }
  };
  return (
    <Page title="Change password" error={error}>
      <div className="card">
        <div className="fields">
          <Text label="Current password" type="password" value={current} onChange={setCurrent} />
          <Text label="New password" type="password" value={next} onChange={setNext} hint="At least 10 characters." />
        </div>
        <div className="toolbar">
          <button className="primary" onClick={save}>
            Change password
          </button>
          {done && <span className="ok">Password changed</span>}
        </div>
      </div>
    </Page>
  );
}
