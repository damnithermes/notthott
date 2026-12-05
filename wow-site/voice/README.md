# wow-site/voice

The cadence layer behind the Moonbrook Archive. `comments.py` has always known
who is speaking (a class, a race, a level band); this directory is what decides
how that person types.

A comment on this site is not roleplay. It is a player on Wowhead at 2am,
half-reading the item page and typing a reaction to it. The upstream project
this layer comes from generates spoken playerbot chat, so its registers describe
what a character notices while talking in world. That worldview is the useful
part; the diction is not. A written comment that called the living "breathers"
would read as roleplay, which is the exact failure this layer exists to avoid.

## What was copied

Vendored unchanged under `upstream/`, from
[DustinHendrickson/mod-ollama-chat](https://github.com/DustinHendrickson/mod-ollama-chat)
at commit `906eb2a45f5b3b815a281977005371193517eb32` (tags up to `v0.1.3`; the
commit is later than the last tag). That project is GPL-3.0 and this repository
is AGPL-3.0, so the copies and the derivative work below can be carried here.
Its licence text is `upstream/LICENSE`.

| Copied | Why it is here |
|---|---|
| `upstream/conf/mod_ollama_chat.conf.dist` | The prompt discipline: the persona line (`You are {bot_name}, a level {bot_level} {bot_class} … specializing as a {bot_role}`), the instruction to reply *casually, in under 15 words*, and `OllamaChat.DefaultPersonalityPrompt` — "Speak like a real WoW player." |
| `upstream/data/rag/*.json` | The terminology corpus: the nouns a class, a dungeon, a zone or a mechanic is actually called. `lexicon.json` names the rows it took from this corpus. |
| `upstream/src/mod-ollama-chat_roleplay.cpp` | The per-class registers: what a warrior notices, what a rogue notices. `registers.json` rewrites each of these for a forum post and records the sentence it replaced. |
| `upstream/data/sql/characters/base/*.sql` | The personality and voice tables, so a later editor can see how upstream made a voice reloadable without a rebuild. |

The RAG and personality documentation files are copied with them because a
corpus with no description of how it is queried is a pile of strings.

## What was rewritten

- `lexicon.json` — the vernacular, per class and per level band. Shared words
  are the raid and trade vocabulary; `classes` adds the nouns a class reaches
  for; `bands` narrows what a levelling, mid-level or raiding commenter talks
  about. `evidence` is counted, not written: `baseline/extract.py evidence`
  reads the two Wowhead comment lists for item 19019 (432 retail, 297 Classic,
  read 2026-12-05) and records, per token, how many comments contain it as a
  whole word. A token neither list attests carries `carried_by` instead — the
  upstream terminology corpus, or `brief` for the four words from the card that
  comments from 2006-2012 never used (`tbh`, `ez`, `lfm`, `offspec`). The route,
  the counting rule and the reason the raw text is not committed are in
  `baseline/README.md`.
- `registers.json` — the per-class register adapted to written comments: keep
  what the commenter notices, drop the accent and the in-world diction, record
  the upstream sentence beside its replacement.
- `data/comments/item.json` — the frozen corpus. The templates are written
  offline against these registers and this lexicon, then committed; nothing here
  calls a model at request time, and the site stays stdlib-only.

## How the gate holds it

`testing/site_gates.py` (`comment-voice`) renders `/item/19019` and fails when a
comment carries no vernacular token for its own class and level band, when the
three comments do not come from three different class voices, when any comment
is longer than 240 characters or none is under 60, and when a comment uses an
essay tell — `handle for`, `the rest is`, `neither of us`, `has not spoken to me
since`, a semicolon, or an em dash. It also fails a lexicon that loses a class
or a band word list, because an empty list passes every comment it does not
cover. Its self-test plants the original essay line and requires the case to go
red.

The fact rule is untouched: a comment may only cite what the item page already
states, and never a drop chance or a price. Sloppy grammar is allowed; a new
fact is not.
