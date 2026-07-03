# © 2026 Eesha Joshi. All rights reserved.
# NUCLEVA — Data-Source API Terms of Use — Commercial Compliance Review

*Prepared for internal planning purposes · July 2026 · Covers NCBI, ENA, DDBJ, UniProt, and Galaxy*

---

> [!IMPORTANT]
> **MODERATE ATTENTION — Bottom line**
> None of the four underlying sequence databases (NCBI/GenBank, ENA, DDBJ, UniProt) blocks commercial use of the data itself. The real obligations are procedural: registering with NCBI, displaying required notices/attribution, and respecting rate limits. The one genuine grey area is confirming UniProt's current license terms directly before launch, since older documentation references a more restrictive “No-Derivatives” license that has since been superseded by CC BY 4.0.

---

## 1. Summary Table

| Database / Service | License / Policy | Commercial use OK? | Key condition(s) |
| --- | --- | --- | --- |
| **NCBI** (Entrez / E-utilities: GenBank, RefSeq, BioSample, SRA) | Public domain (US Govt work); no NCBI-imposed reuse restriction | Yes | Must register tool name + email (or API key) with NCBI; rate limits apply; must display NCBI disclaimer/copyright notice in-product |
| **ENA** (European Nucleotide Archive / EBI) | Open, unrestricted — no licensing fees or reuse restrictions per ENA policy | Yes | Cite ENA / accession source; respect fair-use request rate |
| **DDBJ** (DNA Data Bank of Japan) | INSDC policy — free & unrestricted access, same as ENA/GenBank | Yes | Cite source; no special restriction found |
| **UniProt** (UniProtKB) | Creative Commons Attribution 4.0 (CC BY 4.0) as of current release | Yes, with attribution | Attribution to the UniProt Consortium required wherever UniProt data is displayed or redistributed; older archived docs reference a more restrictive CC BY-ND — verify current release terms before launch |
| **Galaxy** (galaxyproject.org software) | Academic Free License (AFL) 3.0 | Yes | Open-source; commercial use explicitly confirmed by Galaxy community maintainers |
| **usegalaxy.org** / public Galaxy servers (if used instead of self-hosted) | Public server Terms of Service | Conditional | Users must stay within published quotas; service provided “AS IS” with no warranty; each public Galaxy server (.org/.eu/.org.au) may set its own terms — Nucleva relies on the end user's own account, not its own bulk account |

*This is not legal advice — I'm not a lawyer, and terms of service can change without notice. Treat this as a research briefing to bring to an actual IP/tech lawyer before you charge money, not a substitute for one.*

---

## 2. NCBI / Entrez E-utilities (BioSample, SRA, GenBank, RefSeq)

### What Nucleva uses this for
World 1 (SAMN/SRR/ERR/DRR resolution via NCBI SRA fallback) and World 2 (GenBank/RefSeq nucleotide sequences via Entrez esummary/efetch).

### Findings
- **Data itself is public domain.** NCBI states plainly that its molecular databases (GenBank, nucleotide, protein, etc.) are “designed to provide and encourage access within the scientific community,” and that NCBI itself “places no restrictions on the use or distribution of the data contained therein.”
- **But NCBI cannot always vouch for underlying rights.** Some original data submitters (or their country of origin) may separately claim patent, copyright, or other IP rights in submitted data. NCBI does not assess these claims and has no rights to transfer to a third party — meaning NCBI's blanket “no restriction” statement does not automatically clear every possible downstream claim on every record.
- **Mandatory registration for automated tools.** NCBI's usage policy requires that any software making E-utilities calls register a tool name and developer/organization email with NCBI directly (by emailing eutilities@ncbi.nlm.nih.gov) — simply including `tool=` and `email=` parameters in requests is explicitly “not sufficient to comply.” Un-registered or non-compliant traffic can be IP-blocked.
- **Rate limits.** Without an API key: 3 requests/second per IP. With a registered API key: 10 requests/second by default (higher available on request). At real multi-user scale, Nucleva's backend will need per-key throttling/queuing logic to stay compliant — a shared institutional API key used by many concurrent Nucleva users could easily exceed this.
- **Required on-product notice.** If E-utilities are used “within software,” NCBI's Disclaimer and Copyright notice must be evident to users of that product. This is a straightforward text/link requirement, not a licensing fee, but it is a real, checkable obligation.
- **PubMed abstracts carry separate copyright.** Not central to Nucleva's core accession-resolution flow, but worth noting: PubMed abstracts may be protected by journal/author copyright separately from the sequence data — relevant only if a future feature surfaces literature text.

