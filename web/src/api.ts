import type { DiagnosticResult, KitagawaBridge, MetaResponse, SqlDialect } from "./types";

async function parseJsonOrThrow<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = (await res.json()) as { detail?: string };
      if (body.detail) {
        detail = body.detail;
      }
    } catch {
      detail = res.statusText || detail;
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

export async function fetchMeta(): Promise<MetaResponse> {
  const res = await fetch("/api/meta");
  return parseJsonOrThrow<MetaResponse>(res);
}

export async function fetchDiagnosis(
  base: string,
  curr: string,
  dialect: SqlDialect
): Promise<DiagnosticResult> {
  const params = new URLSearchParams({ base, curr, dialect });
  const res = await fetch(`/api/diagnose?${params.toString()}`);
  return parseJsonOrThrow<DiagnosticResult>(res);
}

export async function fetchKitagawaDrill(
  base: string,
  curr: string,
  dim1: string,
  dim2: string,
  dialect: SqlDialect
): Promise<KitagawaBridge> {
  const params = new URLSearchParams({ base, curr, dim1, dim2, dialect });
  const res = await fetch(`/api/kitagawa/drill?${params.toString()}`);
  return parseJsonOrThrow<KitagawaBridge>(res);
}

export async function transpileSql(
  duckdbSql: string,
  dialect: SqlDialect
): Promise<{ dialect: SqlDialect; transpiled_sql: string }> {
  const res = await fetch("/api/sql/transpile", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ duckdb_sql: duckdbSql, dialect })
  });
  return parseJsonOrThrow<{ dialect: SqlDialect; transpiled_sql: string }>(res);
}

export function exportDownloadUrl(
  kind: "excel" | "sql" | "memo",
  base: string,
  curr: string,
  dialect: SqlDialect
): string {
  const params = new URLSearchParams({ base, curr, dialect });
  return `/api/export/${kind}?${params.toString()}`;
}
