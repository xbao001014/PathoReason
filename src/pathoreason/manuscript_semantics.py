"""Source-bound method and result checks for enrolled manuscript workflows."""
import ast
import csv
from decimal import Decimal, InvalidOperation
import hashlib
import io
import json
from pathlib import Path
import re
from .legacy import read_verified_file

SCHEMA = "pathoreason.manuscript-evidence/1"
ADAPTER = "linear-context-abmil/1"
ROOT = Path(__file__).resolve().parents[2]
BLOCK = re.compile(r"<!-- evidence:(method|results):start -->.*?<!-- evidence:\1:end -->", re.DOTALL)


def read_ref(root, reference):
    if not isinstance(reference, dict) or set(reference) != {"path", "sha256"}:
        raise ValueError("semantic_reference_invalid")
    if not isinstance(reference["path"], str) or not re.fullmatch(r"[a-f0-9]{64}", str(reference["sha256"])):
        raise ValueError("semantic_reference_invalid")
    try:
        return read_verified_file(root, reference["path"], reference["sha256"])
    except (ValueError, OSError) as exc:
        raise ValueError(f"semantic_source_changed: {reference['path']}") from exc


def _raw_round_values(root, contract, spec):
    """Re-read the frozen result CSV to get raw Decimal values per round/condition."""
    sources = contract.get("sources")
    if not isinstance(sources, dict) or "results" not in sources:
        raise ValueError("semantic_contract_sources_invalid")
    metrics = contract.get("metrics")
    raw_rows = {}
    rows = list(csv.DictReader(io.StringIO(read_ref(root, sources["results"]).decode("utf-8-sig"))))
    for row in rows:
        round_id = row.get("round")
        cid = row.get("condition")
        raw = {}
        for metric in metrics:
            raw[metric] = Decimal(row[metric])
        raw_rows.setdefault(round_id, {})[cid] = raw
    return raw_rows


def contract_ref(service, project):
    with service.store.connect() as db:
        state = service.manuscripts.get(db, project)
    ref = state.get("semantic_contract")
    blueprints = [p for p in state.get("approved", []) if p["request"]["gate"] == "blueprint"]
    if blueprints:
        artifacts = [m for m in blueprints[0]["materials"] if m["role"] == "semantic_contract"]
        if len(artifacts) > 1:
            raise ValueError("semantic_contract_ambiguous")
        if artifacts:
            art = service.store.artifact(artifacts[0]["artifact_id"], project)
            approved_ref = {"path": art["source_ref"]["resource_id"], "sha256": artifacts[0]["sha256"]}
            if ref and approved_ref != ref:
                raise ValueError("semantic_contract_scope_changed")
            ref = approved_ref
    return ref


def symbol(tree, qualified):
    nodes = tree.body
    for part in qualified.split("."):
        matches = [n for n in nodes if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == part]
        if len(matches) != 1:
            raise ValueError(f"semantic_source_symbol_missing: {qualified}")
        node, = matches
        nodes = node.body
    return node


def check_adapter(root, sources):
    """Match audited code structure without executing research code or importing torch."""
    registry = json.loads((ROOT / "config/manuscript-semantic-adapters.json").read_text())
    for role, expected in registry[ADAPTER]["symbols"].items():
        tree = ast.parse(read_ref(root, sources[role]).decode("utf-8-sig"))
        for name, digest in expected.items():
            actual = hashlib.sha256(ast.dump(symbol(tree, name), include_attributes=False).encode()).hexdigest()
            if actual != digest:
                raise ValueError(f"semantic_adapter_source_unsupported: {role} {name}")
    return registry[ADAPTER]


