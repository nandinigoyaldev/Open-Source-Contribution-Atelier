# GraphQL gateway limits

`/api/graphql/graphql/` checks every request before forwarding it to a subgraph.

| Setting | Default | What it bounds | Error code |
|---|---|---|---|
| `GRAPHQL_MAX_QUERY_LENGTH` | `10000` | Characters in the query text | `QUERY_TOO_LONG` |
| `GRAPHQL_MAX_DEPTH` | `10` | Nesting depth. The operation counts as 1 and each nested field adds 1. Fragments are followed. | `QUERY_TOO_DEEP` |
| `GRAPHQL_MAX_COMPLEXITY` | `1000` | Query cost, see below | `QUERY_TOO_COMPLEX` |
| `GRAPHQL_MAX_INTROSPECTION_DEPTH` | `20` | Nesting depth below `__schema` and `__type`, which are exempt from the two limits above | `QUERY_TOO_DEEP` |
| `GRAPHQL_MAX_VARIABLES_BYTES` | `16384` | Size of `variables` as JSON | `VARIABLES_TOO_LARGE` |
| `GRAPHQL_MAX_RESPONSE_BYTES` | `1048576` | Size of the merged response | `RESPONSE_TOO_LARGE` |

Each one can be set as an environment variable.

## Cost

A field costs 1. The cost of everything under it is multiplied by its `first`, `last` or `limit` argument, whether written in the query, passed as a variable or taken from a variable default.

```graphql
modules(limit: 20) { id title }   # 1 + 20 * 2 = 41
```

A list field without a page size argument is counted once, so the cost is an estimate and the response limit is the backstop.

Aliases are separate fields, so `a: modules(limit: 100) { id }` repeated 11 times costs `11 * 101 = 1111` and is rejected at the default budget.

## Introspection

Fields below `__schema` and `__type` cost nothing and are limited by `GRAPHQL_MAX_INTROSPECTION_DEPTH` instead of `GRAPHQL_MAX_DEPTH`, so tools such as GraphiQL can fetch the schema (the standard introspection query is about 13 levels deep). `__typename` is an ordinary field.

## Per environment

Every limit is an environment variable, so each deployment sets its own, for example a lower `GRAPHQL_MAX_COMPLEXITY` in production than in development.

## Logging

Each rejected request is logged at `WARNING` by `apps.graphql_gateway.limits` with the error code, the limit, the query length and a short hash of the query. The query text itself is not logged because it can contain user data.

## Errors

The status is `200` with a GraphQL error body:

```json
{"errors": [{"message": "Query depth exceeds limit of 10",
             "extensions": {"code": "QUERY_TOO_DEEP", "limit": 10}}]}
```

Other codes: `BAD_VARIABLES` (variables are not a JSON object) and `FRAGMENT_CYCLE`. Upstream and internal failures return a generic message; the details are only logged.

The response limit is applied after the subgraphs answer, so it protects clients, not the cost of producing the answer.

These limits cover the federation gateway only, not `/api/graphql/legacy/`.

## Persisted queries

The gateway runs only allowlisted documents. A client sends `{"id": "<sha256 of the document>"}` (or Apollo's `extensions.persistedQuery.sha256Hash`) instead of `query`. The allowlist is the JSON file named by `GRAPHQL_PERSISTED_QUERIES_FILE`, built with:

```bash
python manage.py graphql_persisted_queries path/to/graphql/documents
```

- An id that is not in the allowlist returns `400` with `PERSISTED_QUERY_NOT_FOUND` and nothing is executed.
- A raw `query` returns `400` with `PERSISTED_QUERY_REQUIRED` unless `GRAPHQL_ALLOW_RAW_QUERIES=true`. That flag defaults to `DEBUG`, so production stays locked down.
- If an id is sent, the stored document wins over any `query` sent with it.
- A missing or unreadable manifest means an empty allowlist, so the gateway fails closed.
