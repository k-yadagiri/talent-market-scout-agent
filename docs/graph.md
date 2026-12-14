---
config:
  flowchart:
    curve: linear
    htmlLabels: false
---
graph TD;
    __start__([START]):::first
    intake(intake)
    clarify(clarify)
    plan_search(plan_search)
    review_plan(review_plan)
    fetch_postings(fetch_postings)
    broaden_search(broaden_search)
    compute_stats(compute_stats)
    extract_skills_batch(extract_skills_batch)
    aggregate_skills(aggregate_skills)
    write_brief(write_brief)
    __end__([END]):::last

    __start__ --> intake;
    aggregate_skills --> write_brief;
    broaden_search --> fetch_postings;
    clarify --> intake;
    compute_stats -.-> extract_skills_batch;
    compute_stats -.-> write_brief;
    extract_skills_batch --> aggregate_skills;
    fetch_postings -.-> broaden_search;
    fetch_postings -.-> compute_stats;
    intake -.-> clarify;
    intake -.-> plan_search;
    intake -.-> write_brief;
    plan_search -.-> fetch_postings;
    plan_search -.-> review_plan;
    review_plan --> fetch_postings;
    write_brief --> __end__;

    classDef default fill:#263449,color:#ffffff,stroke:#60a5fa,stroke-width:2px;
    classDef first fill:#14532d,color:#ffffff,stroke:#4ade80,stroke-width:2px;
    classDef last fill:#14532d,color:#ffffff,stroke:#4ade80,stroke-width:2px;

    linkStyle default stroke:#94a3b8,stroke-width:2px;