def _mode(recipe):
    if recipe.get("model") != "AB_MIL":
        raise ValueError("semantic_adapter_model_unsupported")
    architecture = recipe.get("architecture")
    if not architecture:
        return "scaled_removal" if recipe.get("feature_component") else "raw"
    modules = architecture.get("modules")
    if not isinstance(modules, list) or len(modules) != 1:
        raise ValueError("semantic_adapter_modules_unsupported")
    module = modules[0]
    if module.get("kind") != "linear_context_residual" or module.get("version") != 1:
        raise ValueError("semantic_adapter_modules_unsupported")
    return module.get("context_mode", "instance")


def _scale(recipe):
    expression = (recipe.get("feature_component") or {}).get("expression")
    if expression is None:
        return "1"
    tree = ast.parse(expression, mode="eval").body
    if (not isinstance(tree, ast.BinOp) or not isinstance(tree.op, ast.Mult)
        or not isinstance(tree.left, ast.Constant) or type(tree.left.value) not in (int, float)
        or not isinstance(tree.right, ast.Name) or tree.right.id != "x"):
        raise ValueError("semantic_feature_transform_unsupported")
    value = Decimal(str(tree.left.value))
    if not value.is_finite():
        raise ValueError("semantic_feature_transform_unsupported")
    return str(value)


def _block(name, body):
    return f"<!-- evidence:{name}:start -->\n{body}\n<!-- evidence:{name}:end -->"


