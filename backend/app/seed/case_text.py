"""Written content for the two documented improvement cases. Fictional, and about recordkeeping only."""

from __future__ import annotations

NOTE = (
    "> **Fictional record.** Written for a demo organization. It covers how follow-up is recorded. "
    "It gives no site safety instructions."
)


def procedure(title: str, *sections: str) -> str:
    return "\n\n".join([f"# {title}", NOTE, *[s.strip() for s in sections]]) + "\n"


# ---- PROC-001 ----------------------------------------------------------------------------------------------
PROC_001_TITLE = "Inspection Finding Follow-up Procedure"
_PURPOSE_001 = """## 1. Purpose

This procedure describes how a finding from an inspection or walkthrough is recorded and followed up until it is closed."""

PROC_001_V1 = procedure(
    PROC_001_TITLE,
    _PURPOSE_001,
    """## 2. Roles

- Program owner: assigns the follow-up and updates the status.
- HSE coordinator: keeps the findings register.""",
    """## 3. Record fields

- Finding, area, date found and status.
- A completion note once the work is done.""",
    """## 4. Review sequence

1. The program owner records the finding and assigns it.
2. The assigned person adds a completion note.
3. The HSE coordinator marks the finding resolved.""",
    """## 5. Returning or reopening a record

- If a completion note is unclear, ask the assigned person for more information.""",
    """## 6. Review frequency

- The HSE coordinator looks through open findings each quarter.""",
)

PROC_001_V2 = procedure(
    PROC_001_TITLE,
    _PURPOSE_001,
    """## 2. Roles

- Program owner: assigns the follow-up and updates the status.
- Assigned person: completes the work and submits the completion record.
- Verifier: an HSE coordinator or manager who did not do the work.
- HSE coordinator: keeps the findings register.""",
    """## 3. Record fields

- Finding, area, date found and status.
- A completion note once the work is done.
- Verifier and verification date.""",
    """## 4. Review sequence

1. The program owner records the finding and assigns it.
2. The assigned person adds a completion note.
3. The verifier checks the note and records the date.
4. The HSE coordinator marks the finding closed.""",
    """## 5. Returning or reopening a record

- The verifier returns an incomplete submission for correction.""",
    """## 6. Review frequency

- The HSE coordinator looks through open findings each month.""",
)

PROC_001_V3 = procedure(
    PROC_001_TITLE,
    _PURPOSE_001,
    """## 2. Roles

- Program owner: assigns the follow-up, and names the next owner whenever a record is returned.
- Assigned person: completes the work and submits the completion record.
- Verifier: an HSE coordinator or manager who did not do the work.
- HSE coordinator: keeps the findings register and reports exceptions to the committee.""",
    """## 3. Record fields

- Finding, area, date found, assigned person and due date.
- What was done, and an evidence reference that someone else can open.
- Verifier, decision and decision date. A return also needs a reason.
- “Resolved” or “done” on its own is a comment, not evidence.""",
    """## 4. Review sequence

1. The program owner records the finding, assigns it and sets a due date.
2. The assigned person submits what was done with an evidence reference.
3. The verifier opens the evidence, then verifies or returns the submission.
4. The finding closes only when evidence, verifier and date are all recorded.""",
    """## 5. Returning or reopening a record

- The verifier returns an incomplete submission with a reason. The program owner names who will act and a new follow-up date within two working days.
- A verified record can be reopened if its evidence proves wrong. The earlier submission and decision stay on the record.""",
    """## 6. Review frequency

- The HSE coordinator reviews open, overdue, returned and incomplete records each month.
- Exceptions go on the next committee agenda with the record number and owner.""",
)

FEEDBACK_001 = {
    "field": (
        "When a submission comes back, who picks it up? My crews rotate, so the person who sent it in may have "
        "moved to another site.",
        "The program owner now names who will act and sets a new follow-up date within two working days of the return.",
        "5. Returning or reopening a record",
    ),
    "hse": (
        "Is “resolved” enough as evidence? The draft asks for a completion note and a verifier, but the verifier "
        "would have nothing to check.",
        "No. The record now needs an evidence reference that someone else can open. The verifier returns a "
        "submission without one and states the reason.",
        "3. Record fields; 4. Review sequence",
    ),
    "committee": (
        "How will the committee know if incomplete records keep appearing?",
        "The coordinator reviews exceptions monthly in the register and lists them on the next committee agenda with "
        "the record number and owner.",
        "6. Review frequency",
    ),
}

