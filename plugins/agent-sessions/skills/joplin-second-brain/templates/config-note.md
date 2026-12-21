# second-brain config

Do not duplicate this note. Edit only the yaml block.

```yaml
schema_version: 1
notebooks:                  # name -> id cache; re-resolve by name if an id answers 404
  inbox:     {name: "00 Inbox", id: "<32hex>"}
  system:    {name: "01 Système", id: "<32hex>"}
  actions:   {name: "05 Actions", id: "<32hex>"}
  projects:  {name: "10 Projets", id: "<32hex>"}
  areas:     {name: "20 Domaines", id: "<32hex>"}
  resources: {name: "30 Ressources", id: "<32hex>"}
  archive:   {name: "90 Archive", id: "<32hex>"}
  legacy:    {name: "99 Ancien", id: "<32hex>"}
defaults:
  capture_notebook: inbox
  language_content: fr
tags:
  namespaces: [type, status, tech, sys, pm]
  closed:
    type:   [how-to, journal, idea, spec, reference, report, meeting, prompt, admin, template]
    status: [draft, active, evergreen, archived]
    sys:    [config, moc, template, needs-due]
    pm:     [project, milestone, blocked,
             type/bug, type/blocker, type/question, type/research, type/proof, type/task,
             state/backlog, state/todo, state/doing, state/review, state/canceled,
             prio/1, prio/2, prio/3, prio/4]
  patterns:                 # open but shaped: one tag per milestone key, lowercase
    pm: ["ms/<key>"]        # example: pm/ms/jb-m1
  open_with_check: [tech]
projects:                   # registry; ticket counters live in each project note, not here
  JB: {name: "Joplin-brain", notebook_id: "<32hex>", project_note_id: "<32hex>", state: active}
pm_rules:
  max_dev_tickets_per_milestone: 8
  split_task_above_complexity: 3
  proof_per_env: [staging, prod]
verified:                   # bootstrap results, see SKILL.md
  backlink_by_id: null
  due_window_query: null
  title_exact_match: null
  basic_search_prefix: null
  negative_tag_wildcard: null
  links_survive_move: null
  completed_hidden_in_app: null
  journal_date_searchable: null
```
