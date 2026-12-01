# GraphQL gateway limits

`/api/graphql/graphql/` checks every request before forwarding it to a subgraph.

| Setting | Default | What it bounds | Error code |
|---|---|---|---|
| `GRAPHQL_MAX_QUERY_LENGTH` | `10000` | Characters in the query text | `QUERY_TOO_LONG` |
| `GRAPHQL_MAX_DEPTH` | `10` | Nesting depth. The operation counts as 1 and each nested field adds 1. Fragments are followed. | `QUERY_TOO_DEEP` |
| `GRAPHQL_MAX_COMPLEXITY` | `1000` | Query cost, see below | `QUERY_TOO_COMPLEX` |
| `GRAPHQL_MAX_VARIABLES_BYTES` | `16384` | Size of `variables` as JSON | `VARIABLES_TOO_LARGE` |
| `GRAPHQL_MAX_RESPONSE_BYTES` | `1048576` | Size of the merged response | `RESPONSE_TOO_LARGE` |

Each one can be set as an environment variable.

## Cost

A field costs 1. The cost of everything under it is multiplied by its `first`, `last` or `limit` argument, whether written in the query, passed as a variable or taken from a variable default.

```graphql
modules(limit: 20) { id title }   # 1 + 20 * 2 = 41
```

A list field without a page size argument is counted once, so the cost is an estimate and the response limit is the backstop.

## Errors

The status is `200` with a GraphQL error body:

```json
{"errors": [{"message": "Query depth exceeds limit of 10",
             "extensions": {"code": "QUERY_TOO_DEEP", "limit": 10}}]}
```

Other codes: `BAD_VARIABLES` (variables are not a JSON object) and `FRAGMENT_CYCLE`. Upstream and internal failures return a generic message; the details are only logged.

The response limit is applied after the subgraphs answer, so it protects clients, not the cost of producing the answer.

These limits cover the federation gateway only, not `/api/graphql/legacy/`.
