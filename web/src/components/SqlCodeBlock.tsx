import { Fragment, useMemo, useState, type ReactNode } from "react";
import { Check, Copy } from "lucide-react";

interface SqlCodeBlockProps {
  sql: string;
  dialect: string;
  containerClassName?: string;
}

const SQL_KEYWORDS = new Set([
  "WITH",
  "SELECT",
  "FROM",
  "WHERE",
  "CASE",
  "WHEN",
  "THEN",
  "ELSE",
  "END",
  "AS",
  "AND",
  "OR",
  "IN",
  "NOT",
  "IS",
  "NULL",
  "GROUP",
  "BY",
  "ORDER",
  "DESC",
  "ASC",
  "OVER",
  "PARTITION",
  "UNION",
  "ALL",
  "CROSS",
  "JOIN",
  "HAVING",
  "BETWEEN",
  "DISTINCT",
  "CAST",
  "SUM",
  "COUNT",
  "COUNT_BIG",
  "COALESCE",
  "NULLIF",
  "LAG",
  "ABS",
  "GREATEST",
  "DATEDIFF",
  "DATE_DIFF",
  "DATE_TRUNC",
  "GROUPING",
  "SETS",
  "DATE",
  "ON",
  "INNER",
  "LEFT",
  "RIGHT",
  "OUTER",
  "LIMIT",
  "TOP",
  "VARCHAR",
  "MAX",
  "TEXT",
  "STRING",
  "DOUBLE",
  "FLOAT",
  "INTEGER",
  "INT",
  "BIGINT"
]);

const DIALECT_BADGE: Record<string, string> = {
  tsql: "T-SQL",
  postgres: "PostgreSQL",
  snowflake: "Snowflake",
  bigquery: "BigQuery",
  duckdb: "DuckDB"
};

function tokenizeSqlLine(line: string): ReactNode[] {
  const tokens: ReactNode[] = [];
  const tokenPattern = /(--.*$)|('(?:''|[^'])*')|(\b\d+(?:\.\d+)?\b)|(\b[A-Za-z_][A-Za-z0-9_]*\b)/g;
  let lastIndex = 0;
  let match: RegExpExecArray | null = tokenPattern.exec(line);
  let keyIdx = 0;

  while (match !== null) {
    if (match.index > lastIndex) {
      tokens.push(
        <Fragment key={keyIdx++}>{line.slice(lastIndex, match.index)}</Fragment>
      );
    }

    const [full, commentTok, stringTok, numberTok, wordTok] = match;
    if (commentTok !== undefined) {
      tokens.push(
        <span key={keyIdx++} className="text-[#7D8590]">
          {full}
        </span>
      );
    } else if (stringTok !== undefined) {
      tokens.push(
        <span key={keyIdx++} className="text-[#7CE38B]">
          {full}
        </span>
      );
    } else if (numberTok !== undefined) {
      tokens.push(
        <span key={keyIdx++} className="text-[#FFD479]">
          {full}
        </span>
      );
    } else if (wordTok !== undefined) {
      const upper = wordTok.toUpperCase();
      if (SQL_KEYWORDS.has(upper)) {
        tokens.push(
          <span key={keyIdx++} className="font-medium text-[#66B2FF]">
            {full}
          </span>
        );
      } else {
        tokens.push(
          <span key={keyIdx++} className="text-[#F2F2F7]">
            {full}
          </span>
        );
      }
    }

    lastIndex = match.index + full.length;
    match = tokenPattern.exec(line);
  }

  if (lastIndex < line.length) {
    tokens.push(<Fragment key={keyIdx++}>{line.slice(lastIndex)}</Fragment>);
  }

  return tokens;
}

export function SqlCodeBlock({
  sql,
  dialect,
  containerClassName = ""
}: SqlCodeBlockProps) {
  const [copied, setCopied] = useState<boolean>(false);

  const lines = useMemo(() => sql.split(/\r?\n/), [sql]);

  const handleCopy = async () => {
    await navigator.clipboard.writeText(sql);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1800);
  };

  return (
    <div className={`flex flex-col overflow-hidden rounded-2xl border border-black/[0.12] bg-[#1C1C1E] shadow-[0_8px_24px_-6px_rgba(0,0,0,0.18)] ${containerClassName}`}>
      <div className="flex items-center justify-between border-b border-white/[0.07] bg-[#242426] px-4 py-2.5">
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-[#FF5F57]/75" />
            <span className="h-2.5 w-2.5 rounded-full bg-[#FEBC2E]/75" />
            <span className="h-2.5 w-2.5 rounded-full bg-[#28C840]/75" />
          </div>
          <span className="rounded-md bg-white/[0.08] px-2 py-0.5 font-mono text-[11px] font-medium text-white/90">
            {DIALECT_BADGE[dialect] ?? dialect.toUpperCase()}
          </span>
          <span className="tabular-nums text-[11px] font-medium text-white/40">
            {lines.length} lines
          </span>
        </div>

        <button
          type="button"
          onClick={() => void handleCopy()}
          className="inline-flex items-center gap-1.5 rounded-lg bg-white/[0.08] px-2.5 py-1 text-xs font-medium text-white/90 transition-all hover:bg-white/[0.14] active:scale-[0.97]"
        >
          {copied ? (
            <Check strokeWidth={2} className="h-3.5 w-3.5 text-[#34C759]" />
          ) : (
            <Copy strokeWidth={1.75} className="h-3.5 w-3.5 text-white/70" />
          )}
          <span className={copied ? "text-[#7CE38B]" : ""}>
            {copied ? "Copied" : "Copy SQL"}
          </span>
        </button>
      </div>

      <div className="dark-scroll flex-1 overflow-auto p-4">
        <table className="w-full border-collapse font-mono text-[12px] leading-relaxed">
          <tbody>
            {lines.map((line, idx) => (
              <tr key={idx} className="hover:bg-white/[0.03]">
                <td className="tabular-nums w-10 select-none pr-4 text-right align-top text-white/25">
                  {idx + 1}
                </td>
                <td className="whitespace-pre text-[#F2F2F7]">
                  {line.length > 0 ? tokenizeSqlLine(line) : " "}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
