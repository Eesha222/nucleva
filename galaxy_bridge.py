# © 2026 Eesha Joshi. All rights reserved.
"""
============================================================
  NUCLEVA Galaxy Bridge — Accession Pipeline Integration
============================================================


WHAT THIS MODULE DOES (in this exact order):

  Stage A — CONNECT
    Connects to your Galaxy account using your API key (from config.json)
    and creates a new auto-named history for this run.
    This MUST happen first, because every later stage needs an active
    connection to talk to your Galaxy server.

  Stage B — DETECT WORKFLOW TYPE
    Looks at the verified results from the pipeline (species, library
    strategy, etc.) and works out what kind of analysis this looks like
    (e.g. variant calling, RNA-seq) so it can pick sensible defaults.

  Stage C — RESOLVE REFERENCE GENOME
    Now that we're connected (Stage A already happened), this asks
    Galaxy itself what reference genomes/builds it already has
    available, and tries to match one to the detected species.
    Falls back to a manual prompt only if nothing matches.

  Stage D — GENERATE SAMPLE TABLE + SUBMIT
    Builds a clean sample table from the run accessions, sends them to
    Galaxy's built-in SRA fetch tool, and (optionally) invokes a named
    saved workflow.

WHY THE ORDER MATTERS:
  An earlier version of this tried to resolve the reference genome
  (Stage C) before connecting to Galaxy (Stage A) — which meant it was
  asking Galaxy "what genomes do you have?" before any connection to
  Galaxy existed to ask. This file fixes that by connecting first and
  passing the live connection into every stage that needs it.

REQUIREMENTS:
  pip install bioblend

SETUP (one time):
  1. Copy config_template.json to config.json
  2. Open config.json and paste your Galaxy API key
     (Get it from: usegalaxy.org -> User menu -> Preferences -> Manage API Key)
  3. NEVER share or upload config.json anywhere — it contains your private key

USAGE (from ena_pipeline.py):
  python3 ena_pipeline.py --input file.xlsx --galaxy
  python3 ena_pipeline.py --input file.xlsx --galaxy --workflow "My Workflow Name"

USAGE (standalone, on an existing output file):
  python3 galaxy_bridge.py --results run_accessions_output.xlsx
  python3 galaxy_bridge.py --results run_accessions_output.xlsx --workflow "My Workflow"
"""

import json
import sys
import argparse
from pathlib import Path
from datetime import datetime

import pandas as pd

# ─────────────────────────────────────────────────────────────────────────────
# CONFIGURATION
# ─────────────────────────────────────────────────────────────────────────────

CONFIG_FILE = "config.json"

FASTERQ_DUMP_TOOL_ID = "toolshed.g2.bx.psu.edu/repos/iuc/sra_tools/fasterq_dump/3.1.1+galaxy1"

# Maps a detected library strategy to a human-readable workflow category.
# This is informational only right now (printed to the user) — it does not
# yet auto-select a different tool/workflow based on category.
LIBRARY_STRATEGY_TO_CATEGORY = {
    "WGS":           "Whole genome / variant calling",
    "WGA":           "Whole genome / variant calling",
    "WXS":           "Exome / variant calling",
    "RNA-SEQ":       "RNA-seq / expression analysis",
    "CHIP-SEQ":      "ChIP-seq / peak calling",
    "ATAC-SEQ":      "ATAC-seq / chromatin accessibility",
    "AMPLICON":      "Amplicon / marker gene sequencing",
    "BISULFITE-SEQ": "Methylation analysis",
}

# A small, common set of species -> Galaxy "dbkey" genome build identifiers.
# This is only ever used as a hint to narrow down what to search for among
# Galaxy's OWN installed genomes (Stage C) — it is never used to fabricate
# a genome that isn't actually present on the server.
SPECIES_TO_DBKEY_HINTS = {
    "homo sapiens":             ["hg38", "GRCh38", "hg19"],
    "mus musculus":             ["mm39", "mm10", "GRCm39"],
    "bos taurus":                ["bosTau9", "ARS-UCD1.2"],
    "bos indicus":               ["bosTau9", "ARS-UCD1.2"],
    "rattus norvegicus":        ["rn6", "rn7"],
    "drosophila melanogaster": ["dm6"],
    "danio rerio":               ["danRer11"],
    "gallus gallus":             ["galGal6"],
    "sus scrofa":                 ["susScr11"],
    "arabidopsis thaliana":   ["TAIR10"],
    "saccharomyces cerevisiae": ["sacCer3"],
    "escherichia coli":         ["eschColi_K12"],
}


