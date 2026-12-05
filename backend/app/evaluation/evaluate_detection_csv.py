"""Evaluate person boxes against manually labelled frames.
CSV columns: frame_id,x1,y1,x2,y2. Prediction CSV may include latency_ms.
Run: python evaluate_detection_csv.py gt.csv predictions.csv [iou_threshold] [--output results.json]
"""
import csv, sys, json
from pathlib import Path

def read_rows(path):
    out={}
    with open(path,newline="",encoding="utf-8") as f:
        for r in csv.DictReader(f):
            box=tuple(float(r[k]) for k in ("x1","y1","x2","y2"))
            if box[2] <= box[0] or box[3] <= box[1]: raise ValueError(f"Invalid box in {path}: {r}")
            out.setdefault(str(r["frame_id"]),[]).append((box,float(r.get("latency_ms") or 0)))
    return out

def iou(a,b):
    x1=max(a[0],b[0]); y1=max(a[1],b[1]); x2=min(a[2],b[2]); y2=min(a[3],b[3])
    inter=max(0,x2-x1)*max(0,y2-y1)
    area_a=max(0,a[2]-a[0])*max(0,a[3]-a[1]); area_b=max(0,b[2]-b[0])*max(0,b[3]-b[1])
    union=area_a+area_b-inter
    return inter/union if union else 0

def evaluate(gt,pred,threshold=.5):
    if not 0 < threshold <= 1: raise ValueError("IoU threshold must be in (0,1]")
    tp=fp=fn=0; lat=[]
    for frame in sorted(set(gt)|set(pred)):
        truths=[x[0] for x in gt.get(frame,[])]; guesses=pred.get(frame,[])
        lat.extend(x[1] for x in guesses if x[1]>0)
        # Greedy global IoU ordering ensures the best available one-to-one matches.
        pairs=sorted(((iou(box,t),pi,gi) for pi,(box,_) in enumerate(guesses) for gi,t in enumerate(truths)), reverse=True)
        used_p=set(); used_g=set()
        for score,pi,gi in pairs:
            if score < threshold: break
            if pi not in used_p and gi not in used_g:
                used_p.add(pi); used_g.add(gi)
        tp += len(used_p); fp += len(guesses)-len(used_p); fn += len(truths)-len(used_g)
    precision=tp/(tp+fp) if tp+fp else 0; recall=tp/(tp+fn) if tp+fn else 0
    f1=2*precision*recall/(precision+recall) if precision+recall else 0
    return {"status":"measured_on_supplied_labels","task":"person_detection","iou_threshold":threshold,"tp":tp,"fp":fp,"fn":fn,
            "precision":precision,"recall":recall,"f1":f1,"mean_prediction_latency_ms":sum(lat)/len(lat) if lat else None,
            "note":"Metrics apply only to the supplied labelled sample and protocol; they are not a general accuracy or safety guarantee."}

def main(argv):
    if len(argv)<3: raise SystemExit("Usage: python evaluate_detection_csv.py ground_truth.csv predictions.csv [iou_threshold] [--output results.json]")
    gt=read_rows(argv[1]); pred=read_rows(argv[2]); threshold=.5; output=None
    args=argv[3:]
    if args and not args[0].startswith("--"): threshold=float(args.pop(0))
    if "--output" in args: output=args[args.index("--output")+1]
    result=evaluate(gt,pred,threshold); print(json.dumps(result,indent=2))
    if output: Path(output).write_text(json.dumps(result,indent=2),encoding="utf-8")
if __name__=="__main__": main(sys.argv)
