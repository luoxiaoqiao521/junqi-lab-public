"""Export a LightGBM multiclass booster to the HV3 belief binary (see belief3.h Multi)."""
import struct
import sys
import lightgbm as lgb


def flatten(tree, nodes):
    idx = len(nodes)
    nodes.append(None)
    if "leaf_value" in tree:
        nodes[idx] = (-1, 0, 0, tree["leaf_value"])
    else:
        if tree["decision_type"] != "<=" or tree["missing_type"] not in ("None", "NaN"):
            raise ValueError("unsupported split")
        left = flatten(tree["left_child"], nodes)
        right = flatten(tree["right_child"], nodes)
        nodes[idx] = (tree["split_feature"], left, right, tree["threshold"])
    return idx


def main(src, dst):
    model = lgb.Booster(model_file=src)
    dump = model.dump_model()
    nodes = []
    roots = [flatten(t["tree_structure"], nodes) for t in dump["tree_info"]]
    with open(dst, "xb") as f:
        f.write(struct.pack("<iiiii", 0x33564842, dump["num_class"], model.num_feature(), len(roots), len(nodes)))
        for r in roots:
            f.write(struct.pack("<i", r))
        for n in nodes:
            f.write(struct.pack("<iiid", *n))
    print(len(roots), len(nodes))


if __name__ == "__main__":
    main(*sys.argv[1:])
