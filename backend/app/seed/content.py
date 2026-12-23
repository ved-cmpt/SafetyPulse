"""Fictional document text used by the seed. Not usable as workplace safety instructions."""

from __future__ import annotations

DISCLAIMER = (
    "> **Fictional demo content.** This text was written for the SafetyPulse demo. "
    "It is not a real procedure and must not be used as workplace safety instructions."
)


def body(title: str, purpose: str, sections: list[tuple[str, list[str]]], revision_note: str = "") -> str:
    lines = [f"# {title}", "", DISCLAIMER, "", "## 1. Purpose", "", purpose, ""]
    for i, (heading, items) in enumerate(sections, start=2):
        lines.append(f"## {i}. {heading}")
        lines.append("")
        for item in items:
            lines.append(f"- {item}")
        lines.append("")
    if revision_note:
        lines.extend(["## Revision note", "", revision_note, ""])
    return "\n".join(lines).rstrip() + "\n"


GOVERNANCE_POLICY_V1 = body(
    "HSE Governance Policy",
    "Describes how the fictional Northbridge Construction Group (Demo) organizes HSE program governance.",
    [
        ("Scope", ["Applies to all demo operating units.", "Covers programs, internal obligations and committees."]),
        (
            "Responsibilities",
            ["Program owners maintain their programs.", "The HSE manager approves program activation."],
        ),
        ("Review", ["This policy is reviewed every 24 months."]),
    ],
)
GOVERNANCE_POLICY_V2 = body(
    "HSE Governance Policy",
    "Describes how the fictional Northbridge Construction Group (Demo) organizes HSE program governance.",
    [
        (
            "Scope",
            [
                "Applies to all demo operating units.",
                "Covers programs, internal obligations, controlled documents and committees.",
            ],
        ),
        (
            "Responsibilities",
            [
                "Program owners maintain their programs and submit evidence for internal obligations.",
                "HSE coordinators facilitate reviews and check evidence independently.",
                "The HSE manager approves program activation, exceptions and closures.",
            ],
        ),
        ("Independence", ["No person approves, verifies or closes a record they authored or own."]),
        ("Review", ["This policy is reviewed every 24 months or after a significant organizational change."]),
    ],
)

HAZARD_BRIEFING_V1 = body(
    "Pre-Task Hazard Briefing Procedure",
    "Sets out how crews in the fictional Field Operations unit hold a short hazard briefing before work starts.",
    [
        ("Steps", ["Supervisor gathers the crew.", "Crew reviews the day's tasks.", "Briefing is recorded on paper."]),
        ("Records", ["Paper records are filed weekly."]),
    ],
)
HAZARD_BRIEFING_V2 = body(
    "Pre-Task Hazard Briefing Procedure",
    "Sets out how crews in the fictional Field Operations unit hold a short hazard briefing before work starts.",
    [
        (
            "Steps",
            [
                "Supervisor gathers the crew.",
                "Crew reviews the day's tasks and changes since the last briefing.",
                "Briefing is recorded on the briefing form FRM-xx (fictional).",
            ],
        ),
        ("Records", ["Briefing records are filed weekly and sampled monthly by the coordinator."]),
    ],
)
HAZARD_BRIEFING_V3 = body(
    "Pre-Task Hazard Briefing Procedure",
    "Sets out how crews in the fictional Field Operations unit hold a short hazard briefing before work starts.",
    [
        (
            "Steps",
            [
                "Supervisor gathers the crew.",
                "Crew reviews the day's tasks and changes since the last briefing.",
                "Crew confirms who to contact if conditions change.",
                "Briefing is recorded on the briefing form FRM-xx (fictional).",
            ],
        ),
        (
            "Records",
            [
                "Briefing records are filed weekly and sampled monthly by the coordinator.",
                "Late records are reported in the monthly hazard awareness summary.",
            ],
        ),
    ],
    "Rev 3 adds the contact confirmation step and late-record reporting.",
)

DRILL_PROCEDURE_V1 = body(
    "Emergency Drill Coordination Procedure",
    "Describes how fictional drills are scheduled, run and debriefed.",
    [
        ("Scheduling", ["Drills are scheduled quarterly by the coordinator."]),
        ("Debrief", ["A debrief record is completed within 5 working days."]),
    ],
)
DRILL_PROCEDURE_V2 = body(
    "Emergency Drill Coordination Procedure",
    "Describes how fictional drills are scheduled, run and debriefed.",
    [
        ("Scheduling", ["Drills are scheduled quarterly by the coordinator.", "Scenarios rotate between demo sites."]),
        (
            "Debrief",
            [
                "A debrief record is completed within 5 working days.",
                "Improvement actions from the debrief are logged in SafetyPulse with an owner and due date.",
            ],
        ),
    ],
)

