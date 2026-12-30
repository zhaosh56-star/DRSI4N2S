"""Fixed electrical substrate. One layout, a bounded A* search, first feasible route.

The order of nets and the search resolution are not competing layouts. No
candidate is ranked here. Pin-, wire- and marker-clearance checks stay native.
"""
from __future__ import annotations

from math import ceil
from time import perf_counter

from netlist2schematic.routing import orthogonal_router as astar
from netlist2schematic.routing.directional_power import experimental_connections
from netlist2schematic.routing.routing_rules import build_scene
from netlist2schematic.routing.sa_routing import final_route, validate_final_routes, RoutingValidationError


def leads(par, nets, pl, index, options, deadline):
    custom = experimental_connections(par, nets, pl, index, options, enabled=True, deadline=deadline)
    if custom is not None:
        return custom
    terminals = [(n, c, p, index[c], par.power_marker_sym(n))
                 for n, pins in nets.items() if par.power_marker_sym(n) for c, p in pins]
    if not any(par.DIR_VEC[pl.pin_dir(i, p)][0] for _, _, p, i, _ in terminals):
        return None
    # A vertical shortcut directly at a side pin can put its marker on the
    # marker of the same symbol's lower pin. Always leave side pins outwards.
    step, halo = options.grid_step, options.halo
    records = []
    for net, name, pin, i, symbol in terminals:
        geom = par.GEO_DOC[symbol]["orientations"][0]
        marker, pad = geom["viewBoxAABB"], geom["pins"][0]
        sign = -par.DIR_VEC[pad["direction"]][1]
        x, y = pl.pin_world(i, pin)
        body = par.GEO_DOC[par.geometry_symbol(pl.comps[i])]["orientations"][pl.orient[i]]["viewBoxAABB"]
        cx, cy = pl.pos_of(i)
        edge = cy + body["y"] + (body["height"] if sign > 0 else 0)
        tip = marker["y"] - pad["at"]["y"] + (marker["height"] if sign < 0 else 0)
        end_y = sign * (step * ceil((sign * (edge - tip) + 2 * halo + step) / step))
        dx, dy = par.DIR_VEC[pl.pin_dir(i, pin)]
        points = [(x, y)]
        if dx:
            side = cx + body["x"] + (body["width"] if dx > 0 else 0)
            radius = max(abs(marker["x"]), abs(marker["x"] + marker["width"]))
            x = dx * (step * ceil((dx * side + radius + 2 * halo + step) / step))
            points.append((x, y))
        elif sign != dy:
            if symbol != 'vee-port':
                raise ValueError("opposing supply lead")
            from netlist2schematic.common.supply_markers import negative_connection
            records.append(negative_connection(par, pl, i, pin, net, halo=halo, grid_step=step))
            continue
        points.append((x, end_y))
        records.append(dict(component_id=name, pin=pin, net=net, symbol=symbol,
                            anchor=points[-1], segments=list(zip(points, points[1:]))))
    return records


def _orders(scene):
    priority = {net: astar._priority(scene, net) for net in scene.pins}
    seen = set()
    for key in (lambda n: priority[n], lambda n: priority[n][1:],
                lambda n: (-priority[n][0], -priority[n][1], n)):
        order = tuple(sorted(priority, key=key))
        if order not in seen:
            seen.add(order)
            yield order


def connect(par, nets, pl, index, options, deadline):
    scene = build_scene(par, nets, pl, index, options=options, deadline=deadline)
    # Thin only the graph. _find_path checks every edge in full and retries
    # omitted tracks if needed, with the same original state-expansion cap.
    gap = options.cross_clearance
    pitches = (gap, max(options.grid_step, gap - 2 * options.grid_step))
    pass_deadline = min(deadline, perf_counter() + 0.5 * max(0.0, deadline - perf_counter()))
    for order in _orders(scene):
        for pitch in dict.fromkeys(pitches):
            if perf_counter() >= pass_deadline:
                break
            occupied = {n: list(lines) for n, lines in scene.fixed_segments.items()}
            routes = []
            stats = dict(attempts=0, expanded_states=0, graph_nodes=0, track_sampling=dict(
                pitch=pitch, searches=0, broad_misses=0, dense_retries=0, dense_recoveries=0))
            try:
                for net in order:
                    route, _ = astar._route_net(scene, net, occupied, options.margins[0], (),
                                                 stats, deadline=pass_deadline)
                    if route is None:
                        break
                    occupied.setdefault(net, []).extend(route)
                    routes.append((net, route))
                else:
                    validate_final_routes(par, nets, pl, index, routes, options, deadline)
                    return routes
            except (RoutingValidationError, astar.RoutingFailure):
                continue
    return final_route(par, nets, pl, index, options=options, deadline=deadline)[0]