def expected(root, reference):
    contract = json.loads(read_ref(root, reference))
    if not isinstance(contract,dict) or contract.get("schema_version") != SCHEMA or contract.get("adapter") != ADAPTER:
        raise ValueError("semantic_contract_unsupported")
    sources = contract.get("sources")
    required = {"plan", "architecture", "architecture_spec", "abmil", "outcome", "execution", "results", "feature"}
    if not isinstance(sources, dict) or set(sources) != required:
        raise ValueError("semantic_contract_sources_invalid")
    for ref in sources.values():
        read_ref(root, ref)
    adapter = check_adapter(root, sources)
    plan = json.loads(read_ref(root, sources["plan"]))
    task = plan.get("task", {})
    if task.get("family") != "regression" or len(task.get("targets", [])) != 1:
        raise ValueError("semantic_task_unsupported")
    target, = task["targets"]
    if target.get("kind") != "continuous" or target.get("transform") != "identity":
        raise ValueError("semantic_target_unsupported")
    candidates = plan.get("candidates")
    conditions = contract.get("conditions")
    if not isinstance(candidates, list) or not isinstance(conditions, list) or not conditions:
        raise ValueError("semantic_conditions_required")
    by_id = {}
    for condition in conditions:
        if not isinstance(condition, dict) or set(condition) != {"id", "candidate_index", "mode"}:
            raise ValueError("semantic_condition_invalid")
        cid,index = condition["id"],condition["candidate_index"]
        if not isinstance(cid, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,39}", cid) or cid in by_id:
            raise ValueError("semantic_condition_invalid")
        if type(index) is not int or not 0 <= index < len(candidates):
            raise ValueError("semantic_candidate_missing")
        recipe = candidates[index]["recipe"]
        mode = _mode(recipe)
        if mode != condition["mode"] or mode not in {"raw", "scaled_removal", "bag_shared", "instance"}:
            raise ValueError(f"semantic_condition_variant_mismatch: {cid}")
        by_id[cid] = {**condition, "recipe": recipe, "scale": _scale(recipe)}
    main = contract.get("main_condition")
    if main not in by_id or by_id[main]["mode"] not in ("instance", "bag_shared"):
        raise ValueError("semantic_main_condition_invalid")
    selected = by_id[main]
    width = selected["recipe"]["architecture"]["modules"][0].get("hidden_dim")
    if type(width) is not int or not 1 <= width <= 4096:
        raise ValueError("semantic_hidden_dimension_invalid")
    feature = json.loads(read_ref(root,sources["feature"]))
    d,l = feature.get("feature_dimension"),adapter["feature_dimension"]
    if type(d) is not int or not 1 <= d <= 65536:
        raise ValueError("semantic_feature_dimension_missing")
    mode,scale = selected["mode"],selected["scale"]
    labels = {
        "features": f"Input bag X\n{d} dimensions",
        "scale": f"Fixed input scaling\nx = {scale} * X",
        "norm": "z = LayerNorm(x)",
        "query": f"Q = ReLU(z W_Q) + 1e-4\nbias-free, {d} -> {width}",
        "key": f"K = ReLU(z W_K) + 1e-4\nbias-free, {d} -> {width}",
        "value": f"V = z W_V\nbias-free, {d} -> {width}",
        "kv": "S = K^T V / N",
        "kmean": "k_mean = mean(K)",
        "numerator": "Numerator = q_i S",
        "denominator": "max(q_i k_mean^T, 1e-8)",
        "divide": "Context = numerator / denominator",
        "project": f"Zero-initialized up projection\n{width} -> {d}",
        "residual_scale": "Residual multiplier 0.1",
        "add": "Single residual Add\nx + residual",
        "encode": f"AB-MIL feature transform\n{d} -> {l}, ReLU, dropout",
        "attention": "Tanh attention\nSoftmax over N",
        "pool": "Weighted bag vector\nM = A @ feature",
        "head": f"OutcomeMIL.task_head\nLinear {l} -> 1",
        "output": f"One continuous {target['id']}\nUnconstrained scalar",
    }
    positions = {
        "features":[0,6],"scale":[1,6],"norm":[1,3],
        "query":[3,0],"key":[3,2],"value":[3,4],"kv":[5,4],"kmean":[5,2],
        "numerator":[7,0],"denominator":[7,2],"divide":[8,1],"project":[9,1],
        "residual_scale":[10,1],"add":[8,6],"encode":[9,6],"attention":[10,5],
        "pool":[10,6],"head":[11,6],"output":[12,6],
    }
    triples = [
        ("features","scale","execution","DevelopmentBagDataset.__getitem__; train_fold; plan feature_component"),
        ("scale","norm","architecture","LinearContextResidual.forward: z = self.norm(x)"),
        ("scale","add","architecture","LinearContextResidual.forward: return x + .1 * self.up(context)"),
        ("norm","query","architecture","LinearContextResidual.__init__ and forward: self.query(z)"),
        ("norm","key","architecture","LinearContextResidual.__init__ and forward: self.key(z)"),
        ("norm","value","architecture","LinearContextResidual.__init__ and forward: self.value(z)"),
        ("key","kv","architecture","LinearContextResidual.forward: (k.transpose(-2,-1) @ v) / n"),
        ("value","kv","architecture","LinearContextResidual.forward: (k.transpose(-2,-1) @ v) / n"),
        ("key","kmean","architecture","LinearContextResidual.forward: k.mean(dim=-2,keepdim=True)"),
        ("query","numerator","architecture","LinearContextResidual.forward: q @ kv"),
        ("kv","numerator","architecture","LinearContextResidual.forward: q @ kv"),
        ("query","denominator","architecture","LinearContextResidual.forward: (q * k.mean(...)).sum(...).clamp_min(1e-8)"),
        ("kmean","denominator","architecture","LinearContextResidual.forward: (q * k.mean(...)).sum(...).clamp_min(1e-8)"),
        ("numerator","divide","architecture","LinearContextResidual.forward: (q @ kv) / denominator"),
        ("denominator","divide","architecture","LinearContextResidual.forward: (q @ kv) / denominator"),
        ("divide","project","architecture","LinearContextResidual.__init__: nn.init.zeros_(self.up.weight); forward: self.up(context)"),
        ("project","residual_scale","architecture","LinearContextResidual.forward: .1 * self.up(context)"),
        ("residual_scale","add","architecture","LinearContextResidual.forward: return x + .1 * self.up(context)"),
        ("add","encode","architecture","ArchitectureMIL.forward: x = module(x); result = self.parent(x, coords)"),
        ("encode","attention","abmil","AB_MIL.forward: A = self.attention(feature); F.softmax(A,dim=-1)"),
        ("attention","pool","abmil","AB_MIL.forward: M = torch.mm(A, feature)"),
        ("encode","pool","abmil","AB_MIL.forward: M = torch.mm(A, feature)"),
        ("pool","head","outcome","OutcomeMIL.forward: feature = output.get('WSI_feature'); return self.task_head(feature.float()).reshape(-1)"),
        ("head","output","outcome","OutcomeMIL.__init__: nn.Linear(feature_dim,n_outputs); forward: reshape(-1)"),
    ]
    if mode == "bag_shared":
        labels["shared_query"] = "q = mean(Q) over N\nBroadcast to all instances"
        positions["shared_query"] = [5,0]
        labels["numerator"] = "Numerator = q S"
        labels["denominator"] = "max(q k_mean^T, 1e-8)"
        triples = [("shared_query" if a=="query" and b in ("numerator","denominator") else a,b,c,e) for a,b,c,e in triples]
        triples.append(("query","shared_query","architecture","LinearContextResidual.forward: if context_mode == 'bag_shared': q.mean(...).expand_as(q)"))
    graph = {
        "layout":"compact",
        "semantics":{"adapter":ADAPTER,"main_condition":main,"mode":mode,"contract_sha256":reference["sha256"]},
        "nodes":{name:{"label":label,"at":positions[name]} for name,label in labels.items()},
        "edges":[{"from":a,"to":b,"source":sources[c]["path"],"locator":e} for a,b,c,e in triples],
    }
    method = (
        f"论文主模型条件为 \x60{main}\x60，对应原始计划 candidates[{selected['candidate_index']}]，查询变体为 \x60{mode}\x60。"
        f"输入先按 {scale} 缩放，缩放后的同一份 x 分别进入 LayerNorm 和跳连。"
        f"归一化后计算 {width} 维无偏置 Q、K、V，Q 和 K 使用 ReLU 加 1e-4，V 保持线性输出。"
        "S=K^T V/N 与 mean(K) 用于归一化上下文，分母下限为 1e-8。"
        + ("每个实例用自身查询 q_i。" if mode=="instance" else "Q 在袋内取均值并广播为共享查询。")
        + f"上下文经过零初始化的上投影并乘以 0.1，与缩放后的 x 汇入同一 Add。"
        f"AB-MIL 将特征映射到 {l} 维，以 tanh 注意力和跨实例 softmax 加权汇聚。"
        f"袋级向量通过外层 OutcomeMIL.task_head 的 {l}→1 线性映射产生一个连续 {target['id']} 估计。"
        "底层 classifier 已替换为 Identity；实际读取 WSI_feature 的路径直接从袋向量进入任务头。"
        "训练损失与评估指标在正文报告。"
    )
    caption = "图 1. 主模型的推理数据流。" + method
    metrics = contract.get("metrics")
    if not isinstance(metrics, list) or not metrics or any(not isinstance(x,str) for x in metrics) or len(set(metrics))!=len(metrics):
        raise ValueError("semantic_metrics_invalid")
    rows = list(csv.DictReader(io.StringIO(read_ref(root,sources["results"]).decode("utf-8-sig"))))
    table = ["| 轮次 | 条件 | 查询/模块模式 | 候选索引 | " + " | ".join(metrics) + " |",
             "| --- | --- | --- | --- | " + " | ".join("---" for _ in metrics) + " |"]
    seen,keyed = set(),[]
    raw_rows={}
    for row in rows:
        round_id,cid = row.get("round"),row.get("condition")
        if not round_id or not re.fullmatch(r"[A-Za-z0-9_-]+",round_id) or cid not in by_id or (round_id,cid) in seen:
            raise ValueError("semantic_result_condition_invalid")
        seen.add((round_id,cid))
        values=[];raw={}
        for metric in metrics:
            try:value=Decimal(row[metric])
            except (KeyError,InvalidOperation,TypeError) as exc:raise ValueError("semantic_result_value_invalid") from exc
            if not value.is_finite():raise ValueError("semantic_result_value_invalid")
            values.append(format(value,".8f"))
            raw[metric]=value
        condition=by_id[cid]
        table.append("| "+" | ".join([round_id,cid,condition["mode"],str(condition["candidate_index"]),*values])+" |")
        keyed.append({"round":round_id,"condition":cid,"mode":condition["mode"],"values":dict(zip(metrics,values))})
        raw_rows[(round_id,cid)]=raw
    if not rows or any({cid for current,cid in seen if current==round_id}!=by_id.keys() for round_id,_ in seen):
        raise ValueError("semantic_result_coverage_missing")
    blocks={"method":_block("method",method),"results":_block("results","\n".join(table))}
    from .manuscript_derived import generate_derived_claims
    derived=generate_derived_claims(by_id,main,metrics,keyed,raw_rows)
    derived_text="\n\n".join(claim["text"] for claim in derived)
    return {"adapter":ADAPTER,"main_condition":main,"mode":mode,"graph":graph,"caption":caption,
            "blocks":blocks,"results":keyed,"derived":derived,"derived_text":derived_text,
            "contract_sha256":reference["sha256"],
            "source_refs":list(sources.values())}