# ─────────────────────────────────────────────────────────────────────────────
# CONFIG LOADING
# ─────────────────────────────────────────────────────────────────────────────

def load_config() -> dict:
    """
    Loads Galaxy server URL + API key from config.json.
    If the file is missing or incomplete, prints clear setup instructions.
    """
    config_path = Path(CONFIG_FILE)

    if not config_path.exists():
        print("\n  ✗ ERROR: config.json not found.")
        print("\n  To set up Galaxy connection:")
        print("    1. Copy 'config_template.json' to 'config.json'")
        print("       (run: cp config_template.json config.json)")
        print("    2. Open config.json and paste your Galaxy API key")
        print("    3. Get your key from: usegalaxy.org -> User menu -> Preferences -> Manage API Key")
        print("    4. Run this command again\n")
        sys.exit(1)

    try:
        with open(config_path) as f:
            cfg = json.load(f)
    except json.JSONDecodeError as e:
        print(f"\n  ✗ ERROR: config.json is not valid JSON: {e}")
        sys.exit(1)

    galaxy_cfg = cfg.get("galaxy", {})
    api_key    = galaxy_cfg.get("api_key", "")
    server_url = galaxy_cfg.get("server_url", "https://usegalaxy.org")

    if not api_key or api_key == "PASTE_YOUR_GALAXY_API_KEY_HERE":
        print("\n  ✗ ERROR: Galaxy API key not set in config.json")
        print("\n  To fix:")
        print("    1. Open config.json")
        print("    2. Replace 'PASTE_YOUR_GALAXY_API_KEY_HERE' with your real key")
        print("    3. Get your key from: usegalaxy.org -> User menu -> Preferences -> Manage API Key")
        print("    4. Save the file and run this command again\n")
        sys.exit(1)

    return {
        "server_url":    server_url,
        "api_key":       api_key,
        "workflow_name": galaxy_cfg.get("workflow_name", ""),
    }


# ─────────────────────────────────────────────────────────────────────────────
# STAGE A — CONNECT (this now always runs first)
# ─────────────────────────────────────────────────────────────────────────────

def connect(server_url: str, api_key: str):
    """
    Connects to Galaxy and verifies the API key works.
    Returns a GalaxyInstance object.

    This is Stage A and is guaranteed to run before any stage that needs
    to ask Galaxy a question (like "what genomes do you have?").
    """
    try:
        from bioblend.galaxy import GalaxyInstance
    except ImportError:
        print("\n  ✗ ERROR: 'bioblend' is not installed.")
        print("    Run: pip install bioblend\n")
        sys.exit(1)

    print(f"\n[Stage A] Connecting to Galaxy: {server_url}")
    gi = GalaxyInstance(url=server_url, key=api_key)

    try:
        user = gi.users.get_current_user()
        print(f"  ✓ Connected as: {user.get('username', user.get('email', 'unknown'))}")
    except Exception as e:
        print(f"\n  ✗ ERROR: Could not connect to Galaxy. Check your API key and server URL.")
        print(f"    Details: {e}\n")
        sys.exit(1)

    return gi


def create_history(gi, base_name: str = "ENA_Pipeline") -> dict:
    """
    Creates a new, auto-named history in Galaxy for this run.
    Name format: ENA_Pipeline_2026-06-27_15-30
    """
    timestamp    = datetime.now().strftime("%Y-%m-%d_%H-%M")
    history_name = f"{base_name}_{timestamp}"

    print(f"\n  Creating new history: '{history_name}'")
    history = gi.histories.create_history(name=history_name)
    print(f"  ✓ History created (ID: {history['id']})")

    return history


