# Counting Chips Misses a Quarter of the Bill — And Hides Day-1 Markups That Erase Loan Safety

- **Verified Local Sources:** `raw-material/extracted/03-gpu-financing-101.txt`, `raw-material/extracted/05-gpu-residual-value-report-2026.txt`, `raw-material/extracted/18-private-credit-and-abs-for-gpus.txt`, `raw-material/extracted/29-nvidia-gpus-ampere-to-blackwell.txt`, `raw-material/extracted/30-best-oems-for-gpu-servers.txt`
- **Review Status:** `draft_awaiting_meaning_review` (`claims_allowed: false`)

## Start From Scratch (30-Second Plain Picture)
An AI server is not just a box of chips. A single 8-chip H100 machine costs **$200,000–$300,000** bare-bones and up to **$400,000** once high-speed cables, switches, optics, and storage are included. A liquid-cooled 8-chip B200 server runs **$500,000–$600,000**, and a 72-chip GB200 rack costs roughly **$3 million**. When a lender approves a loan off a single summary invoice without checking every part line by line, a **10%–12.5% hidden markup** quietly inflates a 64-server loan by over **$2 million** before a single rack is plugged in.

## Why Does Counting Chips Fail as a Way to Size an AI Loan?
Counting chips ignores everything that determines what the machine can actually earn and what a used buyer will pay for it two years later:
1. **Supporting parts are nearly a quarter of the bill:** Chips represent roughly **77%** of a cluster parts list; the remaining **23%** is high-speed networking, liquid cooling, power shelves, storage, and installation.
2. **Every generation changes the math:** Matrix math makes up **80%–90%** of AI training and serving work. Headline marketing speed numbers often double-count sparse tricks that real training runs cannot use, while real speed depends on dense math rate, memory size, and memory bandwidth.
3. **Repair plans govern resale value:** Buying from a major server maker with a transferable repair plan keeps used machines liquid. Losing the maker repair plan cuts used resale value by **$3.05 million** on a $100M cluster.

## Why Does It Break in the Real World?
- **Padded parts bills shrink the safety cushion on Day 1:** A **12.5% parts markup** pushes a loan that looks like **$70 borrowed per $100 of invoice** up to **$79 borrowed per $100 of true market value** before power even turns on.
- **Quotes expire fast:** Server quotes commonly expire in **30 days** because high-bandwidth memory prices swing sharply, tempting borrowers to rush approvals before an independent parts check finishes.
- **Non-reusable costs slip into the loan:** Freight, setup fees, and software licenses have **$0 resale value** if the borrower defaults. Financing them leaves debt above the true resale value of the metal.

## Why Is It Hard to Fix? (The Hard Physical and Cost Wall)
You cannot safely lend more than the verified market cost of the physical machines that can actually be resold. Because newer NVIDIA generations (from Volta in 2017 through Hopper, Blackwell, and Rubin in 2026) deliver major jumps in speed per watt, older chips face a hard economic ceiling set by how cheaply the next generation can run the same AI job.

## Direct Fix & What Would Prove This Wrong
- **Direct fix:** Split every server invoice into physical chips, networking, and non-reusable services (freight, setup, software). Finance only verified physical parts at current market prices, and require a transferable maker repair plan before wiring cash.
- **What Would Prove This Wrong:** If loans sized off unverified lump-sum quotes with 12.5% markups and no maker repair plans consistently resold above their remaining Year-2 debt balance in real secondary-market sales.

## Honest Evidence Boundaries
- All hardware prices, 77% chip share, 30-day quote windows, and repair-plan impacts come directly from the pinned local 2025–2026 market sources listed above.
- Five real-world institutional checks remain open: six past loan replays across two lending desks, live shadow workflow use, security sign-off, a partner recovery rehearsal, and a permissioned independent real-money used-sales price feed.
