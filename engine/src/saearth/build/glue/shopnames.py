"""Real names on generic businesses and fronts for every matched shop in the map build
(``saearth.generate.shopnames``; docs/spikes/35-road-signs-and-names.md).

The business stage (``bizfronts``) resolves the picks; this module adds the matched
shops that are not picks (front and sign, no door), gives every site whose service shows
real names the place's own name as its board, draws those boards, and finds sign fronts
for buildings ``road_fronts`` gives none (a mall behind its car park). Writes no file.
"""

from __future__ import annotations

import dataclasses
from typing import Any

NAME_PREFIX = "svcn_"
"""Texture names of the boards with real names (``svc``: night colours keep them lit)."""
NAME_W, NAME_H = 256, 64


def add_front_only(  # type: ignore[no-untyped-def]
    plan, map_entry, roofed, *, enabled: bool = True, real_names: bool = True, door_services=None
):
    """Extend ``plan.sites`` with the matched shops that are not picks and set each
    site's board look (a real name where the service shows one, or where the shop has
    no door: ``door_services`` are the services the build gives doors to, None for
    all). Returns (the sites, note). ``plan.names`` and ``plan.site_sources`` are filled
    for the name signs."""
    from saearth.api.services import service_state
    from saearth.generate import buildings as gbuildings
    from saearth.generate.shopnames import NO_BOARD, board_look, front_only_sites
    from saearth.text.shape import clean_name

    plan.names = {}
    plan.site_sources = {}
    plan.front_only_left = {}
    if map_entry is None or plan.table is None:
        return list(plan.sites), "matched shops: no library map"
    try:
        state = service_state(map_entry)
    except Exception as exc:  # no scan yet: picks only
        return list(plan.sites), f"matched shops: no candidate layer ({exc})"
    for p, _rule, _door in plan.resolved:
        c = p.candidate
        if c is None:
            continue
        name = clean_name(c.name)
        if name is not None:
            plan.names[p.id] = name
        plan.site_sources[p.id] = tuple(sorted(set(c.sources) | {c.feature}))
    added: tuple[Any, ...] = ()
    if enabled:
        from saearth.build.glue import services

        # This build's picks: a pick replaced for want of an entrance is a matched
        # shop like any other that is not picked (``services.settle_entrances``).
        picked = {p.id for sel in services.selection(state).services for p in sel.picks}
        # Mapped fuel stations that are not picks are built as stations by the business
        # stage, with every candidate of the station (docs/spikes/75).
        from saearth.build.glue import fuelglue

        picked |= {m for s in fuelglue.stations(map_entry)[0] for m in s.members}
        res = front_only_sites(
            list(state.labels),
            state.candidates,
            picked,
            plan.table,
            plan.styles,
            # A roof on posts carries no front (docs/spikes/47).
            {b.id for b in roofed if not gbuildings.roof_only(b)},
            {s.building for s in plan.sites},
        )
        added = res.sites
        plan.names.update(res.names)
        plan.site_sources.update(res.sources)
        plan.front_only_left = res.left_out
    sites = []
    for s in list(plan.sites) + list(added):
        # Without real names a shop that cannot be entered still shows no game brand.
        look = board_look(s, plan.names if real_names else {}, door_services, plan.table)
        sites.append(dataclasses.replace(s, look=look) if look else s)
    plan.sites = sites
    plan.unentered = {
        s.pick_id
        for s in sites
        if s.front_only or (door_services is not None and s.service not in door_services)
    }
    by_service: dict[str, int] = {}
    for s in added:
        by_service[s.service] = by_service.get(s.service, 0) + 1
    named = sum(1 for s in sites if s.look and s.look != NO_BOARD)
    no_board = sum(1 for s in sites if s.look == NO_BOARD)
    chains_named = sum(1 for s in sites if s.look and s.look != NO_BOARD and s.rule.names != "real")
    note = (
        f"matched shops: {len(added)} fronts without a door {dict(sorted(by_service.items()))}"
        f"; left out {plan.front_only_left}; {named} of {len(sites)} boards show the place's "
        f"own name ({sum(1 for s in sites if s.rule.names == 'real')} sites of real-name services, "
        f"{chains_named} chain-style shops without a door); {no_board} without an entrance "
        "or a name have no board (no game sign)"
    )
    return sites, note


