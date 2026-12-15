"""Avatar mode and companions, mixed into GameMaster.

The server keeps the companions' books and puts them in front of the GM when they matter.
Every decision a companion makes, and every loyalty or morale call, is the GM's, made from
the profile, the ruleset and the dice (DESIGN.md §11).
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from .campaign import CampaignState, Companion
from .characters import Character
from .dice import ORACLE
from .reply import Refusal, Reply

if TYPE_CHECKING:
    from .app import GameMaster

PROFILE_KEYS = ("personality", "drives", "fears", "values", "lines_wont_cross",
                "tie_to_avatar", "tie_to_companion", "roots")
LOYALTY_WORDS = re.compile(r"loyal|morale|hireling|retainer|henchm", re.I)
RECENT = 5


class CompanionTools:
    # -- helpers -------------------------------------------------------------
    def _avatar_mode(self: GameMaster, state: CampaignState) -> bool:
        return state.settings.control_mode != "party"

    def _companion_character(self: GameMaster, state: CampaignState,
                             character_id: str) -> Character:
        ch = self._character(state, character_id)
        if character_id == state.avatar_id:
            raise Refusal(f"{ch.name} is the avatar: the player plays them.",
                          "Pick a companion, or set_avatar to change who the player plays.")
        if ch.status != "active":
            raise Refusal(f"{ch.name} is {ch.status}.",
                          "Only active characters act; finalize a draft first.")
        return ch

    def _loyalty_rules(self: GameMaster, state: CampaignState) -> list[str]:
        """Where the ruleset covers loyalty or morale (a lookup, not a rule)."""
        ruleset = self._ruleset(state)
        if not ruleset:
            return []
        out = []
        for item in [*ruleset.procedures, *ruleset.check_templates]:
            if LOYALTY_WORDS.search(f"{item.id} {item.name}"):
                refs = getattr(item, "refs", None) or ([item.ref] if getattr(item, "ref", None)
                                                       else [])
                out.append(f"{item.name}" + (f" ({', '.join(refs)})" if refs else ""))
        return out

    def _companion_lines(self: GameMaster, state: CampaignState, ch: Character,
                         full: bool = False) -> list[str]:
        c = state.companions.get(ch.id) or Companion(character_id=ch.id)
        head = f"{ch.name} ({ch.id})" + (f" — {ch.concept}" if ch.concept else "")
        lines = [head]
        for key, value in c.profile.items():
            lines.append(f"  {key}: {value}")
        if ch.seeds and not c.profile:
            lines.append("  seeds: " + "; ".join(ch.seeds))
        loyalty = c.loyalty or "not tracked"
        rule = c.loyalty_rule or "; ".join(self._loyalty_rules(state)) or \
            "the ruleset names no loyalty rule: judge from the profile and the record"
        lines.append(f"  loyalty: {loyalty}  (rule: {rule})")
        if c.mood:
            lines.append(f"  mood: {c.mood}")
        if c.goal and state.settings.companion_depth == "full":
            lines.append(f"  goal{' (hidden)' if c.goal_hidden else ''}: {c.goal}")
        knows = c.knows if full else c.knows[-RECENT:]
        if knows:
            lines.append("  knows: " + "; ".join(knows))
        history = c.history if full else c.history[-RECENT:]
        for h in history:
            lines.append(f"  {h.event_id} {h.kind}: {h.text}"
                         + (f" [{h.roll_id}]" if h.roll_id else ""))
        if not c.profile and not ch.seeds:
            lines.append("  no profile yet: set_companion gives them personality, drives, "
                         "fears, values and a tie to the avatar")
        return lines

    def _companions(self: GameMaster, state: CampaignState) -> list[Character]:
        return [ch for ch in state.characters.values()
                if ch.status == "active" and ch.id != state.avatar_id
                and (self._avatar_mode(state) or ch.id in state.companions)]

    def _companion_summary(self: GameMaster, state: CampaignState) -> list[str]:
        """Short lines for the briefing and party_status."""
        out = []
        if self._avatar_mode(state):
            avatar = state.characters.get(state.avatar_id or "")
            out.append(f"Avatar: {avatar.name} ({avatar.id}). The player plays only them; "
                       "companions decide for themselves (request, companion_intent, "
                       "companion_decides)." if avatar else
                       "Avatar mode, but no avatar chosen yet: set_avatar.")
        for ch in self._companions(state):
            c = state.companions.get(ch.id)
            bits = []
            if c and c.loyalty:
                bits.append(f"loyalty {c.loyalty}")
            if c and c.mood:
                bits.append(f"mood {c.mood}")
            if c and c.history:
                bits.append(f"last {c.history[-1].kind}: {c.history[-1].text[:80]}")
            out.append(f"Companion {ch.name}: " + (", ".join(bits) or "no record yet"))
        return out

    def _companion_due(self: GameMaster, state: CampaignState) -> list[str]:
        if not self._avatar_mode(state):
            return []
        due = []
        avatar = state.characters.get(state.avatar_id or "")
        if avatar is None:
            if any(ch.status == "active" for ch in state.characters.values()):
                due.append("(advisory) avatar mode, but no avatar chosen: set_avatar")
            return due
        if avatar.status in ("dead", "retired"):
            due.append(f"(advisory) the avatar {avatar.name} is {avatar.status}: the player "
                       "chooses a surviving companion (set_avatar)")
        for ch in self._companions(state):
            c = state.companions.get(ch.id)
            if not ch.seeds and (c is None or not c.profile):
                due.append(f"(advisory) {ch.name} has no companion profile: set_companion")
        return due

    # -- tools ---------------------------------------------------------------
    def set_avatar(self: GameMaster, campaign_id: str, briefing_id: str,
                   character_id: str) -> str:
        def body(state: CampaignState) -> Reply:
            ch = self._character(state, character_id)
            if ch.status != "active":
                raise Refusal(f"{ch.name} is {ch.status}.", "The avatar must be active.")
            eid, new = self._record(campaign_id, "avatar_set", {"character": character_id})
            reply = Reply(changed=[f"{eid}: the player now plays {ch.name}"])
            if not self._avatar_mode(new):
                reply.gm_only.append("control_mode is still 'party'; set it to 'avatar' "
                                     "(set_campaign_setting) for the companions to act on "
                                     "their own.")
            reply.gm_only += self._companion_summary(new)
            return reply
        return self._play(campaign_id, briefing_id, body)

    def set_companion(self: GameMaster, campaign_id: str, briefing_id: str,
                      character_id: str, profile: dict[str, str] | None = None,
                      loyalty: str | None = None, loyalty_rule: str | None = None,
                      mood: str | None = None, goal: str | None = None,
                      goal_hidden: bool | None = None, knows: list[str] | str | None = None,
                      reason: str | None = None) -> str:
        def body(state: CampaignState) -> Reply:
            ch = self._companion_character(state, character_id)
            if goal and state.settings.companion_depth != "full":
                raise Refusal("companion_depth is 'light': companions have no personal goals.",
                              "Leave goal out, or change companion_depth to 'full' with the "
                              "player's agreement.")
            clean = {str(k): str(v) for k, v in (profile or {}).items() if str(v).strip()}
            known = [knows] if isinstance(knows, str) else list(knows or [])
            data: dict[str, Any] = {"character": character_id, "profile": clean,
                                    "loyalty": loyalty, "loyalty_rule": loyalty_rule,
                                    "mood": mood, "goal": goal, "goal_hidden": goal_hidden,
                                    "knows": [k for k in known if k.strip()]}
            if not any(v for k, v in data.items() if k != "character") and goal_hidden is None:
                raise Refusal("Nothing to set.", "Give a profile, loyalty, mood, goal or knows.")
            eid, new = self._record(campaign_id, "companion_set", data, reason=reason)
            reply = Reply(changed=[f"{eid}: companion record for {ch.name} updated"],
                          gm_only=self._companion_lines(new, ch))
            missing = [k for k in PROFILE_KEYS if k not in new.companions[ch.id].profile]
            if missing:
                reply.gm_only.append("profile keys not set yet: " + ", ".join(missing))
            return reply
        return self._play(campaign_id, briefing_id, body)

    def companion_view(self: GameMaster, campaign_id: str, briefing_id: str,
                       character_id: str) -> str:
        def body(state: CampaignState) -> Reply:
            ch = self._character(state, character_id)
            return Reply(gm_only=self._companion_lines(state, ch, full=True))
        return self._play(campaign_id, briefing_id, body)

    def request(self: GameMaster, campaign_id: str, briefing_id: str, companion_id: str,
                what: str, risk: str = "") -> str:
        def body(state: CampaignState) -> Reply:
            ch = self._companion_character(state, companion_id)
            if not (what or "").strip():
                raise Refusal("Say what the avatar asks for (what).")
            text = what.strip() + (f" (risk: {risk.strip()})" if (risk or "").strip() else "")
            eid, new = self._record(campaign_id, "companion_asked",
                                    {"character": companion_id, "text": text})
            gm = self._companion_lines(new, ch)
            gm.append("Decide the answer from the profile, the record and the ruleset; if the "
                      "rules call for a check, roll it (roll or resolve_check). Then record "
                      "the answer with companion_decides, citing the roll.")
            return Reply(changed=[f"{eid}: asked {ch.name}: {text}"], gm_only=gm)
        return self._play(campaign_id, briefing_id, body)

    def companion_decides(self: GameMaster, campaign_id: str, briefing_id: str,
                          companion_id: str, decision: str, reason: str,
                          roll_id: str | None = None) -> str:
        def body(state: CampaignState) -> Reply:
            ch = self._companion_character(state, companion_id)
            if not (decision or "").strip() or not (reason or "").strip():
                raise Refusal("Give the decision and the reason for it.")
            self._check_roll(state, roll_id)
            eid, _ = self._record(campaign_id, "companion_decided",
                                  {"character": companion_id, "text": decision.strip()},
                                  reason=reason.strip(), roll_id=roll_id)
            return Reply(changed=[f"{eid}: {ch.name} decides: {decision.strip()}"],
                         gm_only=[f"why: {reason.strip()}"])
        return self._play(campaign_id, briefing_id, body)

    def companion_intent(self: GameMaster, campaign_id: str, briefing_id: str,
                         companion_id: str, situation: str, likelihood: str = "even") -> str:
        def body(state: CampaignState) -> Reply:
            ch = self._companion_character(state, companion_id)
            if likelihood not in ORACLE:
                raise Refusal("likelihood is likely, unlikely or even.",
                              "Rate it from the companion's profile.")
            if not (situation or "").strip():
                raise Refusal("Say what they might do (situation).")
            roll = self._new_roll(campaign_id, state, ORACLE[likelihood],
                                  f"{ch.name} would {situation.strip()}? ({likelihood})",
                                  {"target": 4, "compare": ">="}, secret=True)
            answer = "yes" if roll.total >= 4 else "no"
            eid, _ = self._record(campaign_id, "companion_intent",
                                  {"character": companion_id,
                                   "text": f"{situation.strip()}? {answer} ({likelihood})"},
                                  roll_id=roll.roll_id)
            reply = self._roll_reply(roll)
            reply.changed.append(f"{eid}: {ch.name}'s intent recorded")
            reply.gm_only.append(f"answer: {answer.upper()}: play it; keep secret actions in "
                                 "GM-ONLY until they surface.")
            return reply
        return self._play(campaign_id, briefing_id, body)

    def adjust_loyalty(self: GameMaster, campaign_id: str, briefing_id: str,
                       companion_id: str, loyalty: str, reason: str,
                       roll_id: str | None = None) -> str:
        def body(state: CampaignState) -> Reply:
            ch = self._companion_character(state, companion_id)
            if not (loyalty or "").strip() or not (reason or "").strip():
                raise Refusal("Give the new loyalty (in the ruleset's terms) and why.")
            self._check_roll(state, roll_id)
            old = state.companions.get(companion_id)
            before = old.loyalty if old and old.loyalty else "not tracked"
            eid, _ = self._record(campaign_id, "loyalty_changed",
                                  {"character": companion_id, "loyalty": loyalty.strip(),
                                   "text": f"{before} → {loyalty.strip()}: {reason.strip()}"},
                                  reason=reason.strip(), roll_id=roll_id)
            return Reply(changed=[f"{eid}: {ch.name} loyalty {before} → {loyalty.strip()}"])
        return self._play(campaign_id, briefing_id, body)