# ─────────────────────────────────────────────────────────────────────────────
# STAGE B — DETECT WORKFLOW TYPE
# ─────────────────────────────────────────────────────────────────────────────

def detect_workflow_type(results_df: pd.DataFrame) -> dict:
    """
    Looks at the pipeline's own results (already fetched in Stage 1-4 of
    the main pipeline) and works out, in plain terms, what kind of
    analysis this dataset looks suited for.

    This does NOT need a Galaxy connection — it only reads columns the
    main pipeline already produced (e.g. 'library_strategy', 'species_in_db').
    It can safely run any time, but is grouped here as Stage B since it
    feeds directly into Stage C (reference genome resolution needs to
    know the species either way).
    """
    print("\n[Stage B] Detecting workflow type from your results...")

    info = {
        "species":  None,
        "strategy": None,
        "category": "Unknown — could not detect from available data",
    }

    if "species_in_db" in results_df.columns:
        species_counts = results_df["species_in_db"].dropna()
        species_counts = species_counts[species_counts != "N/A"]
        if not species_counts.empty:
            info["species"] = species_counts.mode().iloc[0]

    if "library_strategy" in results_df.columns:
        strategy_counts = results_df["library_strategy"].dropna()
        strategy_counts = strategy_counts[strategy_counts != "N/A"]
        if not strategy_counts.empty:
            strategy = strategy_counts.mode().iloc[0]
            info["strategy"] = strategy
            info["category"] = LIBRARY_STRATEGY_TO_CATEGORY.get(
                strategy.upper(), f"Unrecognised strategy: {strategy}"
            )

    if info["species"]:
        print(f"  ✓ Detected species:  {info['species']}")
    else:
        print(f"  ⚠ Could not detect a species from your results")

    if info["strategy"]:
        print(f"  ✓ Detected strategy: {info['strategy']}")
        print(f"  ✓ Likely analysis:   {info['category']}")
    else:
        print(f"  ⚠ Could not detect a library strategy from your results")

    return info


# ─────────────────────────────────────────────────────────────────────────────
# STAGE C — RESOLVE REFERENCE GENOME (now runs AFTER Stage A connects)
# ─────────────────────────────────────────────────────────────────────────────

def resolve_reference_genome(gi, species):
    """
    Asks Galaxy itself which reference genomes/builds are already
    installed on the server, and tries to match one to the detected
    species.

    This is the stage that previously ran before any Galaxy connection
    existed. It now correctly receives `gi` — an already-connected
    GalaxyInstance from Stage A — so the question "what genomes do you
    have?" can actually be answered.

    Returns a dict: {"dbkey": str or None, "name": str or None, "matched": bool}
    """
    print("\n[Stage C] Resolving a reference genome on your Galaxy server...")

    result = {"dbkey": None, "name": None, "matched": False}

    if not species:
        print("  ⚠ No species was detected in Stage B, so this step will")
        print("    be skipped. You can select a reference genome manually")
        print("    once you're inside Galaxy.")
        return result

    try:
        # Ask Galaxy for the list of genomes actually installed on this server.
        # bioblend exposes this via gi.genomes.get_genomes()
        available_genomes = gi.genomes.get_genomes()
    except Exception as e:
        print(f"  ⚠ Could not fetch the genome list from Galaxy: {e}")
        print(f"    You'll need to pick a reference genome manually in Galaxy.")
        return result

    # available_genomes is typically a list of [name, dbkey] pairs
    dbkey_lookup = {}
    for entry in available_genomes:
        try:
            name, dbkey = entry[0], entry[1]
            dbkey_lookup[dbkey] = name
        except (IndexError, TypeError):
            continue

    species_key = species.strip().lower()
    hints = SPECIES_TO_DBKEY_HINTS.get(species_key, [])

    if not hints:
        print(f"  ⚠ '{species}' isn't in our small list of known species hints.")
        print(f"    This doesn't mean Galaxy lacks the genome — just that we")
        print(f"    don't have a shortcut for it yet. Please pick it manually")
        print(f"    from Galaxy's genome list when prompted in the workflow.")
        return result

    for hint in hints:
        if hint in dbkey_lookup:
            result["dbkey"]   = hint
            result["name"]    = dbkey_lookup[hint]
            result["matched"] = True
            print(f"  ✓ Found a matching genome already on your Galaxy server:")
            print(f"      {result['name']}  (dbkey: {result['dbkey']})")
            return result

    print(f"  ⚠ None of the expected builds for '{species}' "
          f"({', '.join(hints)}) were found on this Galaxy server.")
    print(f"    You'll need to select or upload a reference genome manually.")
    return result