def _manifest_captions(manifest):
    """Return every actual registered figure caption as a nonempty string.

    The same validated list feeds the caption surface for both panel and legacy
    packages, so no caption can be silently omitted or reach ``str.replace`` as a
    non-string value.
    """
    captions=[]
    for figure in manifest.get("figures",[]):
        caption=figure.get("caption") if isinstance(figure,dict) else None
        if not isinstance(caption,str) or not caption.strip():
            raise ValueError("semantic_caption_mismatch")
        captions.append(caption)
    return captions


def check_semantics(root, draft, manifest, reference):
    spec=expected(root,reference)
    if manifest.get("semantic_contract")!=reference:
        raise ValueError("semantic_contract_binding_required")
    captions=_manifest_captions(manifest)
    diagrams=[f for f in manifest.get("figures",[]) if f.get("kind")=="diagram" or f.get("diagram")]
    # Split out panel sub-graphs (each carries semantics.panel) from a legacy single
    # full-graph figure. Panel mode requires the complete canonical group; legacy
    # keeps exactly one full-graph diagram, so historical packages stay readable.
    from .manuscript_panels import (canonical_panels, method_figure_layout,
                                    verify_panel_graph)
    contract=json.loads(read_ref(root,reference))
    panel_entries=[(f,json.loads(read_ref(root,f["diagram"]))) for f in diagrams
                   if _entry_panel_number(root,f) is not None]
    if panel_entries:
        if method_figure_layout(contract)!="panels":
            raise ValueError("panel_requires_panel_contract")
        group=canonical_panels(root,reference)["group"]
        numbers={p["panel"] for p in group["panels"]}
        if len(panel_entries)!=len(numbers) or {g.get("semantics",{}).get("panel") for _f,g in panel_entries}!=numbers:
            raise ValueError("panel_coverage_mismatch")
        for figure,graph in panel_entries:
            verify_panel_graph(group,graph,graph["semantics"]["panel"])
            refs={(r["path"],r["sha256"]) for r in figure.get("sources",[])}
            if not {(r["path"],r["sha256"]) for r in spec["source_refs"]}<=refs:
                raise ValueError("semantic_figure_sources_incomplete")
        return _finish_semantics(root,spec,draft,contract,captions=captions)
    if len(diagrams)!=1:
        raise ValueError("semantic_main_diagram_required")
    diagram,=diagrams
    graph=json.loads(read_ref(root,diagram["diagram"]))
    wanted_graph=spec["graph"]
    if graph.get("semantics")!=wanted_graph["semantics"]:
        raise ValueError("semantic_main_variant_mismatch")
    if graph.get("nodes",{}).keys()!=wanted_graph["nodes"].keys():
        raise ValueError("semantic_graph_nodes_mismatch")
    for name,node in wanted_graph["nodes"].items():
        if graph["nodes"][name].get("label")!=node["label"]:
            raise ValueError(f"semantic_graph_label_mismatch: {name}")
    wanted={(e["from"],e["to"]):(e["source"],e["locator"]) for e in wanted_graph["edges"]}
    edges=graph.get("edges",[])
    actual={(e["from"],e["to"]):(e["source"],e["locator"]) for e in edges}
    if len(edges)!=len(wanted) or actual!=wanted:
        missing=sorted(wanted.keys()-actual.keys())
        extra=sorted(actual.keys()-wanted.keys())
        raise ValueError(f"semantic_data_path_mismatch: missing={missing} extra={extra}")
    refs={(r["path"],r["sha256"]) for r in diagram.get("sources",[])}
    if not {(r["path"],r["sha256"]) for r in spec["source_refs"]}<=refs:
        raise ValueError("semantic_figure_sources_incomplete")
    if diagram.get("caption")!=spec["caption"]:
        raise ValueError("semantic_caption_mismatch")
    return _finish_semantics(root,spec,draft,contract,captions=captions)


