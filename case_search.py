"""Offline, explainable feature retrieval. No API, embeddings or price estimation."""
import argparse
import json
from pathlib import Path
import re
import unicodedata

DEFAULT_CASES = Path(__file__).resolve().parent / "data" / "cases_corrected.json"
FEATURES = {
    "攻牙": ["攻牙", "螺紋", "螺牙", "攻穿", "攻12", "攻孔"],
    "柱坑沉孔": ["柱坑", "沉孔", "counterbore"],
    "穿孔": ["穿孔", "通孔", "鑽穿"],
    "開槽": ["槽", "開槽", "凹槽"],
    "圓弧": ["圓弧", "半徑"],
    "倒角": ["倒角", "c0.5"],
    "斜面": ["斜面", "30°"],
    "側面攻牙": ["側面", "側孔", "徑向攻牙"],
}


def normalize(value):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", value or "")).lower()


def tags(text):
    normalized = normalize(text)
    found = {tag for tag, synonyms in FEATURES.items() if any(normalize(s) in normalized for s in synonyms)}
    # Thread callouts such as M5/M6 also identify tapping.
    if re.search(r"m\d", normalized):
        found.add("攻牙")
    return found


def drawing_text(drawing):
    """Use evidence-bearing records only; exclude uncertainty explanations."""
    parts = []
    for key in ["孔與螺紋", "局部特徵尺寸", "倒角", "外形尺寸"]:
        for record in drawing.get(key, []):
            if record.get("依據類型") == "標註":
                parts.extend(str(record.get(k) or "") for k in ["項目", "內容", "圖面原文"])
    return " ".join(parts)


def search_cases(*, material="", features="", surface="", top_k=3,
                 cases_file=DEFAULT_CASES, include_drafts=False, exclude_case_id=None,
                 exclude_case_ids=()):
    """Returns reference cases, never a computed quotation.

    include_drafts=True is explicitly for development with the three corrected drafts.
    Production callers should leave it False until human-approved cases exist.
    """
    if not material.strip() and not features.strip() and not surface.strip():
        raise ValueError("至少輸入材質、加工特徵或表面處理其中一項")
    if top_k < 1:
        raise ValueError("top_k 必須大於零")
    query_tags = tags(features)
    if features.strip() and not query_tags:
        raise ValueError("未辨識加工特徵；可輸入攻牙、沉孔、穿孔、開槽、圓弧、倒角、斜面或側面攻牙")
    results = []
    cases = json.loads(Path(cases_file).read_text(encoding="utf-8"))["cases"]
    for case in cases:
        if case["case_id"] == exclude_case_id or case["case_id"] in exclude_case_ids:
            continue
        approved = bool(case.get("eligible_for_rag") and case.get("reviewed_drawing"))
        if approved:
            drawing = case["reviewed_drawing"]
        elif include_drafts and case.get("corrected_drawing_draft"):
            drawing = case["corrected_drawing_draft"]
        else:
            continue
        case_material = drawing.get("材質", {}).get("內容") or ""
        case_surface = drawing.get("表面處理", {}).get("內容") or ""
        # Specified material is an exact filter: do not silently equate alloy grades.
        if material and normalize(material) != normalize(case_material):
            continue
        case_tags = tags(drawing_text(drawing))
        matched = sorted(query_tags & case_tags)
        missing = sorted(query_tags - case_tags)
        if query_tags and not matched:
            continue
        score = 0
        reasons = []
        if material:
            score += 20
            reasons.append(f"材質一致：{case_material}")
        score += 10 * len(matched)
        reasons.extend(f"加工特徵吻合：{tag}" for tag in matched)
        differences = [f"案件未提取到：{tag}（不代表確定不存在）" for tag in missing]
        if surface:
            if normalize(surface) == normalize(case_surface):
                score += 10
                reasons.append(f"表面處理一致：{case_surface}")
            else:
                differences.append(f"表面處理不同或未知：案件為 {case_surface or '未知'}")
        if score == 0:
            continue
        results.append({
            "case_id": case["case_id"], "part_name": case["part_name"],
            "ranking_score": score, "score_note": "規則排序分數，不是機率或報價準確度",
            "material": case_material, "surface_treatment": case_surface,
            "matched_features": matched, "reasons": reasons, "differences": differences,
            "historical_unit_price": case["historical_unit_price"],
            "currency": case.get("currency"), "order_quantity": case.get("order_quantity"),
            "quote_date": case.get("quote_date"), "tax_included": case.get("tax_included"),
            "price_source": case["price_source"], "price_source_text": case["price_source_text"],
            "drawing_file": case["drawing_file"], "review_status": case["review_status"],
            "development_only": not approved,
            "needs_confirmation": drawing.get("待確認項目", []) + case.get("missing_information", []),
        })
    results.sort(key=lambda r: (-r["ranking_score"], r["case_id"]))
    return {"retrieval_method": "本機規則與加工特徵比對", "api_calls": 0,
            "query": {"material": material, "features": features, "surface": surface},
            "notice": "歷史單價僅作參考；未計算新報價。尺寸、公差、數量差異尚未自動評分。",
            "results": results[:top_k]}


