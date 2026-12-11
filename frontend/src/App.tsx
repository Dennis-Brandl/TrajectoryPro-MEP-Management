import { FormEvent, ReactNode, useCallback, useEffect, useState } from "react";
import { Account, ApiKeys, Roles, Users } from "./Admin";
import { ApiError, AppState, Ctx, Enums, Models, User, api, go, useHash } from "./api";
import { B2mmlPage } from "./B2mml";
import { EditorPage, ListPage } from "./Collection";
import { EnumPage } from "./Enumerations";

export function ErrorBox({ error }: { error: unknown }) {
  if (!error) return null;
  const e = error as ApiError;
  return (
    <div className="error" role="alert">
      {e.message ?? String(error)}
      {e.details?.length > 0 && (
        <ul>
          {e.details.map((d) => (
            <li key={d}>{d}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

function SignIn({ setup, onDone }: { setup: boolean; onDone: () => void }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<unknown>(null);
  const submit = async (ev: FormEvent) => {
    ev.preventDefault();
    try {
      await api("POST", setup ? "/api/auth/setup" : "/api/auth/login", { username, password });
      onDone();
    } catch (e) {
      setError(e);
    }
  };
  return (
    <form className="signin card" onSubmit={submit}>
      <h1>TrajectoryPro Mission 95</h1>
      <p className="muted">
        {setup
          ? "No administrator exists yet. Create the first administrator account."
          : "Material, equipment and personnel data (ISA-95)."}
      </p>
      <label>
        Username
        <input value={username} onChange={(e) => setUsername(e.target.value)} autoFocus autoComplete="username" />
      </label>
      <label>
        Password {setup && <span className="muted">(at least 10 characters)</span>}
        <input
          type="password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          autoComplete={setup ? "new-password" : "current-password"}
        />
      </label>
      <ErrorBox error={error} />
      <button className="primary">{setup ? "Create administrator" : "Sign in"}</button>
    </form>
  );
}

// One entry of the navigation tree: a link (path) or a branch (children).
interface Item {
  label: string;
  path?: string;
  children?: Item[];
}

const NAV_OPEN = "mission95-nav-open";
function storedOpen(fallback: string[]): Set<string> {
  try {
    const v = JSON.parse(localStorage.getItem(NAV_OPEN) ?? "null");
    if (Array.isArray(v)) return new Set(v.map(String));
  } catch {
    // unreadable or blocked storage: start from the default
  }
  return new Set(fallback);
}

const isActive = (hash: string, path: string) => hash === path || hash.startsWith(path + "/");
// Keys of the branches that lead to the current page.
function ancestors(items: Item[], hash: string, prefix = ""): string[] | null {
  for (const item of items) {
    const key = prefix + item.label;
    if (item.path && isActive(hash, item.path)) return [];
    const below = item.children && ancestors(item.children, hash, key + "/");
    if (below) return [key, ...below];
  }
  return null;
}

function Tree(props: { items: Item[]; hash: string; open: Set<string>; toggle: (key: string) => void; prefix?: string; depth?: number }) {
  const { items, hash, open, toggle, prefix = "", depth = 0 } = props;
  const indent = { paddingLeft: 14 + depth * 14 };
  return (
    <ul role={depth === 0 ? "tree" : "group"}>
      {items.map((item) => {
        const key = prefix + item.label;
        if (!item.children)
          return (
            <li key={key} role="none">
              <a
                role="treeitem"
                href={`#${item.path}`}
                style={indent}
                className={isActive(hash, item.path!) ? "active" : ""}
                aria-current={isActive(hash, item.path!) ? "page" : undefined}
              >
                {item.label}
              </a>
            </li>
          );
        const expanded = open.has(key);
        return (
          <li key={key} role="none">
            <button
              role="treeitem"
              type="button"
              className={`branch depth${depth}`}
              style={indent}
              aria-expanded={expanded}
              onClick={() => toggle(key)}
            >
              <span className="caret" aria-hidden="true" />
              {item.label}
            </button>
            {expanded && (
              <Tree items={item.children} hash={hash} open={open} toggle={toggle} prefix={key + "/"} depth={depth + 1} />
            )}
          </li>
        );
      })}
    </ul>
  );
}

function Nav({ state, hash }: { state: AppState; hash: string }) {
  const { models, user, can } = state;
  const items: Item[] = [];
  for (const group of models.groups) {
    const branches: Item[] = [];
    for (const model of group.models) {
      const colls = models.collections.filter((c) => c.model === model && can(c.area, "read"));
      if (colls.length)
        branches.push({
          label: model,
          children: colls.map((c) => ({ label: plural(c.object), path: `/c/${c.collection}` })),
        });
    }
    if (branches.length) items.push({ label: group.name, children: branches });
  }
  items.push({
    label: "Enumerations",
    children: models.enumerations.map((e) => ({ label: plural(e.title), path: `/enum/${e.name}` })),
  });
  items.push({ label: "Exchange", children: [{ label: "B2MML import and export", path: "/b2mml" }] });
  if (user.is_admin)
    items.push({
      label: "Administration",
      children: [
        { label: "Users", path: "/admin/users" },
        { label: "Roles", path: "/admin/roles" },
        { label: "API keys", path: "/admin/api-keys" },
      ],
    });

  // The three information groups start expanded; what the user opens or closes is remembered.
  const [open, setOpen] = useState(() => storedOpen(models.groups.map((g) => g.name)));
  const update = (next: Set<string>) => {
    setOpen(next);
    try {
      localStorage.setItem(NAV_OPEN, JSON.stringify([...next]));
    } catch {
      // not remembered; the tree still works
    }
  };
  const toggle = (key: string) => {
    const next = new Set(open);
    if (!next.delete(key)) next.add(key);
    update(next);
  };
  // Arriving on a page (link, reload, back button) opens the branches that lead to it.
  useEffect(() => {
    const path = ancestors(items, hash) ?? [];
    if (path.some((k) => !open.has(k))) update(new Set([...open, ...path]));
  }, [hash]); // eslint-disable-line react-hooks/exhaustive-deps

  const all = (list: Item[], prefix = ""): string[] =>
    list.flatMap((i) => (i.children ? [prefix + i.label, ...all(i.children, prefix + i.label + "/")] : []));
  return (
    <nav aria-label="Models">
      <div className="brand">
        Mission 95<small>TrajectoryPro · ISA-95</small>
      </div>
      <div className="treetools">
        <button type="button" className="link" onClick={() => update(new Set(all(items)))}>
          Expand all
        </button>
        <button type="button" className="link" onClick={() => update(new Set())}>
          Collapse all
        </button>
      </div>
      <Tree items={items} hash={hash} open={open} toggle={toggle} />
    </nav>
  );
}

export function plural(s: string): string {
  if (s === "Equipment") return s;
  if (s === "Person") return "Persons";
  if (s.endsWith("status")) return s + "es";
  if (/[^aeiou]y$/.test(s)) return s.slice(0, -1) + "ies";
  return s.endsWith("s") ? s + "es" : s + "s";
}

export function App() {
  const hash = useHash();
  const [status, setStatus] = useState<{ has_admin: boolean; user: User | null } | null>(null);
  const [models, setModels] = useState<Models | null>(null);
  const [enums, setEnums] = useState<Enums>({});
  const [error, setError] = useState<unknown>(null);

  const reloadEnums = useCallback(async () => setEnums(await api("GET", "/v1/enumerations")), []);
  const load = useCallback(async () => {
    try {
      const s = await api("GET", "/api/auth/status");
      if (s.user) {
        setModels(await api("GET", "/v1/models"));
        await reloadEnums();
      }
      setStatus(s);
    } catch (e) {
      setError(e);
    }
  }, [reloadEnums]);

  useEffect(() => {
    load();
    const out = () => setStatus((s) => (s ? { ...s, user: null } : s));
    window.addEventListener("mission95-signed-out", out);
    return () => window.removeEventListener("mission95-signed-out", out);
  }, [load]);

  if (error) return <ErrorBox error={error} />;
  if (!status) return <p className="muted pad">Loading…</p>;
  if (!status.user || !models) return <SignIn setup={!status.has_admin} onDone={load} />;

  const user = status.user;
  const state: AppState = {
    models,
    enums,
    reloadEnums,
    user,
    can: (area, action) => user.is_admin || (user.permissions[area] ?? []).includes(action),
  };

  const parts = hash.split("/").filter(Boolean).map(decodeURIComponent);
  let page: ReactNode = (
    <div className="pad">
      <h1>Welcome{user.display_name ? `, ${user.display_name}` : ""}</h1>
      <p className="muted">Choose a collection on the left.</p>
    </div>
  );
  if (parts[0] === "c") {
    const coll = models.collections.find((c) => c.collection === parts[1]);
    if (!coll) page = <p className="pad">No such collection.</p>;
    else if (parts[2] === "new") page = <EditorPage key={hash} coll={coll} />;
    else if (parts[2] === "e") page = <EditorPage key={hash} coll={coll} id={parts.slice(3).join("/")} />;
    else page = <ListPage key={coll.collection} coll={coll} />;
  } else if (parts[0] === "enum") page = <EnumPage key={parts[1]} name={parts[1]} />;
  else if (parts[0] === "b2mml") page = <B2mmlPage />;
  else if (parts[0] === "admin" && parts[1] === "users") page = <Users />;
  else if (parts[0] === "admin" && parts[1] === "roles") page = <Roles />;
  else if (parts[0] === "admin" && parts[1] === "api-keys") page = <ApiKeys />;
  else if (parts[0] === "account") page = <Account />;

  const signOut = async () => {
    await api("POST", "/api/auth/logout");
    go("/");
    load();
  };

  return (
    <Ctx.Provider value={state}>
      <div className="shell">
        <Nav state={state} hash={hash} />
        <div className="main">
          <header>
            <span className="muted">
              {user.display_name || user.username}
              {user.is_admin && " · administrator"}
            </span>
            <a href="#/account">Change password</a>
            <button onClick={signOut}>Sign out</button>
          </header>
          <main>{page}</main>
        </div>
      </div>
    </Ctx.Provider>
  );
}
