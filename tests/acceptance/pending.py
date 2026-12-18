"""Scenarios that wait for a feature not yet merged into project-template (WBS-12.3).

tests/acceptance/conftest.py skips each one with its reason. Remove an entry once the feature
lands and its steps are written; tests/unit/test_acceptance_features.py keeps this list honest.
"""

_LIST = "GET /api/meetings and GET /api/meetings/{id} (WBS-2.1, PR #26)"
_UPLOAD = "upload and delete endpoints (WBS-2.1, PR #26)"
_JOBS = "the job queue and progress endpoint (WBS-3.2, PR #22)"
_REVIEW = "the transcript, item review and approval endpoints (WBS-9.x)"
_PIPELINE = "an end-to-end processing run (WBS-2.1 #26 and WBS-3.2 #22)"
_PLAYBACK = "the meeting page with synchronized playback (WBS-9.x)"

PENDING: dict[str, str] = {
    # 01 accounts and access control
    "AC-02": _LIST,
    "AC-03": _REVIEW,
    # 02 recording upload
    **dict.fromkeys(["AC-05", "AC-06", "AC-49"], _UPLOAD),
    # 03 background processing and progress
    **dict.fromkeys(["AC-07", "AC-08", "AC-09", "AC-10", "AC-53", "AC-54", "AC-55", "AC-56"], _JOBS),
    # 04 transcript and speakers, 05 masking, 06 extraction
    **dict.fromkeys(
        ["AC-11", "AC-12", "AC-13", "AC-43", "AC-14", "AC-15", "AC-39", "AC-40", "AC-16",
         "AC-17", "AC-48"],
        _PIPELINE,
    ),
    # 07 review and approval
    **dict.fromkeys(["AC-18", "AC-19", "AC-20", "AC-51", "AC-52"], _REVIEW),
    # 09 dashboard and playback
    **dict.fromkeys(["AC-27", "AC-28", "AC-29"], _PLAYBACK),
    # 10 meeting access and data lifecycle
    **dict.fromkeys(["AC-30", "AC-31", "AC-32", "AC-33"], _LIST),
    **dict.fromkeys(["AC-34", "AC-35", "AC-36"], _UPLOAD),
}
