# Reference candidates for DRAFT.md [CITE] claims

Checked 29 Nov 2026 by opening pages with the web fetch tool. Many primary hosts did not resolve from this session
(docs.getdbt.com, www.getdbt.com, www.datafold.com, arxiv.org, en.wikipedia.org, docs.greatexpectations.io, docs.soda.io,
repository.ias.ac.in, www.hpl.hp.com, and others). Where the primary page was unreachable, the closest real page I could open is listed
instead, and the status says so. Search-result snippets that I did not open are not counted as verification.

Summary: VERIFIED 4, PARTIAL 2, NOT FOUND 3 (9 claims).

---

## C1. dbt testing docs (Section 1 Introduction; Section 7 "dbt tests")
- **Claim:** dbt ships generic tests (not_null, unique, relationships) and data tests are assertions about models. The draft adds that these check declared properties, not whether a change preserved output.
- **Source opened:** dbt "Add data tests to your DAG" docs, as mirrored in the dbt-labs docs repository.
  Title: "data tests". Authors: dbt Labs. URL: https://github.com/dbt-labs/docs.getdbt.com/blob/current/website/docs/docs/build/data-tests.md
  (The official host docs.getdbt.com was unreachable from this session; this is the source repository of those docs.)
- **Quote:** "Out of the box, dbt ships with four generic data tests already defined: `unique`, `not_null`, `accepted_values`," and "and `relationships`."
  "Data tests are assertions you make about your models and other resources in your dbt project"
- **Status:** PARTIAL. The page supports the list of built-in tests and that data tests are assertions about models. It does not say that the tests cannot detect output changes; that part of the draft sentence is the author's inference and should be stated as the author's observation.

