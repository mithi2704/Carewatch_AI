"""Evaluate audio event labels against human-labelled clips.
CSV columns: clip_id,true_label,predicted_label; optional latency_ms.
Use `unknown` when the model abstains. This reports sample metrics only.
"""
import csv, json, sys
from pathlib import Path

def evaluate_rows(rows):
    classes=sorted({r["true_label"] for r in rows})
    predicted=sorted({r["predicted_label"] for r in rows})
    columns=sorted(set(classes)|set(predicted))
    matrix={a:{b:0 for b in columns} for a in classes}; lat=[]
    for r in rows:
        y,p=r["true_label"],r["predicted_label"]
        if y not in matrix or p not in matrix[y]: raise ValueError("Missing or invalid class label")
        matrix[y][p]+=1
        if r.get("latency_ms") not in (None,""): lat.append(float(r["latency_ms"]))
    total=len(rows); correct=sum(matrix[k].get(k,0) for k in classes)
    per={}; ps=[]; rs=[]; fs=[]
    for k in classes:
        tp=matrix[k].get(k,0)
        fp=sum(matrix[y].get(k,0) for y in classes if y!=k)
        fn=sum(v for label,v in matrix[k].items() if label!=k)
        precision=tp/(tp+fp) if tp+fp else 0; recall=tp/(tp+fn) if tp+fn else 0
        f1=2*precision*recall/(precision+recall) if precision+recall else 0
        per[k]={"precision":precision,"recall":recall,"f1":f1,"support":sum(matrix[k].values())}
        ps.append(precision); rs.append(recall); fs.append(f1)
    return {"status":"measured_on_human_labelled_clips","task":"audio_event_classification","samples":total,
            "labels":classes,"accuracy":correct/total if total else 0,
            "macro_precision":sum(ps)/len(ps) if ps else 0,"macro_recall":sum(rs)/len(rs) if rs else 0,
            "macro_f1":sum(fs)/len(fs) if fs else 0,"per_class":per,"confusion_matrix":matrix,
            "mean_prediction_latency_ms":sum(lat)/len(lat) if lat else None,
            "note":"Sound labels are potential indicators only. Results apply only to these labelled clips; not diagnosis or proof of distress."}

def main(argv):
    if len(argv)<2: raise SystemExit("Usage: python evaluate_audio_csv.py labelled_predictions.csv [--output results.json]")
    with open(argv[1],newline="",encoding="utf-8") as f: rows=list(csv.DictReader(f))
    if not rows: raise SystemExit("No labelled rows found")
    result=evaluate_rows(rows); print(json.dumps(result,indent=2))
    if "--output" in argv: Path(argv[argv.index("--output")+1]).write_text(json.dumps(result,indent=2),encoding="utf-8")
if __name__=="__main__": main(sys.argv)