def name_textures(plan, fonts, textures: list, looks: dict) -> int:  # type: ignore[no-untyped-def]
    """Draw a board per real name used by a site (service colours, light text) into
    ``textures`` and ``looks`` (key ``name:<name>``). Returns the number drawn."""
    from saearth.generate.signboards import BoardStyle, draw_board, fit_name
    from saearth.writers.txd import Texture

    wanted: dict[str, Any] = {}
    for s in plan.sites:
        if s.look and s.look.startswith("name:") and s.look not in wanted:
            wanted[s.look] = s.rule
    from saearth.generate.signtext import font_can_draw, sign_name

    can_draw = font_can_draw(fonts)
    stand_ins: dict[str, int] = {}
    drawn = 0
    for k, key in enumerate(sorted(wanted)):
        rule = wanted[key]
        # A name in a script no bundled font draws: romanized where that is simple,
        # else the rule's own board (spike 40; candidates carry no name:en tags).
        name, source = sign_name(key[len("name:") :], {}, can_draw)
        if source != "name":
            stand_ins[source] = stand_ins.get(source, 0) + 1
        if name is None:
            continue
        bg = rule.awning or (40, 40, 44)
        style = BoardStyle("name", bg, (250, 248, 240), (235, 235, 230))
        fit = fit_name(name, fonts, NAME_W / NAME_H)
        if fit is None:
            continue
        tex = f"{NAME_PREFIX}{k}"
        img = draw_board(fit, style, fonts, NAME_W, NAME_H)
        textures.append(Texture(tex, NAME_W, NAME_H, img.tobytes()))
        looks[key] = (tex, NAME_W / NAME_H)
        drawn += 1
    # Sites whose name could not be drawn fall back to the rule's own board, unless
    # that board is a game sign on a shop that cannot be entered: then none.
    from saearth.generate.shopnames import NO_BOARD

    unentered = getattr(plan, "unentered", set())

    def fallback(s):  # type: ignore[no-untyped-def]
        if getattr(s, "pick_id", None) not in unentered:
            return None
        game_board = s.rule.sign is not None or s.rule.names != "real"
        return NO_BOARD if game_board else None

    plan.sites = [
        dataclasses.replace(s, look=fallback(s))
        if s.look and s.look != NO_BOARD and s.look not in looks
        else s
        for s in plan.sites
    ]
    plan.name_stand_ins = dict(sorted(stand_ins.items()))
    return drawn


def fronts_with_sign_fronts(fronts, roofed, road_graph, prop_features):  # type: ignore[no-untyped-def]
    """``fronts`` (the facades' street fronts) plus a sign front for every drawn
    building that has none (``shopnames.sign_fronts``), and the count added."""
    from saearth.generate.shopnames import sign_fronts

    parking = []
    if prop_features is not None:
        parking = [a.rings for a in prop_features.areas_of("parking")]
    extra = sign_fronts(roofed, road_graph, fronts, parking)
    merged = dict(fronts)
    merged.update(extra)
    return merged, len(extra)


def style_fronts(plan, merged) -> None:  # type: ignore[no-untyped-def]
    """Record the sign fronts of the business sites' buildings for the facades' style
    hook (a shopfront on the wall the board is on)."""
    plan.extra_fronts = {
        s.building: merged[s.building].direction for s in plan.sites if s.building in merged
    }


def sign_skips(plan, roofed, big_area: float):  # type: ignore[no-untyped-def]
    """(buildings whose name boards the business front replaces, places whose board the
    front is, reserved wall intervals). A large building (``big_area`` and up: a mall or
    a block of units) keeps its other tenants' boards; only the site's own places are
    left out and its fascia's stretch of wall is kept free. A big store
    (``bigbox``) keeps every place's board, its own name on its raised section."""
    from saearth.generate.buildings import rule_class

    area = {b.id: float(b.area_m2) for b in roofed}
    store = {b.id for b in roofed if rule_class(b) == "bigbox"}
    skip_b: set[str] = set()
    skip_p: set[str] = set()
    reserved: dict[str, tuple[float, float]] = {}
    fascia = getattr(plan, "fascia", {})
    for s in plan.sites:
        if s.building in store:
            # A big store keeps its places' boards: its own name goes on the raised
            # section over its main door (docs/spikes/99), whatever business stands in
            # it or matched it.
            if s.building in fascia:
                reserved[s.building] = fascia[s.building]
        elif area.get(s.building, 0.0) >= big_area:
            skip_p.update(getattr(plan, "site_sources", {}).get(s.pick_id, ()))
            if s.building in fascia:
                reserved[s.building] = fascia[s.building]
        else:
            skip_b.add(s.building)
    return frozenset(skip_b), frozenset(skip_p), reserved


def parking_features(prop_raw, frame, extent):  # type: ignore[no-untyped-def]
    """The map's car parks (``PropFeatures``) for the sign fronts, or None."""
    from saearth.generate import props as gprops

    try:
        return gprops.build_prop_features(prop_raw, frame, extent)
    except Exception:  # no prop data: roads only
        return None


def big_area(preset_name: str) -> float:
    """The preset's ``sign rule big_area`` (a large building keeps its tenants' boards)."""
    from saearth.build.glue.bizfronts import _preset_text
    from saearth.generate.signs import parse_sign_rules

    return float(parse_sign_rules(_preset_text(preset_name)).big_area)
