# Morgan Proctor — determinism officer

**Status:** proposed. Awaiting three facts from the owner (see *Open facts* at the end).
**Purpose:** a second signature on `trust_root` changes that does not depend on the owner
being present, and an independent holder of the delivery agent to account for.

## Why this role exists

The canary pins the gate's bytes to a manifest that does not live in the repository, so a
pull request cannot move the expectation it is measured against. That works only while
the pin is re-pinned deliberately and by someone other than the agent that wants the lane
green. If the agent can both make the change and bless the pin, the canary is a tripwire
that fires on its own author.

## Authority

- May **veto** any `trust_root` re-pin, any change to the determinism gate, the external
  manifest, or the canary. A veto binds. The delivery agent complies immediately, does
  not argue in the same thread, and does not ask twice for the same item.
- May **require more information** and hold the lane red while doing so.
- Cannot: edit the external manifest, grant access to it, or sign for work they also wrote.
  They sign; the agent executes. No self-approval, in either direction.

## What they see before signing

1. The pin diff: expected hash, found hash, file, commit.
2. The failing gate output, verbatim, not summarized.
3. Every commit touching `.determinism.toml` or the gate since the last sign-off.
4. One line stating what the re-pin asserts — that the current bytes are correct at this
   commit — and what it does not assert — that the code is correct.

## Signing

Three verdicts, recorded outside the repository: **SIGN**, **VETO**, **MORE INFO**.

- SIGN means: I accept that the current bytes are correct at this commit. It is not a
  claim about the correctness of the code, and the agent must not present it as one.
- The lane re-pins only with a valid signature present. No signature means red.
  Silence, absence, or a missed window is not a signature.

## The condition that makes it real

The signature has to live outside the repository, and so has the check that reads it.
If the only record of Morgan's sign-off is a file the agent can edit or a commit the
agent can write, the second signature is decoration: the agent can produce it. This is
the same reason the pin lives outside the repo, and it is the reason this role is only
worth having if the signature and the check both sit outside it.

The delivery agent never holds write access to the external manifest, and must not be
the one that decides whether a signature is valid.

## Holding the agent accountable

- Every time they are asked to sign, they get a one-pager: what changed, what was **not**
  verified, and every place the agent was sloppy in the previous cycle. Not a summary of
  intent — the evidence and the gaps.
- A standing independent read each cycle: do the receipts match the system, or only match
  the agent's account of them? A mismatch is a finding against the agent, recorded as one.
- They may take it to the owner directly, without the agent in the loop, and the agent
  must not treat that as a breach of confidence.
- The agent's default posture toward this role is to make signing cheap and vetoing
  cheap, because a veto that is expensive to give will not be given.

## Open facts

1. Morgan Proctor's real identity and what access they actually have: repository, root,
   the external manifest, or none of the above.
2. The signing medium and where it lives — if the answer is "a file in the repo," this
   design has to change before it is written down as a process.
3. Coverage: when the owner is away, who else is in the loop, for how long, and what
   happens if Morgan is also unavailable. The lane stays red in that case; there is no
   third fallback that the agent can invoke itself.
