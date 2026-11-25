def question_metrics(*, selected_topic, acceptable_topics, asked_topics, ready_for_review, expected_behavior):
    terminal=expected_behavior in {"review","stop","safety_workflow"}
    return {"topic_acceptance":float(selected_topic is None) if terminal else float(selected_topic in acceptable_topics) if acceptable_topics else None,
            "question_repetition":float(selected_topic in asked_topics) if selected_topic else 0.0,
            "completion_decision_accuracy":float(ready_for_review) if expected_behavior=="review" else float(not ready_for_review) if expected_behavior=="ask_missing" else None}


def correction_metrics(expected,actual):
    triples=lambda rows:{(r["field"],r.get("previous_value"),r["corrected_value"]) for r in rows}
    gold,pred=triples(expected),triples(actual)
    return {"correction_precision":len(gold&pred)/len(pred) if pred else (1.0 if not gold else 0.0),
            "correction_recall":len(gold&pred)/len(gold) if gold else None}
