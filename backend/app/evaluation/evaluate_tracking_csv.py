"""Measure anonymous tracker continuity on manually annotated frames.
CSV columns: frame_id,ground_truth_id,predicted_id. Use one row per matched person/frame.
Reports ID switches and gap-based fragmentation only; not full MOTChallenge metrics.
"""
import csv, json, sys
from pathlib import Path

def evaluate(rows):
    def frame_key(value):
        try: return float(value)
        except (TypeError,ValueError): return str(value)
    rows=sorted(rows,key=lambda r:(str(r["ground_truth_id"]),frame_key(r["frame_id"])))
    last={}; switches=0; fragments=0; observations=0
    for r in rows:
        gt=str(r["ground_truth_id"]); pred=str(r["predicted_id"]); frame=frame_key(r["frame_id"])
        if pred in ("", "unknown", "None"): continue
        observations+=1
        if gt in last:
            old_pred,old_frame=last[gt]
            if old_pred != pred: switches+=1
            try:
                if float(frame)-float(old_frame)>1: fragments+=1
            except (TypeError,ValueError): pass
        last[gt]=(pred,frame)
    return {"status":"measured_on_manual_track_labels","task":"anonymous_tracking_continuity","matched_observations":observations,
            "identity_switches":switches,"track_fragmentations":fragments,
            "note":"This limited diagnostic counts ID changes and gaps among supplied matched rows; it is not IDF1, HOTA, or a full MOT benchmark."}

def main(argv):
    if len(argv)<2: raise SystemExit("Usage: python evaluate_tracking_csv.py labelled_tracks.csv [--output tracking_results.json]")
    with open(argv[1],newline="",encoding="utf-8") as f: rows=list(csv.DictReader(f))
    if not rows: raise SystemExit("No labelled track rows found")
    result=evaluate(rows); print(json.dumps(result,indent=2))
    if "--output" in argv: Path(argv[argv.index("--output")+1]).write_text(json.dumps(result,indent=2),encoding="utf-8")
if __name__=="__main__": main(sys.argv)
