# API contract (first cut, pinned by `tests/integration/test_api.py`)

All numbers are exact fraction strings (`"24/25"`). Errors are `{"detail": "<plain-language sentence>"}`; never a stack trace.

| Endpoint | Request | Response |
|---|---|---|
| `POST /games` | `{"seed": int, "players": [{"name","type"}], "hint_level"?: "practice"\|"standard"\|"hard", "schedule"?: [round...]}` | `201 {"id", "players": [{"id","name","type"}]}`; beliefs are never returned |
| `POST /games/{id}/host/advance` | none | `{"phase": "trading"\|"settled"\|"game_over", "round": int}`: lobby/settled -> opens next round; trading -> closes window, draws state, settles |
| `GET /games/{id}/round?player_id=` | | `{"index","phase","market","assets","states","D","quotes":{"mid","bid","ask"},"endowment":{"c0","states"},"implied_psi"?}`; `409` if no round is open; defects are never flagged; other players' data never appears |
| `POST /games/{id}/trade` | `{"player_id","theta":[...]}` | `{"accepted","reason"}`; budget and position-limit rejections are normal 200 responses |
| `POST /games/{id}/arbitrage-claim` | `{"player_id","theta":[...]}` | `{"valid","winner","bonus","penalty","reason","failed_conditions"}`; extra client fields ignored |
| `GET /games/{id}/log` | | `{"seed","events":[...]}` JSON-safe, replayable |
| `WS /games/{id}/live?player_id=` | | messages `{"type": "round_started"\|"quotes_posted"\|"claim_result"\|"state_revealed"\|"scores"\|"game_over", ...}` |

Round schedule entry: `{"index","market":"arrow"|"real"|"incomplete","assets":[...],"defect":bool,"position_cap","bonus","penalty","quote_override"?: [...]}`.
`quote_override` posts scripted prices (used for the W6 demo: `["24/25","19/20","99/100","49/50"]`).

Claim verdict: valid iff cost <= 0, every state payoff >= 0 and (cost < 0 or some payoff > 0). `failed_conditions` entries: `"cost"`, `"payoff:<state>"`, `"no_gain"`.
First valid claim wins the bonus; invalid claims cost the round penalty; a later valid claim is valid but wins nothing and is not penalised.
