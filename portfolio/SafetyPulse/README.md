# Example documents

Independent portfolio simulation | Fictional records.

These files were produced by the app from one demo workspace, as Casey Brooks (HSE coordinator), with records as of
December 22, 2026. No real consultation, approval or safety outcome is described.

| File | What it is |
|---|---|
| `SafetyPulse_Program.docx`, `.pdf` | Improvement proposal for `CHG-001`, with the draft procedure, forms and messages attached |
| `SafetyPulse_Committee.docx`, `.pdf` | Agenda, draft minutes and follow-up for `MTG-001` |
| `SafetyPulse_Briefing.pptx`, `.pdf` | Four slides with speaker notes and an editable chart |
| `SafetyPulse_Management.xlsx` | Management workbook for the 90 days to December 22, 2026 |
| `completed-case/` | The same documents for the finished case (`CHG-101`, `MTG-101`) |
| `templates/` | Blank agenda and minutes, inspection record and incident report |

In the workbook, `Quality Checks` recounts the server figures with formulas. Change the yellow review date to see what would be
overdue on another day; the exported snapshot does not change.

To make the set again, from `backend/` with a migrated database:

```bash
uv run python -m app.exports.examples ../portfolio/SafetyPulse
```

The app writes formulas without stored results. For this set, LibreOffice calculated them and
`tools/office/fill_values.py` stored the results beside the formulas, so every viewer shows them.