MINUTES_001 = """# Corporate HSE Committee: follow-up records review

Simulated meeting. Names are fictional personas.

## 1. Record gap in OBS-001

The coordinator presented OBS-001. A walkthrough noted materials in a designated access route. The source record says “resolved” but holds no evidence, verifier or date. A similar concern was noted in a later review of the same area.

The committee cannot tell from the record whether the first concern was dealt with. Members agreed to treat the note as a gap, not as a closed item.

## 2. Current follow-up procedure

PROC-001 revision 1.0 allows a finding to be marked resolved on the strength of a completion note. It does not ask for evidence or an independent check, and it does not say who acts when a note is unclear.

## Decisions

- DEC-001: Review the incomplete follow-up records and report which fields are missing. Tracked as ACT-001.
- DEC-002: Propose a revised follow-up procedure through change control. Tracked as CHG-001.

## Open questions

- Who takes over a returned record when the original owner has moved to another site?
- Should older records with no verifier be completed, or listed as exceptions?
- How often should the committee see the exceptions list?

## Next review

The committee will look at the exceptions list and the state of the proposal at its next quarterly meeting.
"""

SUPERVISORS_001 = (
    "Proposed change to inspection follow-up records",
    """What changes: a finding will close only when the record holds an evidence reference, a verifier and a date. A note that says “resolved” will be returned.

When: on {start}, if the committee approves the proposal. Until then, keep using revision 1.0.

What you need to do: name an owner and a due date for each finding. If a record is returned, name who will act and a new date within two working days.

Questions: contact the HSE coordinator for your unit.

Feedback wanted by {feedback}: would the two-day reassignment work for crews that rotate between sites?""",
)
WORKERS_001 = (
    "Closing out a finding: what to include",
    """We are planning a small change to how follow-up is recorded.

If you are asked to fix something found on a walkthrough, write down what you did and add a reference someone else can open, such as a photo number or form number. Someone who did not do the work will check it.

If something is missing, the record comes back with a reason. That is about the record, not about you.

This would start on {start}. Your supervisor or HSE coordinator can answer questions. Tell them if any part of the form is hard to fill in on site.""",
)

CHANGE_001 = {
    "reason": "OBS-001 is marked “resolved” with no evidence, verifier or date, and a similar concern came up later. "
    "The current procedure allows this. The committee asked for a proposal (MTG-001).",
    "current_state": "PROC-001 revision 1.0: the assigned person adds a completion note and the coordinator marks "
    "the finding resolved. No evidence reference, independent check or date is required.",
    "proposed_state": "Close a finding only when the record holds an evidence reference, an independent verifier and "
    "a decision date. Return incomplete submissions with a reason, a named owner and a new follow-up date.",
    "impact_people": "Program owners reassign returned records within two working days. Coordinators spend more time "
    "checking evidence, estimated at 10 minutes for each submission (planning assumption).",
    "impact_processes": "Adds one check before closure and a monthly exceptions review. No new approval level.",
    "impact_documentation": "PROC-001 needs a new revision. The inspection record form gains evidence, verifier and "
    "decision date fields.",
    "impact_training": "A 15-minute briefing for supervisors and a one-page note for crews. No course is needed.",
    "impact_safety_environment": "Affects recordkeeping only. It does not change how site hazards are controlled.",
    "risk_summary": "Records may queue with a verifier at busy times. Crews without a connection may submit late. "
    "Both would show in the review queue.",
    "implementation_plan": "1. Brief supervisors and crews (HSE coordinator, week 1). 2. Update the inspection record "
    "form (program owner, week 2). 3. Publish the revised procedure (HSE coordinator, week 3). "
    "4. Start the follow-up period.",
    "communication_training_needs": "Supervisor announcement and crew briefing are drafted with this change. "
    "Drafts are reviewed with the proposal and are not sent by the system.",
    "rollback_plan": "Return to revision 1.0 through document control. Records already submitted keep their evidence.",
    "effectiveness_review_plan": "Compare documentation completeness for a 90-day follow-up period with the 90-day "
    "baseline, using the same definition and program. Read returned submissions to see which fields are missed.",
    "success_criteria": "Documentation completeness of 90% or more over the follow-up period (illustrative target), "
    "and no finding closed without evidence, verifier and date.",
}

# ---- PROC-101 ----------------------------------------------------------------------------------------------
PROC_101_TITLE = "Drill Debrief Follow-up Procedure"
_PURPOSE_101 = """## 1. Purpose

This procedure describes how an item raised in a drill debrief is recorded and followed up until it is closed."""

