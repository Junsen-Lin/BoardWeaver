"""Reproduce the SparkFun TMP102 CLI cases using a pinned EAGLE source pair."""
import argparse
import hashlib
import json
import re
import subprocess
import sys
from math import isclose
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

STEM = "SparkFun_TMP102_Qwiic"
HASHES = {
    "sch": "b626acdabc45193f6e4d06f20a42e3d62a1fcddbffb77cc1684f1728c586a7a9",
    "brd": "62d86e624fba48aeedb17dce8b57f65e84a6908773b3ea27cef41e6fa26fee1c",
}


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", "utf-8")


def source_pair(hardware):
    paths = [hardware / (STEM + "." + ext) for ext in HASHES]
    for ext, path in zip(HASHES, paths):
        assert hashlib.sha256(path.read_bytes()).hexdigest() == HASHES[ext], path
    return paths


def electrical(row, ohms, pf, budget):
    current = 3300 / (ohms * 0.99)
    rise = 0.8473 * ohms * 1.01 * pf / 1000
    expected = {"current_ma": current, "rise_ns": rise, "margin": 1 - max(current / budget, rise / 300)}
    assert row["req_ohms"] == ohms and row["cap_pf"] == pf
    for key, value in expected.items():
        assert isclose(row[key], value, rel_tol=1e-10, abs_tol=1e-12), (key, row[key], value)


def check_revision(inputs, revised):
    # R5 provides the actual 10k device, footprint and SKU in this project's library.
    schematic = ET.parse(inputs[0])
    r5 = schematic.find(".//schematic/parts/part[@name='R5']")
    library = schematic.find(".//schematic/libraries/library[@name='SparkFun-Resistors']")
    device = library.find("devicesets/deviceset[@name='10KOHM']/devices/device[@name='-0603-1/10W-1%']")
    sku = device.find(".//attribute[@name='PROD_ID']").get("value")
    assert (r5.get("deviceset"), device.get("package"), sku) == ("10KOHM", "0603", "RES-00824")
    board = ET.parse(inputs[1])
    assert board.find(".//board/elements/element[@name='R5']/attribute[@name='PROD_ID']").get("value") == sku
    assert {p.name for p in revised.iterdir()} == {p.name for p in inputs}
    verified, labels = {}, set()
    for source in inputs:
        is_sch = source.suffix == ".sch"
        before, after = source.read_bytes(), (revised / source.name).read_bytes()
        old_xml, new_xml = ET.fromstring(before), ET.fromstring(after)
        tag = "part" if is_sch else "element"
        section = ".//schematic/parts" if is_sch else ".//board/elements"
        expected = before
        for ref in ("R1", "R2"):
            label = new_xml.find(f"{section}/{tag}[@name='{ref}']").get("value")
            labels.add(label)
            assert len(labels) == 1 and label in ("10k", "10000"), (source, ref, label)
            # Match just this original part tag or complete board element, including its attributes.
            end = b"[^>]+/>" if is_sch else br"[^>]*>.*?</element>"
            pattern = f'<{tag} name="{ref}" '.encode() + end
            blocks = re.findall(pattern, expected, flags=re.S)
            assert len(blocks) == 1
            block = blocks[0]
            substitutions = [(b'value="4.7k"', f'value="{label}"'.encode())]
            if is_sch:
                substitutions.append((b'deviceset="4.7KOHM"', b'deviceset="10KOHM"'))
            else:
                substitutions.append((b'name="PROD_ID" value="RES-07857"', b'name="PROD_ID" value="RES-00824"'))
            updated = block
            for old, new in substitutions:
                assert updated.count(old) == 1
                updated = updated.replace(old, new)
            expected = expected.replace(block, updated, 1)
        assert after == expected, source.name + " changed outside authorized attributes"
        topology = ".//schematic/sheets" if is_sch else ".//board/signals"
        assert ET.tostring(old_xml.find(topology)) == ET.tostring(new_xml.find(topology))
        verified[source.suffix] = hashlib.sha256(after).hexdigest()
    return verified