def search_from_json(json_path, *, cases_file=DEFAULT_CASES, include_drafts=False, top_k=3):
    """Use stored drawing records; exclude historical cases with the same source filename."""
    from ai_backend import SCHEMA, validate
    path = Path(json_path)
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict):
        raise ValueError("圖面 JSON 必須是物件")
    drawing = payload.get("drawing")
    validate(drawing, SCHEMA)
    # Do not turn inferred material/surface into confirmed filters.
    def labeled_content(field):
        value = drawing[field]
        return (value.get("內容") or "") if value.get("依據類型") == "標註" else ""
    feature_tags = sorted(tags(drawing_text(drawing)))
    source = payload.get("source_file")
    if not isinstance(source, str) or not source.strip():
        raise ValueError("圖面 JSON 缺少 source_file，無法可靠排除來源案件")
    source_name = normalize(source.replace("\\", "/").rsplit("/", 1)[-1])
    cases = json.loads(Path(cases_file).read_text(encoding="utf-8-sig"))["cases"]
    excluded = [c["case_id"] for c in cases
                if normalize(c["drawing_file"].replace("\\", "/").rsplit("/", 1)[-1]) == source_name]
    result = search_cases(material=labeled_content("材質"), features=" ".join(feature_tags),
                          surface=labeled_content("表面處理"), cases_file=cases_file,
                          top_k=top_k, include_drafts=include_drafts, exclude_case_ids=excluded)
    result["query_source"] = str(path)
    result["extracted_features"] = feature_tags
    result["excluded_case_ids"] = excluded
    result["exclusion_method"] = "同來源檔名排除；改名或不同版本尚無法自動識別"
    result["query_needs_confirmation"] = drawing["待確認項目"]
    result["query_requires_review"] = bool(payload.get("requires_review", True))
    if not result["results"]:
        result["empty_result_reason"] = "排除來源案件後，沒有符合條件且可使用的歷史案件"
    return result


def main():
    parser = argparse.ArgumentParser(description="本機歷史案件檢索，不呼叫 Gemini")
    parser.add_argument("--material", default="")
    parser.add_argument("--features", default="")
    parser.add_argument("--surface", default="")
    parser.add_argument("--top-k", type=int, default=3)
    parser.add_argument("--include-drafts", action="store_true", help="使用三筆修正版草稿進行開發測試")
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    parser.add_argument("--drawing-json", type=Path, help="從已保存的圖面 JSON 自動取得查詢条件")
    args = parser.parse_args()
    try:
        if args.drawing_json:
            if args.material or args.features or args.surface:
                parser.error("--drawing-json 不可與手動材質、特徵或表面處理混用")
            result = search_from_json(args.drawing_json, cases_file=args.cases,
                                      include_drafts=args.include_drafts, top_k=args.top_k)
        else:
            result = search_cases(material=args.material, features=args.features, surface=args.surface,
                                  top_k=args.top_k, include_drafts=args.include_drafts, cases_file=args.cases)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"錯誤：{error}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