PROC_101_V1 = procedure(
    PROC_101_TITLE,
    _PURPOSE_101,
    """## 2. Roles

- Program owner: lists the debrief items and updates their status.
- HSE coordinator: files the debrief record.""",
    """## 3. Record fields

- Debrief item, drill date and status.""",
    """## 4. Review sequence

1. The program owner lists the items after the debrief.
2. Each item is marked closed when the program owner is told it is done.""",
    """## 5. Returning or reopening a record

- Unclear items are raised at the next debrief.""",
    """## 6. Review frequency

- Items are reviewed at the next quarterly debrief.""",
)
PROC_101_V2 = procedure(
    PROC_101_TITLE,
    _PURPOSE_101,
    """## 2. Roles

- Program owner: turns each debrief item into an action with one owner and a due date.
- Assigned person: completes the item and submits the completion record.
- Verifier: an HSE coordinator or manager who did not do the work.
- HSE coordinator: files the debrief record and reviews open items.""",
    """## 3. Record fields

- Debrief item, drill date, assigned person and due date.
- What was done, and an evidence reference that someone else can open.
- Verifier, decision and decision date. A return also needs a reason.""",
    """## 4. Review sequence

1. The program owner raises one action for each debrief item.
2. The assigned person submits what was done with an evidence reference.
3. The verifier opens the evidence, then verifies or returns the submission.
4. The item closes only when evidence, verifier and date are all recorded.""",
    """## 5. Returning or reopening a record

- An incomplete submission is returned with a reason to the same owner, or to a new owner named by the program owner.
- A verified item can be reopened if its evidence proves wrong. The earlier submission and decision stay on the record.""",
    """## 6. Review frequency

- The HSE coordinator reviews open and returned items each month until the next drill.""",
)
FEEDBACK_101 = (
    "Some debrief items cover more than one crew. Who signs those off?",
    "Each item now becomes one action with one owner. An item that covers two crews is split into two actions.",
    "2. Roles; 4. Review sequence",
)
MINUTES_101 = """# Corporate HSE Committee: drill debrief records

Simulated meeting. Names are fictional personas.

## 1. Record gap in OBS-101

The coordinator presented OBS-101. After a drill, the debrief noted stored materials beside an assembly route. The item was marked “closed” in the debrief notes with no evidence, verifier or date.

## 2. Follow-up on debrief items

Debrief items are listed in the notes but are not tracked one by one. Members agreed that each item needs an owner and an independent check.

## Decisions

- DEC-101: Review the last set of debrief items and report which closure details are missing. Tracked as ACT-101.
- DEC-102: Propose a revised debrief follow-up procedure through change control. Tracked as CHG-101.

## Open questions

- Should items that involve more than one crew be split?
"""
AMENDMENT_101 = """- DEC-103: From the next drill, raise one action for each debrief item so that it can be tracked and verified.
"""
MINUTES_101_V2 = MINUTES_101.replace("\n## Open questions", AMENDMENT_101 + "\n## Open questions")
SUPERVISORS_101 = (
    "Drill debrief items will be tracked as actions",
    """What changes: each drill debrief item becomes an action with one owner and a due date. It closes when a verifier has checked the evidence.

When: from {start}.

What you need to do: check that items for your crew have the right owner. If an item covers two crews, ask for it to be split.

Questions and feedback: contact the HSE coordinator. Tell us if a due date falls while a crew is off site.""",
)
WORKERS_101 = (
    "What happens after a drill debrief",
    """From {start}, anything raised at a drill debrief will have one person's name against it.

If it is yours, record what you did and add a reference someone else can open. Someone who did not do the work will check it. If something is missing, it comes back with a reason.

Ask your supervisor or HSE coordinator if you are unsure what to include, or if the form does not fit the item.""",
)
CHANGE_101 = {
    "reason": "OBS-101 was marked “closed” in debrief notes with no evidence, verifier or date. "
    "The committee asked for a proposal (MTG-101).",
    "current_state": "PROC-101 revision 1.0: items are listed in the debrief notes and marked closed when the program "
    "owner hears they are done.",
    "proposed_state": "Track each debrief item as an action with one owner. Close it only when evidence, an "
    "independent verifier and a decision date are recorded.",
    "impact_people": "The program owner raises one action for each item. Coordinators verify evidence as part of "
    "their monthly review.",
    "impact_processes": "Replaces the list in the debrief notes. The quarterly debrief itself does not change.",
    "impact_documentation": "PROC-101 needs a new revision. The debrief record form gains an action reference.",
    "impact_training": "A short briefing for program owners and supervisors.",
    "impact_safety_environment": "Affects recordkeeping only. It does not change how drills are run.",
    "risk_summary": "Small items could take longer to close than before. Monthly review shows any that stall.",
    "implementation_plan": "1. Brief supervisors (HSE coordinator, week 1). 2. Update the debrief record form "
    "(program owner, week 2). 3. Publish the revised procedure (HSE coordinator, week 3).",
    "communication_training_needs": "Supervisor announcement and crew briefing drafted with this change.",
    "rollback_plan": "Return to revision 1.0 through document control. Actions already raised stay open until verified.",
    "effectiveness_review_plan": "Compare documentation completeness for the 90 days after rollout with the 90-day "
    "baseline, using the same definition and program.",
    "success_criteria": "Documentation completeness of 90% or more over the follow-up period (illustrative target).",
}
