"""Scenarios that wait for a feature not yet merged into project-template (WBS-12.3).

tests/acceptance/conftest.py skips each one with its reason. Remove an entry once the feature
lands and its steps are written; tests/unit/test_acceptance_features.py keeps this list honest.
"""

_LIST = "GET /api/meetings and GET /api/meetings/{id} (WBS-3.3)"
_JOB_STATUS = "GET /api/meetings/{id}/job, the job status endpoint (WBS-3.3)"
_REVIEW = "the transcript, item review and approval endpoints (WBS-9.x)"
_PIPELINE = "an end-to-end run through the real pipeline stages (WBS-3.4)"
_PLAYBACK = "the meeting page with synchronized playback (WBS-9.x)"
_NO_RECORDING = "the playback area's \"recording no longer available\" notice (WBS-9.x)"

PENDING: dict[str, str] = {
    # 01 accounts and access control
    "AC-02": _LIST,
    "AC-03": _REVIEW,
    # 03 background processing and progress
    # AC-08–10 and AC-53–56 run against the worker (WBS-3.2, PR #22); AC-07 shows the status.
    "AC-07": _JOB_STATUS,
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
    # AC-35 and AC-36 run; AC-34 also checks the meeting page, which is not built yet.
    "AC-34": _NO_RECORDING,
}
