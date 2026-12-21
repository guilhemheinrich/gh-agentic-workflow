# My perimeter

<!--
  TEMPLATE. Copy to ~/.claude/keep-your-perimeter/perimeter.md (or $KYP_HOME/perimeter.md) and
  fill it in. The skill `keep-your-perimeter` reads that copy at every run and never edits it.

  How it is read:
  - "- [x] item"  = confirmed. "- [ ] item" = a hint, NOT confirmed, ignored for alerts.
  - Any line still containing the marker TO FILL means "not defined yet".
  - While the section "Mine" contains TO FILL, or has no confirmed entry, the skill emits
    NO drift alert (it says so and asks for this file) and only reports missed information.
  - Write in French or English, one item per line, as concrete as possible: a product, a
    repository, a topic. "Broker PA — billing of consumption" is usable; "backend" is not.
  - No salary or compensation figure in this file. No secret.
  - Names of people and customers written here stay on this machine: they are replaced by
    P1, C1… before a line is sent to the challenger models, and the payload is checked for them.
  - A drift alert needs a line here: a subject under "Others'", a subject under "Grey zone"
    with no agreement on record, or a filled-in stop-rule. A subject this file does not list
    is never an alert; it is only named in the report footer so that you can add it.
  - Editing this file makes the next run re-judge the last 14 days against it.
-->

## Mine

<!-- Products, repositories and topics I own or am explicitly mandated on.
     The four lines below are hints to confirm: tick the right ones, delete the wrong ones. -->

- [ ] Broker PA
- [ ] bill-e e-invoicing
- [ ] Calendar
- [ ] Hub transverse bricks — TO FILL: which bricks exactly

- TO FILL: other products / repositories / topics in my perimeter
- TO FILL: remove this line and the one above once the list is complete

## Others'

<!-- Products, bricks and topics that belong to someone else. Naming the owner lets the alert
     end with "(à voir avec <owner>)". Example of a line (made up):
     "- Payment export job — owner: <name or team>" -->

- TO FILL

## Grey zone / needs agreement first

<!-- Things I may touch only after an explicit agreement, and whose agreement.
     Name the approver: the alert is lifted only by an approval from that person.
     Example of a line (made up): "- Shared CI templates — agreement of <name> before any change" -->

- TO FILL

## Standing objectives 2027

<!-- Stated objectives. Edit the wording if it changed; keep one objective per bullet. -->

- **Concise communication** — weight 20% — due end of February 2027.
- **Stay within my perimeter / limit scattered work on transverse subjects** — weight 15% — due
  14 February 2027.
- **Continuous delivery** — weight 40% — due December 2027. Targets: 500 PRs per month, about 300
  tickets per month. "3 to 4 productions per month": still ambiguous — TO FILL once clarified
  (per product? for the team?).
- **Research and improvement of the team's AI tools** — weight 25% — one proposal every 3 months.

## Manager flags

<!-- What my manager explicitly asked me to watch. -->

- Initiatives launched without prior agreement.
- Do not try to solve everyone's problems.
- TO FILL: any other flag (or delete this line)

## Stop-rules

<!-- One rule is supported, because it is the only one the skill can measure from what it
     reads: the number of DISTINCT subjects outside "Mine" I touched within 7 days.
     It is a count of subjects, not of hours and not of things done at the same time.
     Rules on time spent are out of scope until a time source exists. An unfilled rule is
     simply not applied; the skill never invents a value. -->

- Scatter limit — distinct subjects outside "Mine" within 7 days: TO FILL (a number)
