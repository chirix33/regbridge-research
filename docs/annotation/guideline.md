# Tier H annotation guideline (v1, 6 Dec 2026)

**Task in one line.** For each listed item of the *new* checklist (SPIRIT 2025 for trial protocols, CONSORT 2025
for trial results reports), decide whether the *existing* text of the paper already reports what the 2025 item
asks for: **adequate**, **partial**, **absent**, or **unclear**.

You are a trained annotator, not an expert reviewer. Your labels are reference labels for a research prototype.
They are never described as expert judgements. You will not see any system output before your labels are frozen.

## 1. What is in a packet

One Excel file per paper (about 15–25 minutes each).

- **Sentences** sheet: every sentence of the paper with its ID (`sid`) and section. Use Excel's filter or
  Ctrl+F to search. Section headings are grey.
- **Items** sheet: one row per 2025 item to judge. You fill the four blue columns.
- **Item guide** sheet: the full 2025 item text and the elements listed for it in the official 2025 expanded
  checklist (PLoS Medicine 2025, CC BY 4.0).

There are two kinds of item.

| Kind | What changed in 2025 | What you start from |
|---|---|---|
| **REVISED** | The item existed in 2013/2010 but its 2025 wording asks for more or something different | Yellow sentences: the corpus experts labelled them with the *old* item. They are a starting point only |
| **ADDED** | The item is new in 2025 | Nothing is highlighted. Search the paper yourself |

The yellow highlights come from the published SPIRIT-CONSORT-TM annotations of the old checklist, not from any
software that we are evaluating.

## 2. Steps for each item

1. Read the 2025 item text (Items sheet column C; full text and elements in the Item guide).
2. **REVISED:** read the yellow sentences named for this item. **ADDED:** search the whole paper. Useful places
   are Methods, Results, the end matter (funding, competing interests, data availability, acknowledgements) and
   the abstract.
3. In **EVIDENCE sids**, list every sentence that reports something the 2025 item asks for, comma-separated
   (`s0041, s0042`). For REVISED items, the column is pre-filled with the yellow sids: delete the ones that
   do not address the 2025 item and add any other sentences you find. Leave it empty if nothing is relevant.
4. Choose **ADEQUACY** (section 3) and **CONFIDENCE** (high / medium / low).
5. Write a **NOTE** whenever you choose `unclear`, and whenever you think another annotator could reasonably
   disagree.

Judge each item on its own. A sentence may support several items. Do not judge writing quality, the trial's
methods, or whether the authors *should* have done something: only whether the paper *reports* it.

## 3. Adequacy scale

The bar is the **2025 item statement itself** (the short item text). The expanded-checklist elements in the
Item guide help you find content and decide between partial and adequate. They are not a list that must be
complete, and many of them start "if applicable".

| Label | Use when |
|---|---|
| **adequate** | A reader could answer every part of the 2025 item statement from the evidence sentences. Missing optional detail (an element marked "e.g." or "if applicable") does not lower the label |
| **partial** | The paper addresses the item, but at least one part that the 2025 statement explicitly names is missing. Example: the item asks how harms are *defined and assessed*, and the paper only says adverse events will be recorded |
| **absent** | Nothing in the paper reports the item. A generic statement that does not answer the item (for example "the trial was conducted according to GCP") is absent |
| **unclear** | You cannot decide: the text is ambiguous, contradicts itself, or depends on a supplement or protocol that is not in the packet. Always add a NOTE |

Rules of thumb:

- **"Not applicable" counts as reported only if the paper says so.** For example, "no patient or public
  involvement" stated explicitly is *adequate* for the patient and public involvement item. Silence is *absent*.
- **Pointers.** "Details are in the published protocol [ref]" reports *where* something is, not *what* it is.
  It is adequate only for items that ask where something can be accessed (CONSORT 2025 items 3 and 4).
- **Old wording.** For REVISED items, the yellow sentences already satisfied the *old* item. Ask only whether they
  satisfy the *new* wording. If the 2025 wording adds something the text lacks, choose partial.
