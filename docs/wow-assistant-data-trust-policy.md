# WoW assistant — pitfalls research & data-trust policy

Synthesized from 4 parallel research threads (2026-11-30) against our **full 10-mistake catalog** —
not just today's. The catalog lives in `/home/ian/wow-forever/wow-sync/router/scripts/gps/cases.json` (lessons) plus
today's two. Each finding is tagged **direct / partial / weak** = how closely the external lesson
maps to *our* exact challenge, and each source is cited.

## Purpose

Never turn a snapshot, a missing field, an ambiguous status, or a player heuristic into a confident
claim about *current* game state. Every number needs a source, an age, and a what-it-can-prove.

---

## The 10-mistake catalog mapped to external research

| # | Our failure | External parallel | Applicability |
|---|---|---|---|
| 1 | Route goal underspecified; one guessed coordinate stood in for the objective | Agent-planning: ask/clarify the goal before optimizing — OpenAI reasoning/ask-before-plan; EVE route tools separate *objective* from *one computed path* | partial → direct |
| 2 | One-hop routing missed turn-in batching | Factoruide & RouteBuilder model quests, givers, turn-ins, travel as a whole route and score hub visits | **direct** |
| 3 | Rested-XP advice ignored no-life session mode | Factoruide models *player choices*; Google SRE user-centered goals. No tool sets the specific no-life rule | partial |
| 4 | Static tooltip count conflicted with live tracker; risked planning around phantom requirements | RAGAS faithfulness; DRAGged-into-conflicts (surface conflicts, explicit source-of-truth); Questie keeps corrections separate | **direct** |
| 5 | "Ding!" misread as a lookup request | No external parallel — user-specific speech-act. Encode locally | weak / none |
| 6 | Forward-fill kept proposing exhausted-zone cleanup | Prometheus/Google SRE "stale value carried forward"; Quest Helper shows progress state can move backwards | **direct** (data-trust) |
| 7 | Named one dropper from a 10-dropper source set | OSRS Drop Rate Project & drop-table mechanics: full source set before routing; drop rates need both data *and* mechanics | **direct** |
| 8 | Trainer "unavailable" ≠ ownership error | ToolBeHonest/SilentProbe/Agno: a status field's semantics are capture/version-specific; use the ownership field for ownership | **direct** |
| 9 | NPC absence diagnosed as respawn from a dump | ToolBeHonest "invented a mechanism the tool couldn't see"; RuneLite respawn-timer-wrong issues; UnitExists/UnitIsVisible scope | **direct** |
| 10 | JS `false` → Python NameError | Nothing woW-specific — general coding discipline: validate tool code in its real language | weak to MMO; direct to code |

## Consolidated data-trust policy (external-backed)

1. **Label evidence kind.** Distinguish *live observation / player-reported / captured snapshot /
   static reference / derived estimate*. A SavedVariables file is *persisted*, not live.
   (WoWpedia SavedVariables; exact — **direct**.)
2. **Provenance + time on every changing fact.** Field/URL, subject, capture time, data/schema
   version. Don't conflate "when it happened" with "when it became available."
   (OpenTelemetry logs; W3C PROV — **direct**.)
3. **Freshness is part of the value.** Report "observed at", not "is". Set per-field freshness.
   Staleness ≠ "now". (Prometheus staleness; Google Cloud Monitoring; Great Expectations — **direct**.)
4. **Absence ≠ zero. Keep ≥3 states.** *Observed value (incl. true zero) / not captured / unknown *
   * stale*. An empty result may mean nothing matched, incomplete coverage, or a genuine empty set.
   (Prometheus `absent()`; Grafana No Data vs Missing Series; SilentProbe failure classes — **direct**.)
5. **Never infer a mechanism the data can't observe.** If no slice observes live spawn, say
   "unknown from this dump" — not "he despawned on a long timer." (ToolBeHonest; SilentProbe;
   RuneLite raw/npc-hiding timer bugs — **direct**.)
6. **Source conflict → field authority.** The source that can *observe* the specific field wins
   that field (live tracker over a tooltip's extra count). Preserve the conflict; don't silently
   pick. Check version/schema compatibility — a field's meaning can change. (RAGAS; DRAGged;
   Questie; GW2 schema-vs-freshness; Kubernetes deprecation — **direct**.)
7. **Require complete inputs before deriving.** One known dropper ≠ the full source set; cover
   the whole set before routing a collect. Label coverage limits and computed-vs-native fields.
   (OSRS Drop Rate Project; XIVAPI computed fields; AWS/Google cache-consistency — **direct**.)
8. **Model the player's goal & session state explicitly.** Ask what "arrival" means; don't
   substitute generic best-practice for expressed constraints. (OpenAI; Google SRE user goals — **partial**.)