def validate(repo, hardware, output):
    pair = source_pair(hardware)
    cases = output / "cases"
    cases.mkdir()
    base = {
        "source": "独立软件验收给定的电气预算。板载 I2C 跳线按原厂未切断状态，无外部上拉。",
        "vmax": 3.3, "budget_ma": 3, "rise_ns": 300, "min_margin": 0,
        "external_pullups": "none", "stock_ohms": [], "approved_refs": [],
    }

    def case(lo, hi, **updates):
        job = dict(base, cap_pf={"SDA": [lo, hi], "SCL": [lo, hi]})
        job.update(updates)
        return job

    def cli(name, job, expected, *, files=pair, approval=None, rejection=None):
        request, target = cases / (name + ".json"), output / name
        save(request, job)
        cmd = [sys.executable, "-B", "-X", "utf8", str(repo / "boardweaver.py"), "eagle",
               str(request), str(target), "--schematic", str(files[0]), "--pcb", str(files[1])]
        if approval:
            cmd += ["--approve", approval]
        proc = subprocess.run(cmd, capture_output=True)
        for key, data in (("stdout", proc.stdout), ("stderr", proc.stderr)):
            (output / f"{name}.{key}.txt").write_bytes(data)
        if rejection:
            assert proc.returncode != 0 and not (target / "revised").exists(), name
            assert rejection in (proc.stderr + proc.stdout).decode("utf-8"), (name, rejection)
            return
        assert proc.returncode == 0, (name, proc.stderr.decode("utf-8"))
        decision = json.loads((target / "decision.json").read_bytes())
        assert decision["result"]["status"] == expected, name
        assert (target / "revised").exists() == bool(approval), name
        if expected != "REPAIR":
            assert not decision.get("approval"), name
        return decision

    passed = cli("pass", case(50, 50), "PASS")
    frozen = cli("unsat", case(100, 100), "UNSAT")
    ask = cli("ask", case(50, 100), "ASK")
    assert isclose(ask["result"]["question"]["threshold_pf"], 300000 / (.8473 * 4700 * 1.01), rel_tol=1e-10)
    unknown_part = case(100, 100, stock_ohms=[3300], approved_refs=["R1", "R2"])
    missing = cli("missing_sku", unknown_part, "UNSAT")
    assert missing["excluded_stock"] == {"R1": [3300], "R2": [3300]}
    cli("missing_sku_approve", unknown_part, None, approval="0" * 64, rejection="摘要")

    job = case(20, 20, budget_ma=.5, stock_ohms=[10000], approved_refs=["R1", "R2"])
    repair = cli("repair", job, "REPAIR")
    result, digest = repair["result"], repair["approval"]
    assert re.fullmatch("[0-9a-f]{64}", digest)
    assert (result["candidate_count"], result["feasible_count"], result["plan"]["cost"]) == (4, 1, 2)
    for ref, line in (("R1", "SDA"), ("R2", "SCL")):
        change = repair["changes"][ref]
        assert (change["line"], change["before_ohms"], change["after_ohms"]) == (line, 4700, 10000)
        assert (change["old_prod_id"], change["prod_id"], change["deviceset"]) == ("RES-07857", "RES-00824", "10KOHM")
    cli("wrong_digest", job, None, approval="0" * 64, rejection="摘要")
    cli("stale_case", dict(job, source=job["source"] + " 修订版。"), None, approval=digest, rejection="摘要")

    design = pair[1].read_bytes()
    r1, r2 = b'<contactref element="R1" pad="2"/>', b'<contactref element="R2" pad="2"/>'
    assert design.count(r1) == design.count(r2) == 1
    swapped = design.replace(r1, b"SWAP-QA", 1).replace(r2, r1, 1).replace(b"SWAP-QA", r2, 1)
    variants = [
        ("net_mismatch", swapped, None, "逐脚网络不一致"),
        ("stale_source", design.replace(b"</eagle>", b"<!-- QA provenance test -->\n</eagle>"), digest, "摘要"),
    ]
    for name, pcb, approval, message in variants:
        folder = cases / name
        folder.mkdir()
        modified = [folder / p.name for p in pair]
        modified[0].write_bytes(pair[0].read_bytes())
        modified[1].write_bytes(pcb)
        cli(name, job, None, files=modified, approval=approval, rejection=message)

    cli("approved", job, "REPAIR", approval=digest)
    revised = output / "approved" / "revised"
    hashes = check_revision(pair, revised)
    reread = cli("revised_recheck", job, "PASS", files=[revised / p.name for p in pair])
    for doc, key, ohms, cap, budget in [
        (passed, "verified", 4700, 50, 3), (frozen, "baseline", 4700, 100, 3),
        (repair, "baseline", 4700, 20, .5), (repair, "verified", 10000, 20, .5),
        (reread, "verified", 10000, 20, .5),
    ]:
        for line in ("SDA", "SCL"):
            electrical(doc["result"][key]["A"][line], ohms, cap, budget)
    source_pair(hardware)
    save(output / "verification.json", {"verified": True, "original_sha256": HASHES, "revised_sha256": hashes})
    print("PASS / 4 candidates, 1 feasible / R1 (SDA), R2 (SCL) 4700 to 10000 ohm / 8 authorized attributes only")
    print("PASS / 0.333333 mA, 171.1546 ns / revised files pass / source SHA-256 unchanged")
    print("PASS / PASS, UNSAT, ASK, omitted SKU, digest, changed source, changed case and net mismatch")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--hardware", required=True, type=Path, help="directory containing the pinned .sch and .brd")
    parser.add_argument("--out", type=Path, help="new output directory (default: temporary)")
    args = parser.parse_args()
    if not __debug__:
        parser.error("use ordinary Python mode to enable verification assertions")
    if args.out:
        args.out.mkdir(exist_ok=False)
        validate(args.repo.resolve(), args.hardware.resolve(), args.out.resolve())
    else:
        with TemporaryDirectory() as temp:
            validate(args.repo.resolve(), args.hardware.resolve(), Path(temp))