## C2. dbt Labs 2026 State of Analytics Engineering report (Section 1; figures 71%, 72%, 24%)
- **Claim:** 71% of respondents worry about wrong outputs reaching stakeholders; 72% prioritise AI-assisted coding vs 24% AI-assisted pipeline testing or observability.
- **Source opened:** None of the report pages could be opened. The primary report URL (https://www.getdbt.com/resources/state-of-analytics-engineering-2026) and the dbt blog announcement (https://www.getdbt.com/blog/new-dbt-labs-report-finds-ai-driven-acceleration-is-outpacing-trust-and-governance) both failed with a DNS error (www.getdbt.com is not resolvable from this session). Two secondary pages (interviewquery.com, enterprisedna.co) also failed to resolve.
- **Quote:** NOT FOUND.
- **Search-snippet leads, not opened and not verified:** a search summary attributed to a secondary write-up says "72% prioritise AI-assisted coding, but only 24% AI pipeline management" and "71% of data professionals worry about AI hallucinations reaching stakeholders." The wording differs from the draft ("AI pipeline testing or observability"; "wrong outputs"). Do not use these figures until the primary report is read.
- **Status:** NOT FOUND. Action: allow www.getdbt.com in the session network settings, or read the report and copy the sentences exactly.

## C3. McKeeman 1998, differential testing (Section 1: "Differential testing compares two versions on the same inputs and needs no oracle")
- **Claim:** Differential testing compares outputs of versions or implementations on the same inputs without an oracle; cited to McKeeman 1998.
- **Source opened:** None for the primary. The Wikipedia page (en.wikipedia.org) and the Digital Technical Journal copy (www.hpl.hp.com) both failed to resolve. Two PDFs cited in search results (cs.cmu.edu, people.cs.vt.edu) also failed.
- **Lead from search snippet, not opened:** William M. McKeeman, "Differential testing for software," Digital Technical Journal, vol. 10, no. 1, pp. 100-107, 1998 (as cited in a Wikipedia reference list, seen only in a search snippet). URL to try: https://www.hpl.hp.com/hpjournal/dtj/vol10num1/vol10num1art9.pdf (not opened; unverified).
- **Quote:** NOT FOUND.
- **Status:** NOT FOUND. The "needs no oracle" part is not in any page I opened.

## C4. Recce project (Section 1; Section 7 "Data-diff tools (Recce, Datafold)")
- **Claim:** Recce is a data-diff / data-validation tool that compares versions on existing data.
- **Source opened:** Recce GitHub repository. Title: "Recce" (DataRecce). URL: https://github.com/DataRecce/recce
- **Quote:** "The data-validation toolkit for enhanced dbt (data build tool) PR review"
  "you'll need to prepare two environments to compare against"
- **Status:** VERIFIED. The page supports that Recce is a dbt data-validation toolkit for PR review that compares two environments.

## C5. Datafold open-source data-diff archived May 2024 (Section 1)
- **Claim:** Datafold's open-source data-diff was archived in May 2024.
- **Source opened:** datafold/data-diff GitHub repository. Title: "data-diff". Owner: Datafold. URL: https://github.com/datafold/data-diff
- **Quote:** "This repository was archived by the owner on May 17, 2024. It is now read-only."
  "As of May 17, 2024, Datafold is no longer actively supporting or developing open source data-diff."
- **Status:** VERIFIED. The GitHub page shows the archive date. The Datafold blog page (https://www.datafold.com/blog/sunsetting-open-source-data-diff) did not resolve from this session.

## C6. SQLancer-style approaches to DBMS testing (Section 7)
- **Claim:** SQLancer-style differential and metamorphic approaches test the database engine, not the user's query.
- **Source opened:** SQLancer GitHub repository. Title: "sqlancer". URL: https://github.com/sqlancer/sqlancer
- **Quote:** "Automated testing to find logic and performance bugs in database systems"
  "As a main focus, it can find logic bugs, which are bugs that cause the DBMS to fetch an incorrect result set"
- **Status:** PARTIAL. The project page supports that SQLancer tests database engines for logic bugs. It does not name differential or metamorphic testing. The academic papers (NoREC, TLP/PQS, Query Plan Guidance) were not opened. The draft should cite a paper once read, e.g. NoREC (Rigger & Su, ESEC/FSE 2020; arXiv 2007.08292, not opened because arxiv.org did not resolve).

## C7. SQL test-data generation / mutation testing of SQL (Section 7)
- **Claim:** Query-aware test-data generation that covers predicates and kills mutants of SQL queries (e.g. work on SQL test-data generation and mutation testing of SQL).
- **Source opened:** None. arxiv.org, repository.ias.ac.in and digibuo.uniovi.es all failed to resolve.
- **Leads from search snippets, not opened and not verified:**
  - "Data Generation for Testing and Grading SQL Queries," arXiv:1411.6704 (https://arxiv.org/abs/1411.6704); abstract not read.
  - "X-data: Generating test data for killing SQL mutants" (https://repository.ias.ac.in/128484); cited as ICDE 2010 in the snippet only.
  - SQL mutation operators for SELECT queries, Univ. Oviedo (https://digibuo.uniovi.es/dspace/bitstream/10651/29255/2/ist-2006-sqlmutation.pdf); not opened.
- **Quote:** NOT FOUND.
- **Status:** NOT FOUND. Action: allow arxiv.org and repository.ias.ac.in, then read the abstract of 1411.6704 and the XData paper and quote the mutant-killing sentence.

## C8. Great Expectations (Section 7: "Data validation tools (Great Expectations, dbt tests, Soda) check declared properties")
- **Claim:** Great Expectations checks declared properties of data (expectations).
- **Source opened:** Great Expectations GitHub repository. Title: "great_expectations". URL: https://github.com/great-expectations/great_expectations
  (The official docs site docs.greatexpectations.io did not resolve from this session.)
- **Quote:** "Its powerful technical tools start with Expectations: expressive and extensible unit tests for your data."
  "Expectations foster collaboration by giving teams a common language to express data quality tests in an intuitive way."
- **Status:** VERIFIED. The page supports that GX is a data-quality tool built on expectations, which are declared tests of data.

## C9. Soda (Section 7: same sentence as C8)
- **Claim:** Soda checks declared data-quality properties.
- **Source opened:** Soda Core GitHub repository. Title: "soda-core". URL: https://github.com/sodadata/soda-core
  (docs.soda.io did not resolve from this session.)
- **Quote:** "Soda Core is a data quality and data contract verification engine."
  "Use 50+ built-in data quality checks for common and advanced validations."
- **Status:** VERIFIED. The page supports that Soda is a data-quality checks engine. It does not use the words "declared properties"; that wording is the author's paraphrase.