## Rules confirmed to have NO good external parallel — encode locally (already in skills)

- **#5** "Ding!" status-report shorthand (session-planner non-negotiable).
- **#3** no-life/rested session-mode matching (session-planner non-negotiable).
- **#6** exhausted-zone closed & forward-fill (session-planner non-negotiable).
- **#2** exact turn-in hub batching + outward loops (session-planner procedure).
- **#10** cross-language literal correctness — a general coding rule, not a WoW rule; keep it in
  tooling/test discipline, not a WoW skill.

## What research does NOT support

- No external source sets the *specific* no-life, "Ding!", or closed-zone rules — those are our
  player's conventions and must stay local.
- "Captured state is ground truth" is wrong everywhere; drop-rate tables, timers and computed
  fields are reference/derived, never live observations of *this* character/pop.
- Schema version and data freshness are different things (GW2): a fresh schema ≠ fresh data.

---

## Sources

MMO automation / addon telemetry: [Factoruide](https://github.com/brouznouf/factoruide), [Shortest Path Forever](https://github.com/cjber/shortest-path-forever), [RouteBuilder_Multiple](https://github.com/Xurt/RouteBuilder_Multiple), [Questie corrections](https://github.com/Questie/Questie/wiki/Corrections), [Wow Forever KB](https://github.com/gBlaku/wow-forever-kb), [WoWpedia Rest](https://wowpedia.fandom.com/wiki/Rest), [WoWpedia Respawn Time](https://wowpedia.fandom.com/wiki/Respawn_Time), [UnitExists](https://warcraft.wiki.gg/wiki/API:UnitExists), [UnitIsVisible](https://warcraft.wiki.gg/wiki/API:UnitIsVisible), [SavedVariables](https://warcraft.wiki.gg/wiki/Saving_variables_between_game_sessions).

AI-agent reliability: [OpenAI hallucination](https://openai.com/index/why-language-models-hallucinate/), [OpenAI practical agent guide](https://openai.com/business/guides-and-resources/a-practical-guide-to-building-ai-agents/), [Anthropic effective agents](https://www.anthropic.com/research/building-effective-agents), [ToolBeHonest](https://aclanthology.org/2024.emnlp-main.637.pdf), [RAGAS](https://arxiv.org/html/2309.15217v1), [Ask-before-Plan](https://aclanthology.org/2024.findings-emnlp.636.pdf), [contextual retrieval](https://anthropic.com/engineering/contextual-retrieval), [Agno 0/False/[] bug](https://www.agno.com/blog/tools-and-parallel-steps-keep-results-like-0-and-false), [ToolHACE](https://arxiv.org/html/2610.17125v1), [SilentProbe](https://arxiv.org/html/2609.00035v1), [DRAGged into Conflicts](https://ar5iv.labs.arxiv.org/html/2506.08500).

Non-WoW MMO tooling: [EVE ESI best practices](https://developers.eveonline.com/docs/services/esi/best-practices), [EVE ETag](https://developers.eveonline.com/blog/esi-etag-best-practices), [EVE route-calc](https://developers.eveonline.com/docs/guides/route-calculation), [GW2 API changelog](https://wiki.guildwars2.com/wiki/API:Changelog), [GW2 training endpoint](https://wiki.guildwars2.com/wiki/API:2/characters/:id/training), [OSRS Drop Rate Project](https://oldschool.runescape.wiki/w/RuneScape:Drop_Rate_Project), [OSRS drop tables](https://oldschool.runescape.wiki/w/Drop_table), [RuneLite timer issues](https://github.com/runelite/runelite/issues/15256), [Cactbot log guide](https://raw.githubusercontent.com/OverlayPlugin/cactbot/main/docs/LogGuide.md), [XIVAPI computed fields](https://v2.xivapi.com/docs/migrate).

SRE/observability: [SRE service best practices](https://sre.google/sre-book/service-best-practices/), [SRE data integrity](https://sre.google/sre-book/data-integrity/), [SRE postmortems](https://sre.google/workbook/postmortem-culture/), [Prometheus staleness](https://prometheus.io/docs/prometheus/latest/querying/basics/), [Prometheus absent()](https://prometheus.io/docs/prometheus/latest/querying/functions/#absent), [OpenTelemetry logs](https://opentelemetry.io/docs/specs/otel/logs/data-model/), [AWS DAX consistency](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/DAX.consistency.html), [Azure cache-aside](https://learn.microsoft.com/en-us/azure/architecture/patterns/cache-aside), [K8s deprecation](https://kubernetes.io/docs/reference/using-api/deprecation-policy), [GCP alerting freshness](https://docs.cloud.google.com/monitoring/alerts/concepts-indepth).
