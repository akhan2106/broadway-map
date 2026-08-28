"""
API backend for the extraction step — a lean, throttle-free alternative to `claude -p`.

Why use this instead of run_extract.sh / claude -p:
  - `claude -p` runs on your Claude *subscription* and spins up a full agent per call (~2 min, heavy),
    so heavy batches hit the subscription rate limit (throttling).
  - This uses the Anthropic *API* (metered key): one lightweight call per PDF, much higher rate limits,
    concurrency + retry control, forced JSON schema (tool-use). ~1-4 cents per extraction on Sonnet.

Setup:   pip install anthropic   and set  ANTHROPIC_API_KEY  (from console.anthropic.com)
Run:     python extract_stats.py                  # extract all slices missing a new-schema raw
         python extract_stats.py 421-kingsway ...  # specific slugs
Output:  extracted_raw/<slug>.json in the SAME envelope format as claude -p, so parse_extracted.py /
         run_phase_b.py consume it unchanged. Reads the SAME spec file: broadway_extraction_skill.md.
"""
import os, sys, glob, json, base64

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = open(os.path.join(HERE, "broadway_extraction_skill.md"), encoding="utf-8").read()
MODEL = os.environ.get("MODEL", "claude-sonnet-4-6")

FIELDS_TEXT = ["area", "current_zoning", "proposed_zoning", "architect", "developer", "asset_class"]
FIELDS_NUM = ["site_area_sf","total_gfa_sf","fsr","fsr_area_sf","height_storeys",
 "total_market_rental","market_studio","market_1br","market_2br","market_3br","market_4br","market_th",
 "total_non_market","nonmarket_studio","nonmarket_1br","nonmarket_2br","nonmarket_3br","nonmarket_4br",
 "total_supportive","total_strata","strata_studio","strata_1br","strata_2br","strata_3br","strata_th",
 "total_seniors","total_live_work","total_hotel",
 "total_commercial_area","grocery_area","childcare_area","retail_area","office_area",
 "parking_stalls","bike_stalls"]

def _tool():
    props = {f: {"type": ["string", "null"]} for f in FIELDS_TEXT}
    props.update({f: {"type": ["number", "null"]} for f in FIELDS_NUM})
    props["_flags"] = {"type": "array", "items": {"type": "string"}}
    props["_notes"] = {"type": "string"}
    return {"name": "emit_statistics", "description": "Return the extracted project statistics.",
            "input_schema": {"type": "object", "properties": props, "required": FIELDS_TEXT + FIELDS_NUM}}

def extract(pdf_path, model=MODEL):
    import anthropic
    client = anthropic.Anthropic()
    b64 = base64.b64encode(open(pdf_path, "rb").read()).decode()
    msg = client.messages.create(
        model=model, max_tokens=2000,
        system=[{"type": "text", "text": SKILL, "cache_control": {"type": "ephemeral"}}],  # cached across calls
        tools=[_tool()], tool_choice={"type": "tool", "name": "emit_statistics"},
        messages=[{"role": "user", "content": [
            {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": b64}},
            {"type": "text", "text": "Extract this rezoning application per the spec."}]}])
    for block in msg.content:
        if block.type == "tool_use":
            return block.input
    return None

def _needs(slug):
    out = os.path.join(HERE, "extracted_raw", f"{slug}.json")
    if not os.path.exists(out) or os.path.getsize(out) == 0:
        return True
    try: return "current_zoning" not in open(out, encoding="utf-8").read()
    except Exception: return True

def main(argv):
    os.makedirs(os.path.join(HERE, "extracted_raw"), exist_ok=True)
    slugs = argv or [os.path.basename(p).replace("__stats.pdf", "")
                     for p in glob.glob(os.path.join(HERE, "slices", "*__stats.pdf"))]
    for slug in slugs:
        if not argv and not _needs(slug):
            print("skip(done)", slug); continue
        sp = os.path.join(HERE, "slices", f"{slug}__stats.pdf")
        if not os.path.exists(sp): print("no slice", slug); continue
        try:
            data = extract(sp)
            # write the SAME envelope format claude -p produces, so parse_extracted reads it unchanged
            env = {"subtype": "success", "is_error": False, "result": json.dumps(data)}
            json.dump(env, open(os.path.join(HERE, "extracted_raw", f"{slug}.json"), "w"))
            print("OK", slug)
        except Exception as e:
            print("FAIL", slug, type(e).__name__, str(e)[:80])

if __name__ == "__main__":
    main(sys.argv[1:])