# ─────────────────────────────────────────────────────────────────────────────
# STAGE D — GENERATE SAMPLE TABLE + SUBMIT
# ─────────────────────────────────────────────────────────────────────────────

def generate_sample_table(results_df: pd.DataFrame) -> pd.DataFrame:
    """
    Builds a clean, minimal sample table from the pipeline's verified
    results — just the columns a Galaxy workflow typically needs to
    start from: run accession, sample accession, species.
    """
    print("\n[Stage D] Generating sample table...")

    keep_cols = [c for c in
                 ["sample_accession", "run_accession", "species_in_db"]
                 if c in results_df.columns]

    sample_table = results_df[keep_cols].drop_duplicates().reset_index(drop=True)
    print(f"  ✓ Sample table built — {len(sample_table)} row(s)")

    return sample_table


def fetch_reads_via_sra_tool(gi, history_id: str, run_accessions: list) -> dict:
    """
    Sends a list of run accessions to Galaxy's "Faster Download and Extract
    Reads in FASTQ" tool (fasterq-dump). Galaxy itself downloads the data
    from SRA/ENA — nothing is downloaded to your computer.
    """
    print(f"\n  Submitting {len(run_accessions)} run accession(s) to Galaxy's SRA fetch tool...")
    print(f"  Tool: 'Faster Download and Extract Reads in FASTQ' (fasterq-dump)")

    accession_list_text = "\n".join(run_accessions)

    try:
        tool_info = gi.tools.show_tool(FASTERQ_DUMP_TOOL_ID)
        tool_id   = tool_info["id"]
    except Exception:
        print(f"\n  ⚠ WARNING: Could not find tool '{FASTERQ_DUMP_TOOL_ID}' on this server.")
        print(f"    The tool ID may differ on your Galaxy instance.")
        print(f"    You can search for it manually in Galaxy's tool panel:")
        print(f"    search for 'fasterq' or 'Faster Download and Extract Reads'\n")
        return {"status": "tool_not_found", "history_id": history_id}

    try:
        result = gi.tools.run_tool(
            history_id=history_id,
            tool_id=tool_id,
            tool_inputs={
                "input": {
                    "input_select": "accession_list",
                    "accession": accession_list_text,
                }
            }
        )
        print(f"  ✓ Job submitted! Galaxy is now fetching {len(run_accessions)} run(s).")
        print(f"    This runs in the background on Galaxy's servers.")
        return {"status": "submitted", "history_id": history_id, "result": result}

    except Exception as e:
        print(f"\n  ✗ ERROR submitting job: {e}")
        print(f"\n  This can happen if:")
        print(f"    - The tool's input parameter names differ on your Galaxy version")
        print(f"    - Your account has reached a job quota limit")
        print(f"\n  Fallback: you can manually paste these run accessions into")
        print(f"  Galaxy's 'Faster Download and Extract Reads in FASTQ' tool:\n")
        for acc in run_accessions[:10]:
            print(f"    {acc}")
        if len(run_accessions) > 10:
            print(f"    ... and {len(run_accessions) - 10} more (see your output Excel)")
        return {"status": "error", "history_id": history_id, "error": str(e)}


