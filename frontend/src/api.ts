import { createContext, useContext, useEffect, useState } from "react";

export interface Field {
  name: string;
  kind: string;
  required?: boolean;
  values?: string[];
  ref?: string;
  via?: string;
  enumeration?: string;
  object_types?: Record<string, string>;
  fields?: Field[];
  doc?: string;
}
export interface Coll {
  collection: string;
  object: string;
  model: string;
  area: string;
  group: string;
  part: string;
  clause: string;
  fields: Field[];
}
export interface Models {
  collections: Coll[];
  enumerations: { name: string; title: string }[];
  groups: { name: string; models: string[] }[];
  areas: string[];
  b2mml_areas: string[];
  actions: string[];
}
export interface EnumValue {
  value: string;
  description: string | null;
  sort_order: number;
  is_active: boolean;
}
export type Enums = Record<string, { title: string; values: EnumValue[] }>;
export interface User {
  username: string;
  display_name: string | null;
  is_admin: boolean;
  permissions: Record<string, string[]>;
}

export class ApiError extends Error {
  status: number;
  details: string[];
  constructor(status: number, message: string, details: string[] = []) {
    super(message);
    this.status = status;
    this.details = details;
  }
}

export async function api<T = any>(
  method: string,
  path: string,
  body?: unknown,
  headers: Record<string, string> = {},
): Promise<T> {
  const res = await fetch(path, {
    method,
    credentials: "same-origin",
    headers: body === undefined ? headers : { "Content-Type": "application/json", ...headers },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    if (res.status === 401 && !path.startsWith("/api/auth/")) window.dispatchEvent(new Event("mission95-signed-out"));
    throw new ApiError(res.status, data?.message ?? `Request failed (${res.status})`, data?.details ?? []);
  }
  return data as T;
}

export const seg = encodeURIComponent;

export interface AppState {
  models: Models;
  enums: Enums;
  reloadEnums: () => Promise<void>;
  user: User;
  can: (area: string, action: string) => boolean;
}
export const Ctx = createContext<AppState>(null as unknown as AppState);
export const useApp = () => useContext(Ctx);

export function label(name: string): string {
  const s = name.replace(/[_-]/g, " ");
  return s.charAt(0).toUpperCase() + s.slice(1);
}

export function useHash(): string {
  const [hash, setHash] = useState(window.location.hash.slice(1) || "/");
  useEffect(() => {
    const on = () => setHash(window.location.hash.slice(1) || "/");
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return hash;
}

export function go(path: string) {
  window.location.hash = path;
}
