# How ODA Marketing works

ODA Marketing tracks every piece of marketing content, from the first idea to the published
link. Each piece is called a **Content Item**. It has one writer, one reviewer, a due date and
a current stage, so anyone involved can see what happens next and who has to do it.

An optional AI assistant, the **Copilot**, can review drafts and suggest improvements. It only
gives advice. People make every decision.

## Who does what

| Person | What they do |
|---|---|
| **Marketing Lead** | Plans content, assigns the writer and reviewer, sets dates and manages settings. Sees everything. |
| **Writer** | Writes the draft and updates it after feedback. |
| **Reviewer** | Checks the draft, then approves it or asks for changes. |
| **Publisher** | Puts approved content live and records its link. |

Writer and reviewer are chosen separately for each item, so the same person can write one piece
and review another. Nobody can approve or publish an item they are writing, not even a Lead.

Writers and reviewers see only the items assigned to them, and only after the brief is issued.
Publishers see items once they are approved.

## The journey of a content item

```text
Planned → Briefed → In Progress → In Review → Approved → Published
                         ↑            ↓
                         └─ In Revision (changes requested)
```

| Stage | What it means | What happens next |
|---|---|---|
| **Planned** | The Lead is preparing the item. Only Leads can see it. | The Lead clicks **Issue Brief**. |
| **Briefed** | The writer has been told about the work. | The writer clicks **Start Work**. |
| **In Progress** | The writer is working on the draft. | The writer attaches the draft and clicks **Submit for Review**. |
| **In Review** | The reviewer is checking the draft. The writer can't edit it now. | The reviewer clicks **Approve** or **Request Changes**. |
| **In Revision** | The reviewer has asked for changes. | The writer updates the draft and clicks **Resubmit Draft**. The item returns to In Progress, and the writer submits it for review again. |
| **Approved** | The content is ready to go live. | The publisher or a Lead adds the live link and clicks **Publish**. |
| **Published** | The content is live. | Nothing. The work is complete. |

A Lead can also move an item forward on someone's behalf.

### When changes are requested

The reviewer must explain what to change before the item goes back to the writer. A popup asks
for these notes every time, and the writer sees them in the **Feedback & Revisions** section of
the item. The form shows the notes from the latest round.

### What can be attached

Drafts and supporting files can be Markdown documents (`.md`), images or web links. Other
files, such as PDF and Word, are refused.

## The AI Copilot

The Copilot reads a draft and returns a short report with:

- an overall score, and whether it reaches the pass mark (80% unless a Lead changes it)
- scores for technical accuracy, clarity and structure
- a short summary, the main strengths and the most important improvements

**Who can use it:** the writer before submitting, and the reviewer during review. The reviewer
can add instructions, such as "check the figures in section 2". Writers and reviewers each see
only their own report, while Leads see both.

**What to know:**

- A low score doesn't block an item, and a high score doesn't approve it.
- It needs a Markdown draft. It ignores links and images inside the draft.
- Each item allows 2 writer reviews and 2 reviewer reviews unless a Lead changes the limits.
- The draft is sent to the AI provider chosen in the settings.
- Leads can change the Copilot's instructions in the app, and the next review uses them.
- Leads can add published ODA posts as examples. Blog drafts are then also checked against
  ODA's style and tone.

## Notifications and deadlines

| When | Who is told |
|---|---|
| The brief is issued | Writer |
| A draft is submitted for review | Reviewer |
| Changes are requested | Writer |
| An item is approved | Publisher, with the writer copied on the email |
| An item is published | Writer |
| The due date is near, or has passed | Writer and reviewer, by email |

Stage changes also appear under the bell icon in the app. Emails go out only if a Lead has
turned them on. Reminder and overdue emails are sent during business hours, 9 AM to 7 PM by
default.

If overdue flagging is turned on, unfinished items past their due date are marked **Late**.

## Planning and reporting

- **Content calendars** group items by campaign or period.
- **Industry domains** show which markets an item is for. An item can have more than one.
- **Import** creates many planned items at once from an Excel or CSV file.
- **The Kanban board** shows items as cards, arranged by stage.
- **The Marketing Dashboard**, for Leads only, shows how many items are at each stage, what is
  planned each month, and the mix of formats and domains. It can be filtered by calendar, year,
  month and format. An item with two domains counts in both, so the domain bars can add up to
  more than the total.

## What Leads can change in the app

These need no developer or new release:

- email notifications, reminders and business hours
- the default publisher, and a publisher for each format
- content formats and industry domains
- whether the Copilot is on, its pass mark and its review limits
- the Copilot's instructions and ODA style examples

## How the parts fit together

```text
People, in a web browser
        ↓
ODA Marketing app  →  Email (notifications and reminders)
        ↓          →  AI provider (Copilot reviews, if turned on)
Database and files (items, drafts, feedback, settings)
```

The app runs on Frappe, a platform for business applications. It can be packaged so that the
same version runs on any server. Installing a new version keeps the content, settings and any
Copilot instructions a Lead has edited.

## What's new in December 2026

- Reviewers must give notes when they request changes.
- Copilot reports are shorter, easier to read and ignore links and images in drafts.
- Leads can edit the Copilot's instructions in the app.
- Blogs have their own review criteria and an optional ODA style check.
- An item can have several industry domains.
- Unsupported file types are refused wherever they are uploaded.
- The dashboard has updated charts, and the app has a new menu with icons.
- Two errors that stopped people saving or resubmitting reviewed items are fixed.

Developers and administrators can find the details in the
[technical reference](./technical-reference.md).