WASTE_GUIDELINE_V1 = body(
    "Waste Segregation Guideline",
    "Explains the fictional colour-coded bin scheme used at demo sites.",
    [
        ("Bins", ["Blue: recyclables.", "Green: organics.", "Grey: general waste."]),
        ("Inspection", ["Monthly inspection summary."]),
    ],
)
WASTE_GUIDELINE_V2 = body(
    "Waste Segregation Guideline",
    "Explains the fictional colour-coded bin scheme used at demo sites.",
    [
        (
            "Bins",
            [
                "Blue: recyclables.",
                "Green: organics.",
                "Grey: general waste.",
                "Yellow: demo hazardous materials (placeholder).",
            ],
        ),
        ("Inspection", ["Monthly inspection summary.", "Photos attached to the inspection record."]),
    ],
)

BOARD_CHECKLIST_V1 = body(
    "Site Hazard Communication Board Checklist",
    "A short fictional checklist for keeping site communication boards current.",
    [("Checks", ["Board is visible.", "Contact list is current.", "Expired notices removed."])],
)
BOARD_CHECKLIST_V2 = body(
    "Site Hazard Communication Board Checklist",
    "A short fictional checklist for keeping site communication boards current.",
    [
        (
            "Checks",
            ["Board is visible.", "Contact list is current.", "Expired notices removed.", "QR code to briefing form."],
        )
    ],
)

ORIENTATION_REF_V1 = body(
    "Contractor Orientation Training Reference",
    "Outline of the fictional contractor orientation module.",
    [
        ("Modules", ["Site introduction.", "Communication channels.", "Reporting concerns."]),
        ("Records", ["Completion is logged by L&D."]),
    ],
)
DOC_CONTROL_V1 = body(
    "Document Control Procedure",
    "Describes how controlled documents are drafted, reviewed, approved and published in the demo organization.",
    [
        ("Drafting", ["The document owner drafts a revision with a change summary."]),
        (
            "Review",
            [
                "Required reviewers approve or request changes.",
                "The HSE manager gives final approval where configured.",
            ],
        ),
        (
            "Publication",
            [
                "Approved revisions are published by an HSE coordinator.",
                "The previous version is superseded and retained.",
            ],
        ),
    ],
)
MINUTES_TEMPLATE_V1 = body(
    "Committee Minutes Template",
    "Template headings for fictional committee minutes.",
    [("Headings", ["Attendance.", "Agenda items.", "Decisions."])],
)
MINUTES_TEMPLATE_V2 = body(
    "Committee Minutes Template",
    "Template headings for fictional committee minutes.",
    [
        (
            "Headings",
            [
                "Attendance (marked statuses only).",
                "Agenda items with owners.",
                "Decisions with reference codes.",
                "Actions with owner, due date and source decision.",
            ],
        )
    ],
    "Rev 2 standardizes decision and action references (change CHG-005).",
)
ENV_POLICY_V1 = body(
    "Environmental Stewardship Policy",
    "States the fictional environmental commitments of the demo organization.",
    [("Commitments", ["Reduce waste to landfill.", "Prevent spills.", "Engage contractors in stewardship."])],
)
ERGONOMIC_V1 = body(
    "Ergonomic Awareness Guideline",
    "Fictional awareness guidance for office and site-office workstations.",
    [("Topics", ["Workstation setup awareness.", "Micro-breaks.", "Reporting discomfort early."])],
)
SPILL_KIT_V1 = body(
    "Spill Response Kit Procedure",
    "Describes where fictional spill kits are kept and how they are checked.",
    [("Locations", ["Yard A gate.", "Yard B workshop."]), ("Checks", ["Quarterly inventory verification."])],
)
SUPERVISION_CHECKLIST_V1 = body(
    "Field Supervision Daily Checklist",
    "Draft fictional checklist supporting the proposed Field Supervision Standards program.",
    [("Daily checks", ["Crew briefing held.", "Access routes clear.", "Communication board current."])],
)

MINUTES_M1 = """# Corporate HSE Committee - quarterly meeting (fictional)

**Attendance:** recorded statuses only (see attendance list).

## 1. Program performance
Reviewed the dashboard. Two internal obligations were overdue; owners confirmed recovery dates.

## 2. Procedure review backlog
Agreed to prioritize the drill coordination procedure revision.

## Decisions
- DEC: Program owners to present recovery plans for overdue obligations.
- DEC: Prioritize the drill procedure revision.
"""
MINUTES_M2_V1 = """# Field Operations Safety Committee - monthly meeting (fictional)

## 1. Hazard briefing records
Late briefing records discussed.

## Decisions
- DEC: Pilot a digital briefing checklist at one demo crew.
"""
MINUTES_M2_V2 = """# Field Operations Safety Committee - monthly meeting (fictional)

## 1. Hazard briefing records
Late briefing records discussed. Coordinator to share monthly sample results.

## Decisions
- DEC: Pilot a digital briefing checklist at one demo crew.
- DEC: Refresh communication boards at all demo sites.
"""
MINUTES_M3 = """# Environmental & Wellbeing Committee (fictional)

## 1. Waste segregation results
Accuracy improving; yellow bin trial proposed.

## 2. Wellbeing campaign
Ergonomic awareness sessions well attended (marked attendance only).
"""
