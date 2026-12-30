"""Trusted fixture for one cold-start drawing. No production placement or selector."""
from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import tempfile
from time import perf_counter
from xml.etree.ElementTree import fromstring

from n2s_judge.evidence import check, digest, packed
from n2s_rsi import solver
from .program import evaluate

SECONDS = 60
FLAGS = "NETLIST2SCHEMATIC_RSI_"


@contextmanager
def foundation():
    """Use the basic router with exact clearance arithmetic and a local spatial index."""
    saved = {k: v for k, v in os.environ.items() if k.startswith(FLAGS)}
    try:
        for key in saved:
            del os.environ[key]
        os.environ.update({FLAGS + "DEFAULTS": "off", FLAGS + "CLEARANCE": "direct",
                           FLAGS + "SEARCH_INDEX": "local"})
        yield
    finally:
        for key in tuple(os.environ):
            if key.startswith(FLAGS):
                del os.environ[key]
        os.environ.update(saved)


def circuit(path, cell):
    from netlist2schematic.netlist.netlist_core import parse_netlist, to_document
    from netlist2schematic.layout import place_and_route as par

    doc = to_document(parse_netlist(path, cell=cell))
    comps, nets = doc['components'], doc['nets']
    index = {c['id']: i for i, c in enumerate(comps)}
    check(1 <= len(index) == len(comps), 'missing or duplicate components')
    ids = {net: i for i, net in enumerate(nets)}
    parts = []
    for comp in comps:
        sym = par.geometry_symbol(comp)
        options = par.GEO_DOC[sym]['orientations']
        variants = []
        for option in options:
            pins = {p["name"]: p for p in option["pins"]}
            variants.append([
                dict(pin=name, net=ids[net], supply=par.power_marker_sym(net) or '',
                     dx=pins[name]['at']['x'], dy=pins[name]['at']['y'],
                     direction=pins[name]['direction'])
                for name, net in comp['nodes'].items()
            ])
        parts.append(dict(kind=comp['symbol'], variants=variants))
    return comps, nets, index, parts


def placement(comps, poses):
    from netlist2schematic.layout import place_and_route as par

    class Placed(par.Placement):
        presentation_style = "clean"

        def __init__(self):
            self.comps = comps
            self.fixed = set(range(len(comps)))
            self.orient = [row[2] for row in poses]
            self.column_x = sorted({row[0] for row in poses})
            self.row_y = sorted({row[1] for row in poses})
            self.cell_of = [(self.row_y.index(y), self.column_x.index(x)) for x, y, _ in poses]
            self.comp_at = {pos: i for i, pos in enumerate(self.cell_of)}
            check(len(self.comp_at) == len(comps), 'coincident symbols')
            self.row_of = [r for r, _ in self.cell_of]
            self.cols = len(self.column_x)
            for i, q in enumerate(self.orient):
                check(0 <= q < self.n_orients(i), 'orientation out of range')

    check(type(poses) is list and len(comps) == len(poses) and all(
        type(row) is list and len(row) == 3 and all(type(n) is int and abs(n) <= 10000 for n in row)
        and row[0] % 2 == row[1] % 2 == 0 for row in poses), 'expected one grid pose per symbol')
    return Placed()


def observation(parts, poses, nets, routed, metrics):
    from netlist2schematic.layout import place_and_route as par

    devices = []
    for p, (x, y, q) in zip(parts, poses, strict=True):
        pins = [dict(pin=t["pin"], x=x+t["dx"], y=y+t["dy"], direction=t["direction"],
                     net=t["net"], supply=t["supply"]) for t in p["variants"][q]]
        devices.append(dict(kind=p['kind'], x=x, y=y, orientation=q, pins=pins))
    ids = {name: i for i, name in enumerate(nets)}
    segments = [
        dict(net=ids[name], x1=x1, x2=x2, y1=y1, y2=y2)
        for name, lines in routed for (x1, y1), (x2, y2) in lines
    ]
    return dict(length=metrics["wirelength"], crossings=metrics["crossings"], bends=metrics["bends"],
                connections=sum(max(0, len(terms)-1) for net, terms in nets.items()
                                if not par.power_marker_sym(net)), parts=devices, wires=segments)


def solve(source, cell, generator, *, replay=None, seconds=SECONDS):
    """Replay from original pins and saved geometry. Never trust a saved valid flag."""
    with foundation(), tempfile.TemporaryDirectory(prefix="paper-zero-") as folder:
        from netlist2schematic.layout import place_and_route as par
        from netlist2schematic.routing import sa_routing as router
        from .wiring import leads, connect
        from netlist2schematic.routing.routing_rules import RoutingOptions
        from netlist2schematic.rendering.presentation import configure_presentation
        from netlist2schematic.rendering.sa_render import render_svg

        start = perf_counter()
        deadline = start + seconds
        path = Path(folder)/'input.cir'
        path.write_bytes(source)
        comps, nets, idx, parts = circuit(path, cell)
        poses = evaluate(generator, 'place', parts)
        pl = placement(comps, poses)
        options = RoutingOptions(protect_supply_caps=True)
        configure_presentation(pl, path, cell, comps, nets, style='clean')
        # A reversed fixed supply pin must not send its lead through its symbol.
        # Derive the same connectors once for the validator and SVG renderer.
        pl.power_connections = leads(par, nets, pl, idx, options, deadline)
        if replay is None:
            routes = connect(par, nets, pl, idx, options, deadline)
        else:
            check(replay["source"] == digest(source) and replay["poses"] == poses, "different input or pose")
            routes = replay['routes']
        saved = json.loads(packed(routes))
        routes, metrics, proof = router.validate_final_routes(
            par, nets, pl, idx, saved, options=options, deadline=deadline)
        check(proof["valid"] and not proof['violations'] and not metrics["body_pen"] and not metrics["overlap"],
              "unverified geometry")
        target = Path(folder)/'output.svg'
        render_svg(par, pl, comps, nets, idx, routes, metrics, target, clean=True, validation=proof)
        image = target.read_bytes().replace(b'\r\n', b'\n')
        tree = fromstring(image)
        check(tree.tag.endswith("svg") and 'viewBox' in tree.attrib, 'bad rendering')
        painted = [t.get("data-component") for t in tree.iter() if "data-component" in t.attrib]
        check(sorted(painted) == sorted(idx), 'component lost in rendering')
        supplies = sorted(net for net, terms in nets.items() if par.power_marker_sym(net) for _ in terms)
        labelled = [t.get("data-power-net-label") for t in tree.iter() if "data-power-net-label" in t.attrib]
        check(sorted(labelled) == supplies, "supply marker lost in rendering")
        proof["supply_labels_checked"] = len(supplies)
        record = dict(source=digest(source), poses=poses, routes=saved,
                      observation=observation(parts, poses, nets, routes, metrics),
                      proof=proof, image=solver.encoded(image), sha=digest(image))
        if replay is not None:
            check(packed(record) == packed(replay), 'saved evidence does not reproduce')
        check(perf_counter() < deadline, 'case budget exhausted')
        return record