def _entry_panel_number(root,figure):
    diagram=figure.get("diagram")
    if not isinstance(diagram,dict) or not isinstance(diagram.get("path"),str):
        return None
    try:
        graph=json.loads(read_ref(root,diagram))
    except (ValueError,OSError,UnicodeError):
        return None
    return (graph.get("semantics") or {}).get("panel")


def _finish_semantics(root,spec,draft,contract,captions=None):
    body=draft.decode("utf-8-sig")
    for name,text in spec["blocks"].items():
        if body.count(text)!=1:
            raise ValueError(f"semantic_{name}_block_mismatch")
    if len(BLOCK.findall(body))!=2:
        raise ValueError("semantic_duplicate_evidence_blocks")
    # Legacy single-graph packages keep the exact main caption. Panel packages pass
    # their registered manifest captions so the caption surface is the real text a
    # reader sees, not the unused full-diagram caption from the contract.
    captions=[spec["caption"]] if captions is None else list(captions)
    from .manuscript_derived import check_three_places, extract_percentages, strip_percentages, has_chinese_decimal
    if spec.get("derived"):
        round_values=_raw_round_values(root,contract,spec)
        check_three_places(spec["derived"], body, round_values,
                           captions[0] if len(captions)==1 else captions)
    narrative=BLOCK.sub("",body)
    for caption in captions:
        narrative=narrative.replace(caption,"")
    narrative=re.sub(r"<!--.*?-->", "", narrative,flags=re.DOTALL)
    for paragraph in re.split(r"\n\s*\n",narrative):
        bare=strip_percentages(paragraph)
        if not spec.get("derived") and extract_percentages(paragraph):
            raise ValueError("semantic_unbound_numeric_claim: host has generated derived claims; place them verbatim or keep numbers in the results block")
        if re.search(r"\d+\.\d+|\d+(?:\.\d+)?\s*[%％]",bare):
            raise ValueError("semantic_unbound_numeric_claim: put numeric results in the generated results block")
        if re.search(r"\d",bare) and re.search(r"RMSE|MAE|收益|改善|降低|提高|患者|显著",bare,re.I):
            raise ValueError("semantic_unbound_result_claim")
        if has_chinese_decimal(bare) and re.search(r"RMSE|MAE|收益|改善|降低|提高|显著",bare):
            raise ValueError("semantic_unbound_result_claim")
        if re.search(r"bag_shared|mean\s*\(\s*Q\s*\)|q_i|LayerNorm|task_head|0\.1|0\.5",paragraph):
            raise ValueError("semantic_unbound_method_claim: keep mechanistic assertions in the generated method block")
    return {k:spec[k] for k in ("adapter","main_condition","mode","contract_sha256","results")}
