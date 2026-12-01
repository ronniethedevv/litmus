# 06 — Submission checklist (HackQuest, Track 1)

Deadline: **Jan 12, 2027, 23:59 UTC+8 (16:59 WAT).** Rosters lock at the deadline. One project per participant.

## Required deliverables
- [ ] **Project overview and track selection:** name, short description, Track 1 "Build a Subnet"
- [ ] **Open-source GitHub repository** with clear setup instructions and technical docs
- [ ] **Working prototype** (functional PoC)
- [ ] **Demo video** or live walkthrough of the core functionality
- [ ] **Testnet deployment (Track 1 only):** live subnet on Bittensor testnet; **NetUID: ____**
- [ ] **Short pitch:** brief deck or written summary covering go-to-market
- [ ] **Pre-existing code disclosure** in the README and the form (expected: none; built during the hackathon)
- [ ] **Last commit before submitting:** remove `CLAUDE.md`, `AGENTS.md` and `KICKOFF_PROMPT.md` from the repo (Ronnie's decision, 2026-12-01; keep copies outside the repo)

## Official text (HackQuest event page, checked 2026-12-01 from Ronnie's screenshots)
- Dates: 27 November 2026 – 12 January 2027. "All schedules and deadlines are in UTC+8."
- Track 1 prizes: $11,000 total: 1st $7,000, 2nd $2,000, 3rd $1,000, plus 10 community prizes of $100 "determined by community voting on the platform".
- Required: Project Overview & Track Selection; GitHub Repository & Working Prototype ("Open-source repository with clear setup instructions and technical documentation", "Functional prototype or proof of concept"); Demo Video ("Demo video or live product walkthrough showcasing core functionality"); Testnet Deployment, Track 1 only ("Deploy a live subnet on Bittensor Testnet and provide your Testnet NetUID"); Short Pitch ("Brief pitch deck or written summary explaining go-to-market strategy").
- Judging criteria, verbatim:
  - Market relevance and commercial potential (15%): usefulness of the subnet's commodity, demonstrated market need, addressable market, and differentiation from existing solutions.
  - Incentive mechanism design (30%): soundness, economic efficiency, and robustness of the incentive mechanism against gaming, collusion, and adversarial behavior.
  - Suitability for Bittensor (10%): compelling rationale for using Bittensor, demonstrating how distributed competition and incentive mechanisms can produce a superior or more cost-effective commodity.
  - Technical execution (25%): functionality, quality, and completeness of the working testnet implementation, and consistency between the proposed mechanism and the deployed prototype.
  - Scalability and economic sustainability (10%): ability to scale production, attract and retain competitive miners, and develop a sustainable economic model beyond reliance on emissions alone.
  - Go-to-market strategy (10%): credibility of the proposed commercialization strategy, identification of target customers, customer acquisition channels, monetization model, and roadmap towards mainnet deployment.

## Judging self-check (Track 1 weights)
- [ ] Incentive design (30%): attack table (docs/02 §6) with sim evidence for each row
- [ ] Technical execution (25%): live testnet run of at least 72h; sim vs live consistency report
- [ ] Market relevance (15%): evidence section with citations; difference from SN53, SN96, SN2 and SN28
- [ ] Suitability for Bittensor (10%): auditor-fingerprinting argument and competition on methods
- [ ] Scalability and sustainability (10%): revenue model, buybacks, decoy scaling plan
- [ ] Go-to-market (10%): leaderboard wedge, named customer segments, pricing sketch, mainnet roadmap

## Community prizes
Track 1 has 10 × $100 community-vote prizes. Prepare a short X thread and a project-gallery description.

## Final honesty pass
- [ ] Every number traces to results/ or a reference
- [ ] Simulated results are labelled as simulated
- [ ] Nothing from "Claims to avoid" in docs/01 appears anywhere
