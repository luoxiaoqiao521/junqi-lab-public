"""Export only numerical LightGBM splits. Generated weights are local assets."""
from bridge import CLASSES
from intake import require


def flatten(tree, nodes, width):
    index = len(nodes)
    nodes.append(None)
    if "leaf_value" in tree:
        nodes[index] = (-1, 0, 0, tree["leaf_value"])
    else:
        require(tree["decision_type"] == "<=" and tree["missing_type"] in ("None", "NaN")
                and 0 <= tree["split_feature"] < width, "unsupported split")
        left = flatten(tree["left_child"], nodes, width)
        right = flatten(tree["right_child"], nodes, width)
        nodes[index] = (tree["split_feature"], left, right, tree["threshold"])
    return index


def emit(out, kind, name, values):
    out.write(f"inline constexpr {kind} {name}[]={{\n")
    for row in values:
        out.write("{"+",".join(map(str, row))+"},\n")
    out.write("};\n")


def export(path, models, temperatures, maps, alpha):
    with path.open("x", encoding="ascii", newline="\n") as out:
        out.write('#pragma once\n#include "package.h"\nnamespace bd3::weights {\n')
        forests, curves = [], []
        for h, model in enumerate(models):
            dump = model.dump_model()
            width, k = model.num_feature(), CLASSES[h]
            require(dump["num_tree_per_iteration"] == k and not dump["average_output"], "tree order")
            nodes = []
            roots = [flatten(t["tree_structure"], nodes, width) for t in dump["tree_info"]]
            require(len(roots) == 40*k, "tree count")
            emit(out, "Node", f"nodes{h}", nodes)
            emit(out, "int", f"roots{h}", [(v,) for v in roots])
            forests.append((f"nodes{h}", f"roots{h}", len(roots), width, temperatures[h]))
        emit(out, "Forest", "forests", forests)
        for i, ((mode, h, band), curve) in enumerate(sorted(maps.items())):
            n = len(curve.get("x", []))
            if n:
                emit(out, "Knot", f"curve{i}", zip(curve["x"], curve["y"], strict=True))
            curves.append((int(mode == "dark"), h, band, curve.get("scale", 0.), n,
                           f"curve{i}" if n else "nullptr"))
        emit(out, "Curve", "curves", curves)
        out.write(f"inline constexpr Model learned{{forests,curves,{len(curves)},{alpha}}};\n}}\n")
