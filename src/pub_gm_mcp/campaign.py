"""Campaigns: settings, state folded from the event log, snapshots and retcon."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from .characters import Character, Condition
from .events import Event, EventLog
from .library import Library, read_json, write_json_atomic
from .reply import Refusal


class CampaignSettings(BaseModel):
    world_id: str | None = None
    ruleset_id: str | None = None
    steering: Literal["free", "guided", "scripted"] = "guided"
    player_authorship: Literal["none", "suggest", "shared"] = "suggest"
    boundaries: list[str] = Field(default_factory=list)
    control_mode: Literal["party", "avatar", "avatar_loose"] = "party"
    player_rolls: Literal["server", "physical"] = "server"
    companion_depth: Literal["light", "full"] = "light"
    gm_override_allowed: bool = False


SETTING_KEYS = tuple(CampaignSettings.model_fields)
# Bump whenever reducers change, so cached snapshots are rebuilt from the event log.
STATE_VERSION = 7


class PlaceState(BaseModel):
    visited: bool = False
    found: bool = False
    revealed_details: list[int] = Field(default_factory=list)
    summary: str | None = None
    changes: list[str] = Field(default_factory=list)


class LinkState(BaseModel):
    found: bool = False
    state: str | None = None  # open, closed, locked, broken, blocked (None = as defined)


class EntityState(BaseModel):
    status: str | None = None
    location: str | None = None      # place id, "party", or a character id (items)
    attitude: str | None = None
    intent: str | None = None
    name_known: bool = False
    found: bool = False
    revealed: list[int] = Field(default_factory=list)
    memories: list[str] = Field(default_factory=list)
    current: dict[str, int] = Field(default_factory=dict)   # tracked numbers, e.g. hp


class Thread(BaseModel):
    id: str
    title: str
    stakes: str = ""
    known: list[str] = Field(default_factory=list)
    involved: list[str] = Field(default_factory=list)
    status: Literal["open", "resolved", "abandoned"] = "open"
    notes: list[str] = Field(default_factory=list)


class QuestState(BaseModel):
    stages_done: int = 0
    done: list[int] = Field(default_factory=list)   # 0-based indices of finished stages
    known_to_party: bool = False
    log: list[str] = Field(default_factory=list)


class CanonFact(BaseModel):
    event_id: str
    fact: str
    about: list[str] = Field(default_factory=list)
    author: str = "gm"
    improvised: bool = False


class Roll(BaseModel):
    roll_id: str
    expression: str
    purpose: str
    detail: list[str] = Field(default_factory=list)
    total: int
    outcome: str | None = None
    secret: bool = False
    roller: str = "server"
    used_by: str | None = None     # event id that applied it
    superseded: bool = False


class Timer(BaseModel):
    id: str
    label: str
    unit: str
    started_at: int = 0
    every: int | None = None            # repeating check
    expires_after: int | None = None    # countdown
    check_expression: str | None = None
    check_target: int | None = None
    check_compare: str = "<="
    table_id: str | None = None
    ref: str | None = None
    active: bool = True
    also_counts: list[str] = Field(default_factory=list)   # other units that advance it

    def progress(self, clock: dict[str, int]) -> int:
        return sum(clock.get(u, 0) for u in [self.unit, *self.also_counts])


class Alert(BaseModel):
    id: str
    text: str
    open: bool = True
    outcome: str | None = None


class Correction(BaseModel):
    event_id: str
    kind: str                      # place, link, entity, questline
    target: str
    changes: dict[str, Any]
    reason: str
    ref: str | None = None
    promoted: bool = False


class CompanionEntry(BaseModel):
    event_id: str
    kind: str                      # asked, decided, intent, loyalty
    text: str
    roll_id: str | None = None


class Companion(BaseModel):
    """What the GM needs to play a companion or hireling. The GM makes every call; this is
    the record it makes them from."""
    character_id: str
    profile: dict[str, str] = Field(default_factory=dict)  # personality, drives, fears, ...
    loyalty: str | None = None       # in the ruleset's own terms, e.g. "morale 7", "loyal"
    loyalty_rule: str | None = None  # ref to the ruleset's loyalty or morale rule
    mood: str | None = None
    goal: str | None = None          # companion_depth full only
    goal_hidden: bool = True
    knows: list[str] = Field(default_factory=list)   # what they saw or were told
    history: list[CompanionEntry] = Field(default_factory=list)


class Creation(BaseModel):
    event_id: str
    author: str
    data: dict[str, Any]


class CampaignState(BaseModel):
    campaign_id: str
    name: str
    created_at: datetime
    settings: CampaignSettings = Field(default_factory=CampaignSettings)
    chapter: int = 1
    last_event_id: str | None = None
    # where the party is
    current_place: str | None = None
    activity_since_arrival: int = 0
    events_this_chapter: int = 0
    # world state (keyed by world or created ids)
    places: dict[str, PlaceState] = Field(default_factory=dict)
    links: dict[str, LinkState] = Field(default_factory=dict)
    entities: dict[str, EntityState] = Field(default_factory=dict)
    quests: dict[str, QuestState] = Field(default_factory=dict)
    # emergent canon: things created in this campaign
    created_places: dict[str, Creation] = Field(default_factory=dict)
    created_links: dict[str, Creation] = Field(default_factory=dict)
    created_entities: dict[str, Creation] = Field(default_factory=dict)
    created_questlines: dict[str, Creation] = Field(default_factory=dict)
    threads: dict[str, Thread] = Field(default_factory=dict)
    canon: list[CanonFact] = Field(default_factory=list)
    corrections: list[Correction] = Field(default_factory=list)  # fixes to imported data
    # dice, characters, alerts
    rolls: dict[str, Roll] = Field(default_factory=dict)
    characters: dict[str, Character] = Field(default_factory=dict)
    alerts: dict[str, Alert] = Field(default_factory=dict)
    # avatar mode
    avatar_id: str | None = None
    companions: dict[str, Companion] = Field(default_factory=dict)
    clock: dict[str, int] = Field(default_factory=dict)      # elapsed per time unit
    timers: dict[str, Timer] = Field(default_factory=dict)
    # memory
    chapter_recaps: list[str] = Field(default_factory=list)
    campaign_summary: str | None = None

    def place(self, pid: str) -> PlaceState:
        return self.places.setdefault(pid, PlaceState())

    def link(self, lid: str) -> LinkState:
        return self.links.setdefault(lid, LinkState())

    def entity(self, eid: str) -> EntityState:
        return self.entities.setdefault(eid, EntityState())

    def companion(self, cid: str) -> Companion:
        return self.companions.setdefault(cid, Companion(character_id=cid))


Reducer = Callable[[CampaignState | None, Event], CampaignState]
REDUCERS: dict[str, Reducer] = {}


def reducer(event_type: str) -> Callable[[Reducer], Reducer]:
    def register(fn: Reducer) -> Reducer:
        REDUCERS[event_type] = fn
        return fn

    return register


@reducer("campaign_created")
def _campaign_created(state: CampaignState | None, event: Event) -> CampaignState:
    if state is not None:
        raise Refusal("This campaign already exists.")
    return CampaignState(
        campaign_id=event.data["campaign_id"],
        name=event.data["name"],
        created_at=event.t,
        settings=CampaignSettings.model_validate(event.data.get("settings", {})),
    )


@reducer("setting_changed")
def _setting_changed(state: CampaignState | None, event: Event) -> CampaignState:
    assert state is not None
    key, value = event.data["key"], event.data["value"]
    state.settings = validate_setting(state.settings, key, value)
    return state


# -- world play reducers: they only apply; GameMaster validates before appending ----------

NOT_ACTIVITY = {"campaign_created", "setting_changed", "party_placed", "party_moved",
                "chapter_closed", "place_summary", "character_begun", "character_imported",
                "character_field_set", "character_finalized", "rolled", "time_advanced",
                "timer_added", "timer_removed", "canon_recorded", "fact_proposed",
                "alert_raised", "alert_resolved", "thread_created", "thread_updated",
                "questline_created", "questline_advanced", "npc_memory", "intent",
                "world_corrected", "corrections_promoted", "avatar_set", "companion_set"}


def _simple(event_type: str, apply: Callable[[CampaignState, dict[str, Any], Event], None]):
    @reducer(event_type)
    def _fn(state: CampaignState | None, event: Event) -> CampaignState:
        assert state is not None
        apply(state, event.data, event)
        return state

    return _fn


def _placed(st: CampaignState, d: dict, e: Event) -> None:
    st.current_place = d["place"]
    st.place(d["place"]).visited = True
    st.activity_since_arrival = 0


def _moved(st: CampaignState, d: dict, e: Event) -> None:
    if d.get("leaving_summary"):
        st.place(d["from"]).summary = d["leaving_summary"]
    _placed(st, {"place": d["to"]}, e)


def _detail(st: CampaignState, d: dict, e: Event) -> None:
    revealed = st.place(d["place"]).revealed_details
    if d["index"] not in revealed:
        revealed.append(d["index"])


def _found(st: CampaignState, d: dict, e: Event) -> None:
    kind, target = d["target_kind"], d["target"]
    {"place": st.place, "link": st.link, "entity": st.entity}[kind](target).found = True


def _link_state(st: CampaignState, d: dict, e: Event) -> None:
    st.link(d["link"]).state = d["state"]


def _set_entity(field: str):
    def apply(st: CampaignState, d: dict, e: Event) -> None:
        setattr(st.entity(d["entity"]), field, d[field if field != "location" else "to"])
    return apply


def _entity_number(st: CampaignState, d: dict, e: Event) -> None:
    st.entity(d["entity"]).current[d["field"]] = d["value"]


def _world_corrected(st: CampaignState, d: dict, e: Event) -> None:
    st.corrections.append(Correction(event_id=e.id, kind=d["kind"], target=d["target"],
                                     changes=d["changes"], reason=e.reason or "",
                                     ref=d.get("ref")))


def _corrections_promoted(st: CampaignState, d: dict, e: Event) -> None:
    for c in st.corrections:
        if c.event_id in d["events"]:
            c.promoted = True


def _entity_text(st: CampaignState, d: dict, e: Event) -> None:
    st.created_entities[d["entity"]].data[d["field"]] = d["value"]


def _name_learned(st: CampaignState, d: dict, e: Event) -> None:
    st.entity(d["entity"]).name_known = True


def _knowledge(st: CampaignState, d: dict, e: Event) -> None:
    revealed = st.entity(d["entity"]).revealed
    if d["index"] not in revealed:
        revealed.append(d["index"])


def _memory(st: CampaignState, d: dict, e: Event) -> None:
    st.entity(d["entity"]).memories.append(d["memory"])


def _created(field: str, key: str):
    def apply(st: CampaignState, d: dict, e: Event) -> None:
        item = d[key]
        getattr(st, field)[item["id"]] = Creation(event_id=e.id, author=d.get("author", "gm"),
                                                 data=item)
    return apply


def _quest_advanced(st: CampaignState, d: dict, e: Event) -> None:
    q = st.quests.setdefault(d["questline"], QuestState())
    if d.get("stage") is not None:
        if d["stage"] not in q.done:
            q.done.append(d["stage"])
    elif d.get("stage_done"):
        nxt = next((i for i in range(len(q.done) + 1) if i not in q.done), len(q.done))
        q.done.append(nxt)
    q.stages_done = len(q.done)
    if d.get("known_to_party"):
        q.known_to_party = True
    q.log.append(f"{d.get('by', 'unknown')}: {d['note']}")


def _thread_created(st: CampaignState, d: dict, e: Event) -> None:
    thread = Thread.model_validate(d["thread"])
    st.threads[thread.id] = thread


def _thread_updated(st: CampaignState, d: dict, e: Event) -> None:
    t = st.threads[d["thread"]]
    if d.get("status"):
        t.status = d["status"]
    known = d.get("known")
    if isinstance(known, list):          # accept lists too (older logs recorded them)
        t.known.extend(str(k) for k in known if str(k).strip())
    elif known:
        t.known.append(str(known))
    if d.get("note"):
        t.notes.append(d["note"])
    for i in d.get("involved", []):
        if i not in t.involved:
            t.involved.append(i)


def _canon(st: CampaignState, d: dict, e: Event) -> None:
    st.canon.append(CanonFact(event_id=e.id, fact=d["fact"], about=d.get("about", []),
                              author=d.get("author", "gm"), improvised=d.get("improvised", False)))


def _place_summary(st: CampaignState, d: dict, e: Event) -> None:
    st.place(d["place"]).summary = d["summary"]


def _chapter_closed(st: CampaignState, d: dict, e: Event) -> None:
    st.chapter_recaps.append(d["recap"])
    if d.get("campaign_summary"):
        st.campaign_summary = d["campaign_summary"]
    st.chapter += 1
    st.events_this_chapter = 0
    st.activity_since_arrival = 0  # the recap covers what happened here


def _rolled(st: CampaignState, d: dict, e: Event) -> None:
    roll = Roll.model_validate(d)
    st.rolls[roll.roll_id] = roll
    if d.get("supersedes"):
        st.rolls[d["supersedes"]].superseded = True


def _character_put(st: CampaignState, d: dict, e: Event) -> None:
    ch = Character.model_validate(d["character"])
    st.characters[ch.id] = ch


def _character_field(st: CampaignState, d: dict, e: Event) -> None:
    ch = st.characters[d["character"]]
    ch.fields[d["field"]] = d["value"]
    if d.get("provenance"):
        ch.provenance[d["field"]] = d["provenance"]


def _character_finalized(st: CampaignState, d: dict, e: Event) -> None:
    st.characters[d["character"]].status = "active"


def _character_updated(st: CampaignState, d: dict, e: Event) -> None:
    ch = st.characters[d["character"]]
    ch.fields = d["fields"]
    ch.conditions = [Condition.model_validate(c) for c in d["conditions"]]
    if d.get("status"):
        ch.status = d["status"]


def _timer_added(st: CampaignState, d: dict, e: Event) -> None:
    timer = Timer.model_validate(d["timer"])
    st.timers[timer.id] = timer


def _timer_removed(st: CampaignState, d: dict, e: Event) -> None:
    st.timers[d["timer"]].active = False


def _time_advanced(st: CampaignState, d: dict, e: Event) -> None:
    st.clock[d["unit"]] = st.clock.get(d["unit"], 0) + d["amount"]


def _alert_raised(st: CampaignState, d: dict, e: Event) -> None:
    st.alerts[d["id"]] = Alert(id=d["id"], text=d["text"])


def _alert_resolved(st: CampaignState, d: dict, e: Event) -> None:
    alert = st.alerts[d["id"]]
    alert.open = False
    alert.outcome = d["outcome"]


def _avatar_set(st: CampaignState, d: dict, e: Event) -> None:
    st.avatar_id = d["character"]


def _companion_set(st: CampaignState, d: dict, e: Event) -> None:
    c = st.companion(d["character"])
    c.profile.update(d.get("profile") or {})
    for key in ("loyalty", "loyalty_rule", "mood", "goal", "goal_hidden"):
        if d.get(key) is not None:
            setattr(c, key, d[key])
    c.knows.extend(d.get("knows") or [])


def _companion_entry(kind: str):
    def apply(st: CampaignState, d: dict, e: Event) -> None:
        c = st.companion(d["character"])
        if kind == "loyalty":
            c.loyalty = d["loyalty"]
        c.history.append(CompanionEntry(event_id=e.id, kind=kind, text=d["text"],
                                        roll_id=e.roll_id))
    return apply


for _type, _apply in {
    "avatar_set": _avatar_set, "companion_set": _companion_set,
    "companion_asked": _companion_entry("asked"),
    "companion_decided": _companion_entry("decided"),
    "companion_intent": _companion_entry("intent"),
    "loyalty_changed": _companion_entry("loyalty"),
    "rolled": _rolled, "character_begun": _character_put, "character_imported": _character_put,
    "character_field_set": _character_field, "character_finalized": _character_finalized,
    "character_updated": _character_updated, "alert_raised": _alert_raised,
    "alert_resolved": _alert_resolved, "timer_added": _timer_added,
    "timer_removed": _timer_removed, "time_advanced": _time_advanced,

    "party_placed": _placed, "party_moved": _moved, "detail_revealed": _detail,
    "hidden_found": _found, "link_state": _link_state,
    "entity_status": _set_entity("status"), "entity_moved": _set_entity("location"),
    "attitude": _set_entity("attitude"), "intent": _set_entity("intent"),
    "item_moved": _set_entity("location"),
    "name_learned": _name_learned, "entity_updated": _entity_number,
    "entity_text": _entity_text, "world_corrected": _world_corrected,
    "corrections_promoted": _corrections_promoted, "knowledge_revealed": _knowledge, "npc_memory": _memory,
    "place_created": _created("created_places", "place"),
    "link_created": _created("created_links", "link"),
    "entity_created": _created("created_entities", "entity"),
    "questline_created": _created("created_questlines", "questline"),
    "questline_advanced": _quest_advanced, "thread_created": _thread_created,
    "thread_updated": _thread_updated, "canon_recorded": _canon, "fact_proposed": _canon,
    "place_summary": _place_summary, "chapter_closed": _chapter_closed,
}.items():
    _simple(_type, _apply)


def apply_event(state: CampaignState | None, event: Event) -> CampaignState:
    fn = REDUCERS.get(event.type)
    if fn is None:
        raise ValueError(f"no reducer for event type {event.type!r}")
    new = fn(state, event)
    if event.roll_id:
        roll = new.rolls.get(event.roll_id)
        if roll is None:
            raise Refusal(f"Roll {event.roll_id} doesn't exist (or was retconned).")
        if roll.used_by and roll.used_by != event.id:
            raise Refusal(f"Roll {event.roll_id} was already used by {roll.used_by}.")
        roll.used_by = event.id
    if event.type not in NOT_ACTIVITY:
        new.activity_since_arrival += 1
    if event.type not in ("chapter_closed", "rolled") and event.type not in NOT_ACTIVITY:
        new.events_this_chapter += 1
    new.last_event_id = event.id
    return new


def validate_setting(settings: CampaignSettings, key: str, value: Any) -> CampaignSettings:
    if key not in SETTING_KEYS:
        raise Refusal(f"'{key}' is not a campaign setting.",
                      f"Settings are: {', '.join(SETTING_KEYS)}.")
    try:
        return CampaignSettings.model_validate({**settings.model_dump(), key: value})
    except ValidationError as exc:
        allowed = _allowed_values(key)
        raise Refusal(f"'{value}' is not a valid value for {key}.",
                      f"Allowed: {allowed}." if allowed else str(exc.errors()[0]["msg"])) from exc


def _allowed_values(key: str) -> str | None:
    annotation = CampaignSettings.model_fields[key].annotation
    args = getattr(annotation, "__args__", None)
    if args and all(isinstance(a, str) for a in args):
        return ", ".join(args)
    return None


def fold(events: list[Event]) -> CampaignState:
    """Rebuild state from events. Retconned events are skipped; nothing is ever deleted."""
    retconned = {e.data["target"] for e in events if e.type == "retcon"}
    state: CampaignState | None = None
    for event in events:
        if event.id in retconned:
            continue
        if event.type != "retcon":
            state = apply_event(state, event)
        if state is None:
            raise ValueError("event log does not start with campaign_created")
        state.last_event_id = event.id
    if state is None:
        raise ValueError("empty event log")
    return state


def check_state(state: CampaignState) -> None:
    """Round-trip the state through validation, so nothing that can't be reloaded is ever
    written to the event log."""
    try:
        CampaignState.model_validate(state.model_dump(mode="json"))
    except ValidationError as exc:
        err = exc.errors()[0]
        where = ".".join(str(p) for p in err["loc"])
        raise Refusal(f"That change would leave the campaign unreadable ({where}: {err['msg']}).",
                      "Check the argument types against the tool description.") from exc


def retconned_ids(events: list[Event]) -> set[str]:
    return {e.data["target"] for e in events if e.type == "retcon"}


class Campaigns:
    """Reads and writes campaigns in the library. All changes go through append()."""

    def __init__(self, library: Library):
        self.library = library

    # -- paths ---------------------------------------------------------------
    def _dir(self, campaign_id: str) -> Path:
        return self.library.dir("campaigns", campaign_id)

    def _log(self, campaign_id: str) -> EventLog:
        return EventLog(self._dir(campaign_id) / "events.jsonl")

    def _require(self, campaign_id: str) -> Path:
        path = self._dir(campaign_id)
        if not (path / "events.jsonl").exists():
            raise Refusal(f"No campaign '{campaign_id}'.",
                          "Call open_table with no campaign_id to list campaigns.")
        return path

    # -- reading -------------------------------------------------------------
    def list(self) -> list[tuple[str, str]]:
        out = []
        for cid in self.library.list_ids("campaigns"):
            manifest = self._dir(cid) / "campaign.json"
            if manifest.exists():
                out.append((cid, read_json(manifest).get("name", cid)))
        return out

    def next_number(self, campaign_id: str) -> str:
        """The number the next event will get: unique forever, even across retcons."""
        return self._log(campaign_id).next_id()[3:]

    def events(self, campaign_id: str) -> list[Event]:
        self._require(campaign_id)
        return self._log(campaign_id).read_all()

    def load(self, campaign_id: str) -> CampaignState:
        path = self._require(campaign_id)
        log = self._log(campaign_id)
        snapshot_path = path / "snapshot.json"
        if snapshot_path.exists():
            snap = read_json(snapshot_path)
            if snap.get("event_count") == log.count() and \
                    snap.get("state_version") == STATE_VERSION:
                return CampaignState.model_validate(snap["state"])
        state = fold(log.read_all())
        self._write_snapshot(campaign_id, state, log.count())
        return state

    # -- writing -------------------------------------------------------------
    def create(self, name: str, settings: dict[str, Any] | None = None) -> CampaignState:
        name = (name or "").strip()
        if not name:
            raise Refusal("A campaign needs a name.")
        parsed = CampaignSettings()
        for key, value in (settings or {}).items():
            parsed = validate_setting(parsed, key, value)
        self._check_references(parsed)
        campaign_id = self.library.new_id("campaigns", name)
        path = self._dir(campaign_id)
        path.mkdir(parents=True)
        event = Event(id="ev_000001", type="campaign_created", actor="system",
                      data={"campaign_id": campaign_id, "name": name,
                            "settings": parsed.model_dump()})
        state = fold([event])
        self._log(campaign_id).append(event)
        write_json_atomic(path / "campaign.json",
                          {"id": campaign_id, "name": name, "created_at": event.t.isoformat()})
        self._write_snapshot(campaign_id, state, 1)
        return state

    def append(self, campaign_id: str, event_type: str, data: dict[str, Any], *,
               reason: str | None = None, actor: str = "gm",
               roll_id: str | None = None) -> tuple[Event, CampaignState]:
        """Validate a change against current state, then record it. Refusals change nothing."""
        if event_type in ("campaign_created", "retcon"):
            raise ValueError(f"{event_type} events are written by their own methods")
        state = self.load(campaign_id)
        log = self._log(campaign_id)
        event = Event(id=log.next_id(), type=event_type, actor=actor, data=data,
                      reason=reason, roll_id=roll_id, chapter=state.chapter)
        new_state = apply_event(state.model_copy(deep=True), event)
        check_state(new_state)
        if event_type == "setting_changed":
            self._check_references(new_state.settings)
        log.append(event)
        self._write_snapshot(campaign_id, new_state, log.count())
        return event, new_state

    def retcon(self, campaign_id: str, target: str, reason: str) -> tuple[Event, CampaignState]:
        if not (reason or "").strip():
            raise Refusal("A retcon needs a reason.", "Say what was wrong and why it is undone.")
        events = self.events(campaign_id)
        by_id = {e.id: e for e in events}
        if target not in by_id:
            raise Refusal(f"No event '{target}' in this campaign.",
                          "Use history to find the event id.")
        if by_id[target].type == "campaign_created":
            raise Refusal("The campaign's creation can't be retconned.")
        if by_id[target].type == "rolled":
            raise Refusal("Rolls stand once made, so dice can't be fished for.",
                          "If a roll shouldn't apply, don't use it; retcon what used it instead.")
        if by_id[target].type == "retcon":
            raise Refusal("A retcon can't itself be retconned.",
                          "Record the change again instead.")
        if target in retconned_ids(events):
            raise Refusal(f"{target} is already retconned.")
        state = self.load(campaign_id)
        log = self._log(campaign_id)
        event = Event(id=log.next_id(), type="retcon", data={"target": target},
                      reason=reason.strip(), chapter=state.chapter)
        try:
            new_state = fold(events + [event])
        except (Refusal, KeyError) as exc:
            why = exc.reason if isinstance(exc, Refusal) else f"they refer to {exc}"
            raise Refusal(f"Undoing {target} would make later events invalid: {why}",
                          "Retcon the later events that depend on it first.") from exc
        log.append(event)
        self._write_snapshot(campaign_id, new_state, log.count())
        return event, new_state

    def append_transcript(self, campaign_id: str, record: dict[str, Any]) -> None:
        path = self._require(campaign_id) / "transcript.jsonl"
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")

    # -- helpers -------------------------------------------------------------
    def _write_snapshot(self, campaign_id: str, state: CampaignState, count: int) -> None:
        write_json_atomic(self._dir(campaign_id) / "snapshot.json",
                          {"event_count": count, "state_version": STATE_VERSION,
                           "state": state.model_dump(mode="json")})

    def _check_references(self, settings: CampaignSettings) -> None:
        for kind, value in (("worlds", settings.world_id), ("rulesets", settings.ruleset_id)):
            if value is not None and not self.library.exists(kind, value):
                raise Refusal(f"No {kind[:-1]} '{value}' in the library.",
                              f"Import one first, or leave {kind[:-1]}_id empty for now.")


def now() -> datetime:
    return datetime.now(timezone.utc)