def find_workflow_by_name(gi, workflow_name: str):
    """
    Searches the user's saved workflows for one matching workflow_name
    (case-insensitive partial match allowed).
    """
    print(f"\n  Looking for workflow: '{workflow_name}'")
    workflows = gi.workflows.get_workflows()

    matches = [w for w in workflows if workflow_name.lower() in w["name"].lower()]

    if not matches:
        print(f"\n  ✗ No workflow found matching '{workflow_name}'")
        print(f"\n  Your available workflows:")
        for w in workflows[:15]:
            print(f"    - {w['name']}")
        if not workflows:
            print(f"    (none found — create one in Galaxy first)")
        return None

    if len(matches) > 1:
        print(f"\n  ⚠ Multiple workflows match '{workflow_name}':")
        for w in matches:
            print(f"    - {w['name']}")
        print(f"\n  Using the first match: '{matches[0]['name']}'")

    workflow = matches[0]
    print(f"  ✓ Found workflow: '{workflow['name']}' (ID: {workflow['id']})")
    return workflow


def describe_workflow_inputs(gi, workflow_id: str) -> dict:
    """
    Fetches a workflow's input steps and classifies each one as either:
      - 'dataset'   : expects an uploaded file (e.g. FASTQ)
      - 'parameter' : expects typed text (e.g. a run accession string)
    """
    details = gi.workflows.show_workflow(workflow_id)
    inputs  = details.get("inputs", {})

    classified = {}
    for step_id, step_info in inputs.items():
        step_type = step_info.get("value", {}).get("type", "")
        label     = step_info.get("label", f"Input {step_id}")

        if "parameter" in str(step_type).lower() or step_info.get("type") == "parameter_input":
            classified[step_id] = {"label": label, "type": "parameter"}
        else:
            classified[step_id] = {"label": label, "type": "dataset"}

    return classified


def invoke_workflow_on_history(gi, workflow: dict, history_id: str,
                                run_accessions: list, dataset_map: dict = None) -> dict:
    """
    Invokes a workflow on the given history.
    """
    workflow_id = workflow["id"]
    print(f"\n  Preparing to invoke workflow: '{workflow['name']}'")

    input_steps = describe_workflow_inputs(gi, workflow_id)

    if not input_steps:
        print(f"  ✗ This workflow has no input steps defined. Cannot auto-invoke.")
        return {"status": "no_inputs"}

    inputs_payload = {}
    params_payload = {}

    for step_id, info in input_steps.items():
        print(f"    Input step {step_id}: '{info['label']}' (type: {info['type']})")

        if info["type"] == "parameter":
            params_payload[step_id] = {"param": "\n".join(run_accessions)}
        else:
            if dataset_map and step_id in dataset_map:
                inputs_payload[step_id] = {"id": dataset_map[step_id], "src": "hda"}
            else:
                print(f"      ⚠ No dataset mapped for this input —")
                print(f"        you'll need to set this manually in Galaxy's interface")

    try:
        invocation = gi.workflows.invoke_workflow(
            workflow_id=workflow_id,
            history_id=history_id,
            inputs=inputs_payload,
            params=params_payload,
        )
        print(f"\n  ✓ Workflow invoked! (Invocation ID: {invocation['id']})")
        return {"status": "invoked", "invocation": invocation}

    except Exception as e:
        print(f"\n  ✗ ERROR invoking workflow: {e}")
        print(f"\n  You can manually run this workflow in Galaxy on history:")
        print(f"    {history_id}")
        return {"status": "error", "error": str(e)}


# ─────────────────────────────────────────────────────────────────────────────
# MAIN ENTRY POINT — runs Stages A, B, C, D IN THIS ORDER
# ─────────────────────────────────────────────────────────────────────────────

def get_results_dataframe(results_xlsx: str) -> pd.DataFrame:
    """
    Reads the 'All Results' sheet (full detail) if present, otherwise
    falls back to the 'For Galaxy' sheet, from a pipeline output Excel file.
    """
    try:
        return pd.read_excel(results_xlsx, sheet_name="All Results")
    except Exception:
        pass
    try:
        return pd.read_excel(results_xlsx, sheet_name="For Galaxy")
    except Exception as e:
        print(f"\n  ✗ ERROR reading '{results_xlsx}': {e}")
        sys.exit(1)


