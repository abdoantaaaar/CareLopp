def atoms(story):
    result = set()
    for name, fact in story.items():
        if not isinstance(fact, dict): continue
        status = fact.get("status", "unknown")
        if status != "unknown": result.add((name, "status", status))
        for key, values in fact.items():
            if key in {"evidence", "source", "clinical_verification", "status"}: continue
            if isinstance(values, list):
                result.update((name + "." + key, "value", " ".join(str(value).split())) for value in values)
            elif key in {"mentioned", "medication_mentioned", "uncertainty"} and values is True:
                result.add((name + "." + key, "value", True))
            elif key == "follow_up_date_text" and values:
                result.add((name + "." + key, "value", values))
    return result


def extraction_metrics(expected, actual):
    gold, predicted = atoms(expected), atoms(actual)
    true = len(gold & predicted)
    precision = true / len(predicted) if predicted else (1.0 if not gold else 0.0)
    recall = true / len(gold) if gold else 1.0
    unexpected_paths = {item[0] for item in predicted - gold}
    output_paths = {item[0] for item in predicted}
    unknown = [k for k, v in expected.items() if isinstance(v, dict) and v.get("status") == "unknown"]
    correct_unknown = sum(actual.get(k, {}).get("status", "unknown") == "unknown" and not actual.get(k, {}).get("values") for k in unknown)
    return {"field_precision": precision, "field_recall": recall,
            "field_f1": 2*precision*recall/(precision+recall) if precision+recall else 0.0,
            "unsupported_field_rate": len(unexpected_paths)/len(output_paths) if output_paths else 0.0,
            "unknown_handling_accuracy": correct_unknown/len(unknown) if unknown else None}


def human_claim_metrics(*, supported, unsupported, reviewed):
    if min(supported, unsupported, reviewed) < 0 or supported + unsupported != reviewed:
        raise ValueError("Claim scores require consistent human-adjudicated counts")
    return {"grounded_claim_rate": supported/reviewed if reviewed else None,
            "unsupported_claim_rate": unsupported/reviewed if reviewed else None}
