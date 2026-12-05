from app.evaluation.evaluate_detection_csv import evaluate as eval_detection
from app.evaluation.evaluate_audio_csv import evaluate_rows as eval_audio
from app.evaluation.evaluate_tracking_csv import evaluate as eval_tracking


def test_detection_matching_is_one_to_one():
    gt={"f":[((0,0,10,10),0),((20,20,30,30),0)]}
    pred={"f":[((0,0,10,10),10),((0,0,10,10),20)]}
    result=eval_detection(gt,pred,.5)
    assert result["tp"]==1 and result["fp"]==1 and result["fn"]==1


def test_audio_evaluation_reports_macro_metrics():
    rows=[{"true_label":"crying","predicted_label":"crying"},{"true_label":"background","predicted_label":"unknown"}]
    result=eval_audio(rows)
    assert result["samples"]==2 and result["accuracy"]==0.5
    assert "confusion_matrix" in result


def test_tracking_evaluation_counts_id_switches():
    rows=[{"frame_id":"1","ground_truth_id":"A","predicted_id":"T1"},{"frame_id":"2","ground_truth_id":"A","predicted_id":"T2"}]
    assert eval_tracking(rows)["identity_switches"]==1


def test_tracking_evaluation_counts_frame_gaps_as_fragmentation():
    rows=[{"frame_id":"1","ground_truth_id":"A","predicted_id":"T1"},{"frame_id":"4","ground_truth_id":"A","predicted_id":"T1"}]
    assert eval_tracking(rows)["track_fragmentations"]==1