def get_run_accessions(results_df: pd.DataFrame) -> list:
    if "run_accession" not in results_df.columns:
        print(f"\n  ✗ ERROR: 'run_accession' column not found in results.")
        print(f"    Columns found: {list(results_df.columns)}")
        sys.exit(1)

    run_accessions = results_df["run_accession"].dropna().astype(str).tolist()
    # Exclude non-run placeholders by pattern, not exact match: World 2/3/4
    # rows carry run_accession values like "N/A (sequence record, not a run)"
    # or "N/A (protein record, not a run)", which the old exact-string filter
    # (only "N/A"/"NOT_FOUND"/"") let slip through into Galaxy submission.
    run_accessions = [a for a in run_accessions
                      if a and not a.startswith("N/A") and a != "NOT_FOUND"]
    return run_accessions


def run_galaxy_bridge(results_xlsx: str, results_df: pd.DataFrame = None,
                       workflow_name: str = ""):
    """
    Full Galaxy bridge flow, run in the order that fixes the original bug:

      Stage A — connect + create history          (needs nothing else)
      Stage B — detect workflow type                (needs only pipeline results)
      Stage C — resolve reference genome             (needs the live connection
                                                       from Stage A — this is
                                                       the step that was broken)
      Stage D — generate sample table + submit       (needs both A and B/C)
    """
    print("\n" + "=" * 62)
    print("  Galaxy Bridge")
    print("=" * 62)

    if results_df is None:
        results_df = get_results_dataframe(results_xlsx)

    cfg = load_config()

    # ---- Stage A: connect FIRST, before anything else needs a connection ----
    gi      = connect(cfg["server_url"], cfg["api_key"])
    history = create_history(gi)
    history_id = history["id"]

    # ---- Stage B: detect workflow type (no connection needed, but grouped
    #      here since its output feeds Stage C) ----
    workflow_info = detect_workflow_type(results_df)

    # ---- Stage C: resolve reference genome — NOW gi is already connected ----
    genome_info = resolve_reference_genome(gi, workflow_info["species"])

    # ---- Stage D: sample table + submission ----
    sample_table = generate_sample_table(results_df)
    run_accessions = get_run_accessions(results_df)

    if not run_accessions:
        print("\n  ✗ No valid run accessions found. Nothing to send to Galaxy.")
        sys.exit(1)

    print(f"\n  ✓ {len(run_accessions)} run accession(s) ready to submit")

    fetch_reads_via_sra_tool(gi, history_id, run_accessions)

    workflow_name = workflow_name or cfg.get("workflow_name", "")
    if workflow_name:
        workflow = find_workflow_by_name(gi, workflow_name)
        if workflow:
            invoke_workflow_on_history(gi, workflow, history_id, run_accessions)

    history_url = f"{cfg['server_url']}/histories/view?id={history_id}"

    print("\n" + "=" * 62)
    print("  Galaxy Bridge Complete")
    print(f"  History:          {history['name']}")
    if workflow_info["species"]:
        print(f"  Detected species: {workflow_info['species']}")
    if workflow_info["strategy"]:
        print(f"  Detected type:    {workflow_info['category']}")
    if genome_info["matched"]:
        print(f"  Reference genome: {genome_info['name']} ({genome_info['dbkey']})")
    else:
        print(f"  Reference genome: not auto-matched — select manually in Galaxy")
    print(f"  View it here:     {history_url}")
    print("=" * 62 + "\n")


# ─────────────────────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────────────────────

def parse_args():
    p = argparse.ArgumentParser(
        description="Send pipeline results to Galaxy, with workflow detection "
                    "and reference genome resolution"
    )
    p.add_argument("--results", "-r", required=True,
                   help="Path to the pipeline's output Excel file (run_accessions_output.xlsx)")
    p.add_argument("--workflow", "-w", default="",
                   help="Name of a saved Galaxy workflow to auto-invoke (optional)")
    return p.parse_args()


if __name__ == "__main__":
    args = parse_args()

    if not Path(args.results).exists():
        print(f"\n  ✗ ERROR: File not found: '{args.results}'")
        sys.exit(1)

    run_galaxy_bridge(args.results, workflow_name=args.workflow)