> [!WARNING]
> **MODERATE ATTENTION — Flag for Nucleva**
> Before commercial launch, formally register the Nucleva pipeline's tool name and a company email with NCBI, add the NCBI disclaimer/copyright link somewhere in the app (footer or About page is sufficient), and build API-key-aware rate limiting into the backend rather than relying on a single shared key across all users.

- Source: [NCBI Books: NBK25497](https://www.ncbi.nlm.nih.gov/books/NBK25497/)
- Source: [NCBI Policies](https://www.ncbi.nlm.nih.gov/home/about/policies/)
- Source: [E-utilities API Key Usage](https://eutilities.github.io/site/API_Key/usageandkey/)

---

## 3. ENA — European Nucleotide Archive

### What Nucleva uses this for
Primary query chain for World 1 (raw sequencing reads / run accessions) via the ENA Portal API, ahead of the NCBI SRA and DDBJ fallbacks.

### Findings
- **Explicitly unrestricted, including commercially.** ENA's own policy states: “no use restrictions or licensing requirements will be included in any sequence data records, and no restrictions or licensing fees will be placed on the redistribution or use of the database by any party.” This is the cleanest of the four sources.
- **Permanence of records.** All records submitted to ENA remain permanently accessible by accession number, even after corrections — relevant for Nucleva's reliability story (accessions you resolve today should stay resolvable).
- **No published rate-limit figure found** in the way NCBI publishes one; ENA's Portal/Browser APIs are described as built for large-scale automated use (they cite handling COVID-19-pandemic-scale pipeline traffic), but Nucleva should still implement reasonable backoff/retry logic and avoid hammering the API with unnecessarily parallel requests.

> [!NOTE]
> **LOW RISK / CLEAR — Flag for Nucleva**
> No blocker. Good practice: cite ENA as a data source in your own terms/about page, and keep the fallback-chain design (ENA → NCBI SRA → DDBJ) since it's also good resilience engineering, not just a classification convenience.

- Source: [ELIXIR Belgium: ENA](https://rdm.elixir-belgium.org/ena)

---

## 4. DDBJ — DNA Data Bank of Japan

### What Nucleva uses this for
Final fallback in the World 1 query chain, and a partner database for World 2 nucleotide records via the shared INSDC data pool.

### Findings
- **Same free-and-unrestricted policy as ENA and GenBank.** DDBJ, ENA, and NCBI GenBank are the three members of the International Nucleotide Sequence Database Collaboration (INSDC); published literature describes this shared resource as “guaranteed free and unrestricted access by the INSDC policy.” Because the three databases exchange data daily and operate under the same collaborative framework, DDBJ does not impose terms materially different from ENA.
- **Less English-language legal documentation available than NCBI or ENA** — DDBJ's terms are primarily published in the context of the INSDC collaboration rather than as a standalone commercial-use policy. This isn't a red flag on its own, but it means there's less to point to if a dispute ever arose.

> [!NOTE]
> **LOW RISK / CLEAR — Flag for Nucleva**
> No blocker expected, given INSDC membership. If DDBJ traffic becomes a meaningful share of Nucleva's volume, it's worth a direct email to the DDBJ Center to confirm there's no institution-specific API terms document that diverges from the general INSDC policy — a quick, cheap check rather than a real concern.

- Source: [DDBJ Collaborative Article](https://pmc.ncbi.nlm.nih.gov/articles/PMC9825463/)

---

## 5. UniProt (UniProtKB)

### What Nucleva uses this for
World 3 — protein records and FASTA sequences, retrieved via the UniProt REST API (`rest.uniprot.org/uniprotkb`).

### Findings
- **Current license: Creative Commons Attribution 4.0 (CC BY 4.0) as of current release.** Multiple current UniProt Consortium publications (2021 and 2023 Nucleic Acids Research updates) state plainly: “UniProt resources are available under a CC-BY (4.0) license via the web at uniprot.org.” CC BY 4.0 permits commercial use, redistribution, and building products on top of the data — the only condition is attribution to the UniProt Consortium.
- **This is a real change from UniProt's older license.** Older UniProt documentation (including the UniProtKB User Manual and some archived FTP/database notices) states data is “distributed under the Creative Commons Attribution-NoDerivs License” (CC BY-ND) — a materially more restrictive license that historically prohibited distributing modified versions of the data. Because both versions of this claim appear in currently-indexed documentation, this is the one point in this review that is not fully settled from public sources alone.
- **Practical read:** UniProt appears to have transitioned to CC BY 4.0 (the license the Consortium itself cites in its own recent peer-reviewed publications is the more authoritative, more recent signal), which is good news for Nucleva since it explicitly permits redistribution and derivative works, not just verbatim reproduction. But given Nucleva repackages UniProt data into a different format (Excel sheets, FASTA exports feeding into other tools), confirming this directly against UniProt's live `/help/license` page — or emailing UniProt support — before commercial launch is worthwhile diligence, not paranoia.
- **Attribution mechanics.** Whatever the exact license, attribution to the UniProt Consortium is required. This should be a simple line in Nucleva's output files/exports and in the app's About/Credits page (e.g., “Protein data retrieved from UniProt, © UniProt Consortium, CC BY 4.0”).

> [!WARNING]
> **HIGH ATTENTION — Flag for Nucleva**
> This is the one item worth resolving with certainty before charging money for World-3 (protein) results specifically. Confirm the current license on UniProt's own `/help/license` page (it renders via JavaScript and could not be fetched as static text during this review) or email UniProt support directly, then bake a visible attribution line into every Excel/FASTA export that contains UniProt-sourced data.

- Source: [UniProt NAR Update Article](https://pmc.ncbi.nlm.nih.gov/articles/PMC7778908/)
- Source: [ExPASy Docs: User Manual](https://web.expasy.org/docs/userman.html)
- Source: [UniProt License Page](https://www.uniprot.org/help/license)

---

## 6. Galaxy (galaxyproject.org software & public servers)

### What Nucleva uses this for
Phase 2 — submitting resolved run accessions to a user's own Galaxy account/history for FASTQ retrieval and workflow invocation, via the Galaxy REST API / bioblend.

### Findings
- **Galaxy software itself: Academic Free License (AFL) 3.0.** This is a permissive open-source license. A direct question was posed on Galaxy's own community forum asking whether it's permissible to build a custom commercial pipeline on top of Galaxy and charge clients — the maintainer response was unambiguous: “Galaxy is free for all. We encourage open source use, but that is not a requirement,” with a request to follow standard citation guidelines. This confirms commercial use is explicitly sanctioned by the Galaxy community, not just legally permitted by the license text.
- **Architecture matters here:** Nucleva doesn't run its own Galaxy instance. Per the README, each user connects Nucleva to their own Galaxy account via their own API key (“Get it from: usegalaxy.org → User → Preferences → Manage API Key”). This is the lowest-risk design — Nucleva is acting as the user's own automated client against their own account, not operating a shared bulk Galaxy account or reselling Galaxy compute.
- **Public server terms still apply to the end user, not to Nucleva directly.** usegalaxy.org's own Terms of Service require users to “abide by any published quotas on data storage, job submissions, or any other limitations,” and the service is offered “AS IS” with no warranty, including no liability for “any and all other commercial damages or losses.” Since the account and API key belong to the end user, this obligation sits with them, not with Nucleva as a company — but it's worth stating clearly in Nucleva's own terms of service that Galaxy usage is subject to the user's chosen Galaxy provider's separate terms, so users don't mistakenly assume Nucleva has cleared this on their behalf.

> [!NOTE]
> **LOW RISK / CLEAR — Flag for Nucleva**
> No blocker for the current “bring your own Galaxy account” design. If a future roadmap item considers Nucleva operating or reselling access to a shared/hosted Galaxy instance (rather than connecting to each user's own account), that would need a fresh, separate review — the calculus changes once Nucleva itself becomes the Galaxy account holder for many users' workloads.

- Source: [Galaxy Project Terms](https://usegalaxy.org/static/terms.html)
- Source: [Galaxy Biostar thread 16937](https://biostar.usegalaxy.org/p/16937/)

---

## 7. Consolidated Pre-Launch Action List

1. **Register with NCBI.** Email `eutilities@ncbi.nlm.nih.gov` with Nucleva's tool name and a company/developer email before any production traffic goes out — this is free and just needs to happen once.
2. **Add required notices.** Add the NCBI disclaimer/copyright link and a UniProt CC BY 4.0 attribution line to Nucleva's About/Credits page and to exported Excel/FASTA files.
3. **Confirm UniProt's current license directly.** Visit `uniprot.org/help/license` in a real browser (it's JavaScript-rendered) or email UniProt support to get written confirmation of CC BY 4.0 vs. any residual No-Derivs restriction, and keep that confirmation on file.
4. **Build real rate-limiting.** Implement per-user or per-key throttling against NCBI's 3–10 req/sec limits so one heavy user can't get the whole service's shared key blocked.
5. **Clarify Galaxy terms pass-through in Nucleva's own ToS.** State explicitly that Galaxy usage is governed by the user's own Galaxy provider's terms, since Nucleva connects to the user's own account rather than a shared one.
6. **Get an actual IP/tech lawyer's sign-off** on this summary before charging money — this document is a research briefing, not legal advice, and terms pages change without notice.

*Overall: nothing found here should stop you from building toward commercialization. The databases were designed for exactly this kind of reuse. The work is mostly administrative — registration, attribution, and rate-limit engineering — rather than legal risk in the sense of being blocked from using the data at all.*
