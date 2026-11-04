"""Keep scientific validation strict while allowing correction of a usable response."""
from .repair import repair_model_output, NORMALIZER_VERSION
from .validate import validate_response
from .dictionary import load_dictionary
from .compact_policy import apply_policy

PIPELINE_VERSION = "4.1-reference-evidence"


def assess(data, sample_id, truncated=False, dictionary=None):
    working, repairs = repair_model_output(data)
    dictionary=dictionary or load_dictionary()
    working,policy_repairs,policy_problems=apply_policy(working,dictionary)
    repairs.extend(policy_repairs)
    report = validate_response(working, sample_id, dictionary=dictionary, truncated=truncated)
    format_review=[x for x in repairs if x.startswith('待核格式恢复：')]
    if format_review:
        report['semantic_errors'].append('模型附加注释或层级错位已恢复，原判断仍需人工核对')
        report['ok']=False
    report['semantic_errors'].extend(policy_problems)
    if policy_problems: report['ok']=False
    # A structured response with semantic mistakes can be opened for correction.
    # Wrong sample, duplicate IDs and broken structure cannot be safely rendered.
    usable = bool(report["schema_ok"] and working.get("sample_id") == sample_id)
    if usable:
        for collection, field in (("objects", "instance_id"), ("relations", "relation_instance_id")):
            ids = [x[field] for x in working[collection]]
            usable = usable and len(ids) == len(set(ids))
    report.update(usable=usable, repairs=repairs, pipeline_version=PIPELINE_VERSION, normalizer_version=NORMALIZER_VERSION,
                  outcome="ready" if report.get("ok") else "attention" if usable else "failed")
    report["semantic_warnings"].extend(f"格式规范化：{x}" for x in repairs)
    # No T/A deletion or guessed replacement. The errors remain in working data.
    return working, report
