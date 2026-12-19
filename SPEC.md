# Pulse Engineering Specification

Non-negotiable engineering rules for all subsequent tasks in `Pulse`:

1. **100% Local, Offline, $0 Runtime**
   - Zero external APIs, zero LLM calls, and zero external CDNs in the UI or HTML exports.
   - All assets, fonts, scripts, styles, and analytical execution must run completely offline on the local machine.

2. **Vectorized DuckDB SQL Aggregation**
   - Push all heavy aggregation into vectorized DuckDB SQL over Parquet/CSV.
   - Never load full 1M+ row tables into pandas DataFrames for Python loops.

3. **Exact Mathematical Reconciliation**
   - Symmetric Kitagawa mix + rate effects must sum to the headline delta within `1e-9`.

4. **Verifiable SQL Receipt**
   - Every analytical output must return a verifiable `sql_receipt` consisting of the canonical DuckDB CTE and SQLGlot AST-transpiled SQL mapped back to the original client column names.

5. **Code Standards**
   - Keep all Python and TypeScript source code clean, strictly typed, modular, and comment-free.