- **Planned versus done.** Protocols describe plans and results reports describe what was done. Judge each in
  its own tense.

## 4. Quality and logistics

- Work through your assigned packets in the order of your file list. Do not discuss specific papers with other
  annotators until all packets are returned. Twelve papers are labelled twice, so that we can measure agreement
  (Cohen's kappa).
- Type your annotator ID (A1–A4) in cell E1 of the Items sheet if it is blank. Do not rename or reorder
  rows, and do not edit the Sentences sheet.
- Return each file unchanged in name. The import script rejects unknown sids, missing adequacy values,
  `unclear` without a NOTE, and `adequate` or `partial` without evidence.

## 5. How your labels are used (for information)

Labels become reuse decisions by a fixed rule. You do not choose decisions.

| Your label | REVISED item | ADDED item |
|---|---|---|
| adequate | `REUSE_AS_IS` if the item number is unchanged, otherwise `REUSE_WITH_NEW_CONTEXT` | `REUSE_WITH_NEW_CONTEXT` |
| partial or absent | `ADD_REQUIRED_CONTENT` | `ADD_REQUIRED_CONTENT` |
| unclear | `HUMAN_EXPERT_REVIEW` | `HUMAN_EXPERT_REVIEW` |

The user adjudicates papers where the two annotators disagree.

---

## Worked example 1: a REVISED item in a protocol

Packet `scctm-prot-0020` (dev split, CC BY, not part of Tier H). Item **SPIRIT-2025:17**, revised from SPIRIT
2013 item 22.

> 2025 item: "How harms are defined and will be assessed (e.g., systematically, non-systematically)"

Yellow sentences (labelled by the corpus experts with old item 22), shortened:

> s0089 "All adverse events are recorded on the adverse event reporting form (AERF)."
>
> s0134 "Secondary outcome includes treatment adherence, ... severe and non-severe adverse event, relapse, ..."
>
> s0157 "All children enrolled in the trial are closely monitored for deterioration or development of new clinical
> signs."
>
> s0180 "Moreover, there will be ongoing surveillance and a reporting system for adverse events (AEs)."
>
> s0181 "All major severe adverse events (SAEs): anaphylaxis, organ failure and death will be promptly recorded on the
> adverse event reporting form and relayed to the DSMB."

- **Evidence:** `s0089, s0180, s0181`. The sentence s0157 is about clinical monitoring of the condition, so delete
  it. Keep s0134 only if you read it as defining harms as an outcome. Here it is dropped, because it only names
  them.
- **Adequacy:** **partial.** Harms are partly defined: only the major serious adverse events are listed. The
  protocol says that adverse events will be recorded through a surveillance and reporting system. It does not
  define non-serious adverse events, and it does not say whether harms are collected systematically (for example
  by a checklist at each visit) or only when reported spontaneously. The 2025 statement names both definition and
  assessment, and neither is complete here.
- **Confidence:** medium. Add a NOTE: "SAE examples only; assessment mode not stated".

## Worked example 2: an ADDED item in a results report

Packet `scctm-res-0003` (dev split, CC BY). Item **CONSORT-2025:21c**, new in 2025.

> 2025 item: "How missing data were handled in the analysis"

Nothing is highlighted. A search for "missing", "follow-up", "imput" and "intention" finds:

> s0079 "Using an intention-to-treat analysis, participants who were not available for follow-up or did not return
> the survey were considered smokers and those who did not return the cotinine test or who had an unreadable
> cotinine strip were considered to test positive for smoking ..."
>
> s0100 "... t tests were conducted using an intention-to-treat analysis in which non-responders were considered
> smokers."

- **Evidence:** `s0079, s0100`.
- **Adequacy:** **adequate.** The paper states how each kind of missing outcome was handled in the analysis:
  missing outcomes were counted as smoking. The expanded checklist also suggests stating the assumed
  missing-data mechanism and running sensitivity analyses. These are listed as detail and are not named in the item
  statement, so their absence does not make the label partial. Add a NOTE ("no justification or sensitivity
  analysis given") so that the adjudicator can see your reasoning.
- **Confidence:** medium.
