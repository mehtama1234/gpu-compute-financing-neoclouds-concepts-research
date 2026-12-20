# How AI Computer Loans Actually Work (2023–2026)

**One Question:** When a company borrows $100 million to buy AI computer chips and rent them out, who gets paid—and when—if the customer leaves or the chips lose value?
**Who This Is For:** Anyone. You do not need any background in finance, law, or data centers. Every idea starts from scratch in simple everyday words. No jargon. No analogies. No vague claims. Every number comes from our 12 checked math tests (`lab01`–`lab12`) and real public filings.

---

## 0. Start From Scratch: The Machines, the Rent, and the Loan

Before looking at a single chart, here is what is physically happening in the real world:

1. **What the machines are:** Training and running modern AI software takes thousands of specialized computer chips (called GPUs, such as the H100). Buying a room full of these chips, the metal racks that hold them, the cables, and the cooling pipes easily costs **$10 million to $100 million**.
2. **How the business makes money:** A cloud company buys the room of AI chips and rents out their computing time by the hour or by the month to AI labs and large tech companies.
3. **Why the company has to borrow money:** Most young cloud companies do not have $100 million in cash sitting in the bank. So they put in some of their own cash (for example, **$20 million**) and borrow the rest (**$80 million**) from banks or other lenders.
4. **How a loan gets paid back:** Every month, the borrower must pay the lender two things: a slice of the original borrowed money, plus a yearly fee for borrowing it (called **interest**). For example, borrowing $100 million at 6.36% interest means paying $6.36 million per year just in interest.
5. **What the lender worries about:** Before wiring $80 million, a lender asks two simple questions:
   - **Question A:** Will the rent money coming in every month be larger than the monthly bills (power, building rent, staff, and loan payments)?
   - **Question B:** If the borrower runs out of money and stops paying, can the lender either keep the machines running for another customer or sell the used machines to get its $80 million back?

Everything in AI computer lending between 2023 and 2026 comes down to why **Question A** and **Question B** fail in six specific, physical ways.

---

## 1. The Big Picture: Four Real Facts That Decide Who Loses Money

Four real physical and legal facts make AI computer loans tricky:

1. **Used AI chips lose resale value much faster than paper accounting shows.** When a company buys $10 million of servers, accounting rules let it pretend the servers lose value slowly and evenly over 6 years—so after 3 years, the company's paper books still say the servers are worth **$5.0 million**. In reality, as soon as a faster new chip goes on sale, buyers will only pay 30% to 60% less for older chips—dropping the real sale price to **$3.01 million** (`lab02`).
2. **An unused computer hour is gone forever, while bills never stop.** If an AI server sits empty for an hour, you cannot save that hour and sell it next month. Meanwhile, the electric bill, building rent, staff pay, and monthly loan bill keep running every single day (`lab03`).
3. **AI chips are useless without a building's electricity and cooling.** Unplugged AI racks are just heavy metal boxes. Most cloud companies do not own the building; they rent space inside a specialized power building (a **data center**). That contract is a short service permission, not a real building lease. The building owner caps its own damage payout at about three months of fees (**$0.9 million** on **$25 million** of servers), and can shut off power if bills go unpaid.
4. **Bankruptcy court freezes the machines for over a year.** If a borrower runs out of cash and files for bankruptcy court protection, a judge freezes everyone from taking anything while the court sorts out who gets paid. Federal law gives lenders a special 60-day fast-return rule for commercial planes, ships, and trains—but **not** for AI servers. So AI chips sit locked inside a failing company for **13 to 15 months** while their used sale price keeps falling (`lab04`).

Because of these four facts, loan prices split into two completely different groups between 2023 and 2026 (`lab11`):
- **Loans backed by one signed, cash-rich customer** dropped in cost by **7.37 percentage points**—down to **6.36% yearly interest**, requiring only **$20 million** of the borrower's own cash per $100 million of servers.
- **Loans backed by weaker customers or no signed customer** cost **8.73% to 14.04% yearly interest**, require **$50 million** of the borrower's own cash per $100 million (`lab01`, `lab11`), burn cash fast if usage falls below **69.79%** (`lab03`), and get back only **45.0%** if the lender has to unplug and sell the servers (`lab12`).

---

## 2. The Six Real Walls Behind Every Loss

Every loss in AI computer lending hits one of six real walls. No clever contract can make a wall disappear unless it actually changes the underlying fact:

1. **Missing truth (`information`):** Anything a lender does not check before sending money—whether the customer can pay, whether the parts bill is padded, whether the customer can cancel—turns into a surprise loss later.
2. **Split goals (`incentive_or_proxy_gap`):** The person who gets to vote on a delay—or who writes a big public promise—does not always lose the same cash as the lender holding the loan.
3. **Cost of waiting (`feedback_or_delay`):** Every month of delay adds daily interest bills while used chip prices keep dropping.
4. **Too few real sales (`sample_support`):** When only a few used chips or rental hours are sold in public, published price lists jump around and mislead lenders.
5. **Fixed monthly bills vs. vanishing hours (`waiting_or_movement`):** Power, room rent, and loan bills stay the same every month, while unsold computer hours disappear every night.
6. **Physical and legal walls (`boundary_constraint`):** Locked server-room doors, electric shutoffs, manufacturer repair-plan rules, and court freezes decide who actually controls the machines.

---

## 3. Deep First-Principles Breakdown (All Six Parts)

For every part below, we start from zero background and answer four direct questions: **Why it works**, **Why it breaks**, **Why it is hard to fix**, and the **Deep 5-Whys**.

---

### Part 1: Putting One Customer in a Separate Company Box (`lab01`, `lab11`)

#### What Is Happening (From Scratch)
Normally, if a young cloud company borrows money, lenders worry that *any* problem in the company—bad bets, other unpaid bills, or a lawsuit—could bankrupt the whole business. To solve this, the company creates a **brand-new, separate legal company** that holds only two things: one room of AI chips and one signed rent contract with a large, cash-rich customer. The customer sends its monthly rent straight into a locked bank account owned by that separate company, which pays the lender first.

#### Why It Works
Because the parent company's other debts cannot touch that separate box, lenders judge the loan on the *rich customer's* ability to pay rent—not the young cloud company's own finances. In `lab01`, this lowers yearly interest from **14.04%** (lending to the parent company) or **12.75%** (a private loan) down to **6.50%**, saving **$11.25 million to $13.57 million** per $100 million borrowed. In `lab11`, strong-buyer interest fell **7.37 percentage points** from 2023 to 2026 to **6.36%** with **$20 million** of owner cash per $100 million, compared to **8.73%** and **$50 million** of owner cash for a weaker customer (**$2.37 million/year** extra interest per $100 million).

#### Why It Breaks
The separate box only protects the lender while the customer is legally required to keep paying rent. Most contracts include a delivery deadline: if the servers or power arrive late, the customer can legally cancel and walk away. In `lab01`, one cancelled delivery drops incoming cash from **$1.29 coming in for every $1.00 owed** down to **$0.58 coming in for every $1.00 owed**.

#### Why It Is Hard to Fix
Lenders want strict walls so the parent company cannot move chips out or mix bank accounts during trouble. Operators want freedom to share chips across many customers. Keeping the wall solid takes separate bank accounts, separate contracts, and legal proof that a court will not merge the box back into a failing parent.

#### Deep 5-Whys
1. **Why does the separate company box borrow 6 to 7 percentage points cheaper than its parent?** Because lenders are trusting the large customer's signed rent contract, not the young operator's other business bets.
2. **Why does the customer's promise matter more than the AI chips?** Because used AI chips have no guaranteed sale price, while a large cash-rich customer has steady cash to pay rent.
3. **Why can that safety disappear in one day?** Because late power or late servers let the customer cancel, dropping cash from **$1.29 per $1.00 owed** down to **$0.58 per $1.00 owed**.
4. **Why can't the box just sign a new customer the next morning?** Because finding and setting up a new large customer takes months while monthly loan bills never stop.
5. **Real wall (`information`):** The interest rate depends on verified contract strength and buyer cash strength, not on the sticker price of the chips.
- **Test that proves this wrong:** If an AI server room with no strong customer contract regularly borrows at **6.36%–6.50%** with only **$20 million** of owner cash per $100 million, this explanation is wrong.

---

### Part 2: Group Loans, Silent Lenders & Paying Only When Racks Arrive (`lab09`, `lab10`)

#### What Is Happening (From Scratch)
A $500 million to $1 billion AI server loan is too big for one bank to hold alone, so a group of banks and insurance companies splits it. One or two **lead banks** organize the loan and run the votes; other **side lenders** buy a slice of the payments. Also, because 10,000 servers do not arrive in one day, lenders use a **pay-as-racks-arrive loan**: the borrower pays a small waiting fee until racks actually ship, instead of borrowing all $725 million on Day 1 and paying full interest on idle cash.

#### Why It Works
Splitting the loan keeps any single bank from taking too much risk. Paying only as racks arrive saves huge idle interest: in `lab10`, on a **$725 million** loan, a 90-day waiting fee costs **$476,712** instead of **$8,020,684** in full interest on unused cash—saving **$7.54 million** before the first server turns on.

#### Why It Breaks
Two hidden traps hurt lenders:
- **No vote for silent side lenders (`lab09`):** Commercial banks hold **72.41%** of lead seats, while insurance companies hold **0** lead seats and **4** side seats. If the borrower falls behind, a **60.0%** lead vote can approve a delay over objections while a silent side lender holds **0.0%** direct vote—creating **$27.75 million** in extra loss as used chip prices keep dropping during the delay.
- **Wiring cash on a price quote (`lab10`):** If the bank sends cash based only on a seller's *price quote* instead of checking real delivered serial numbers, a stalled shipment leaves **$241.67 million** of loan money out the door with zero working servers behind it—versus **$0** stranded when an outside inspector checks every serial number before cash leaves.

#### Why It Is Hard to Fix
Chip sellers demand fast upfront deposits, and lead banks earn upfront fees that can make delaying action look better to them than taking an early loss. Checking every rack's serial number, shipping receipt, and power-on test takes real engineering work before each wire.

#### Deep 5-Whys
1. **Why do silent side lenders lose $27.75 million more during trouble?** Because they bought a share of the payments without a direct voting seat at the table (`0.0%` vote).
2. **Why do lead banks vote to delay action while chips are losing value?** Because relationship fees and avoiding an immediate loss mark can make waiting look better to the lead bank.
3. **Why does wiring cash on a price quote strand $241.67 million?** Because a quote is only an estimate, not proof that real servers with serial numbers are delivered and bolted into a powered rack.
4. **Why can't lenders fix a bad wire afterward?** Because once cash leaves the bank account, the seller already has the money and the lender has no working machines to hold.
5. **Real walls (`incentive_or_proxy_gap` & `feedback_or_delay`):** Split voting separates who decides from who pays the loss, and unverified cash wires turn shipping delays into unbacked debt.
- **Test that proves this wrong:** If silent side lenders get back the exact same dollar share as voting lead banks across delayed defaults, or if quote-based wires suffer zero stranded debt during shipment stalls, this explanation is wrong.

---

### Part 3: Paper Book Value vs. Real Resale Price, Padded Parts Bills & Repair Plans (`lab02`, `lab07`)

#### What Is Happening (From Scratch)
When a company buys $10 million of AI servers, it writes down the cost on its accounting books slowly over 6 years (so after 3 years, the books say **$5.0 million**). Meanwhile, the lender lent **$7.0 million** on Day 1 (70% of the $10 million price), expecting the used machines to always be worth more than the remaining loan. In addition, the purchase bill often bundles servers, cables, and setup labor together, and the chip maker provides a repair-and-replacement plan (a warranty) if parts break.

#### Why It Works
Spreading cost evenly over 6 years keeps yearly reported profits smooth, and borrowing for the whole rack lets operators build big rooms without paying all cash on Day 1.

#### Why It Breaks
Three hidden value drops wipe out the lender's safety cushion:
- **Paper books vs. real sale price (`lab02`):** On a **$10 million** purchase, Year-3 accounting books still read **$5.0 million**, while the real resale price has already dropped to **$3.01 million**—a **$1.99 million** gap. By Year 2, for every **$100** the used machines are worth in the real market, the borrower still owes the bank **$93.50**, leaving almost no safety margin.
- **Padded parts bills (`lab07`):** A **12.5%** markup hidden inside the parts bill on 64 servers (**$20.16 million** billed vs. **$17.92 million** true hardware cost) means that on Day 1, the lender already lent **$78.70** for every **$100** of real hardware (instead of $70.00).
- **Lost manufacturer repair plans (`lab07`):** If the servers lose their manufacturer repair plan when a lender takes them back, Year-2 resale drops from **$9.86 million** to **$6.81 million**—erasing **$3.05 million**.

#### Why It Is Hard to Fix
Used AI servers do not trade on a public exchange where everyone sees daily prices. Seller bills mix setup labor into hardware totals, and makers often refuse to transfer repair plans to a new owner unless the lender gets written permission before closing.

#### Deep 5-Whys
1. **Why does a loan that started at $70 per $100 of hardware climb to $93.50 per $100 of real resale value by Year 2?** Because the loan pays down slower than used chip prices fall.
2. **Why do used chip prices fall faster than a 6-year straight line?** Because each newer chip generation does the same AI work using less electricity and money, immediately cutting what buyers will pay for older chips by 30%–60%.
3. **Why does a 12.5% parts-bill markup permanently weaken the loan?** Because soft setup costs sell for $0 if the lender has to sell the machines.
4. **Why does losing the maker's repair plan destroy $3.05 million of resale value?** Because buyers will not pay full price for complex liquid-cooled AI servers that the maker refuses to fix.
5. **Real walls (`sample_support` & `boundary_constraint`):** Few public used-chip sales hide the true price drop, and repair-plan transfer rules form a hard legal wall around resale value.
- **Test that proves this wrong:** If 3-year-old AI servers regularly resell at or above their 6-year accounting book value even without transferable maker repair plans, this explanation is wrong.

---

### Part 4: Empty Server Hours, Fixed Monthly Bills & Unreliable Price Lists (`lab03`, `lab08`)

#### What Is Happening (From Scratch)
Running a room of **1,024 H100 AI chips** costs **$1.565 million every single month** in electricity, cooling, room rent, staff pay, and monthly loan payments. Those bills stay fixed whether the chips are rented out 100% of the time or sitting completely empty. Meanwhile, some lenders try to check fair rent prices using public online GPU rental price trackers.

#### Why It Works
When the room stays **85% busy**, the operator collects enough rent to pay all $1.565 million in monthly bills and keep **+$341,176/month** in leftover cash (`lab03`).

#### Why It Breaks
- **The 69.79% break-even cliff (`lab03`):** The room must stay at least **69.79% busy** just to break even ($0 leftover). If busy time drops from **85%** down to **55%**, monthly cash flips from **+$341,176** to **−$331,592**—a **$672,768/month** swing straight into cash loss.
- **Unreliable public rental price lists (`lab08`):** Public GPU rental trackers have very little real trading. Historical GPU Rental Prices were revised downward by **−10.77%**; the Ornn tracker rewrote **83.1%** of past days (up to **5.6%** in one day); and one tiny **$480** trade moves an uncapped 1-hour average price by **5.71%**, compared to **2.0%** when one trader is capped at **10%** of hourly volume.

#### Why It Is Hard to Fix
Standard profit numbers hide the cash cliff because they leave out monthly loan principal payments. Building an honest rental price list requires real buyer-and-seller invoices that private cloud companies rarely share in public.

#### Deep 5-Whys
1. **Why does a 30-point drop in busy time (85% → 55%) swing monthly cash by $672,768?** Because power, room rent, staff, and loan bills ($1.565 million/month) do not shrink when servers sit empty.
2. **Why can't an operator save empty hours and sell them next month?** Because computing time expires every second; an unused hour tonight is gone forever.
3. **Why do public GPU rental trackers rewrite 83.1% of past days?** Because thin trade volume forces trackers to revise earlier estimates after late reports arrive.
4. **Why can a $480 trade move an uncapped hourly average price by 5.71%?** Because low trading volume makes it cheap for one small trade to skew the average unless each trader's share is capped (10%).
5. **Real walls (`waiting_or_movement` & `sample_support`):** Fixed monthly bills collide with expiring server hours, and thin public trading breaks price reliability.
- **Test that proves this wrong:** If operators can pause power, room rent, and loan bills whenever servers sit empty, or if public GPU rental price lists show zero revisions and under 0.1% movement on a $480 trade, this explanation is wrong.

---

### Part 5: Power Buildings, Construction Delays & Landlord Entry Rights (`lab05`, `lab12`)

#### What Is Happening (From Scratch)
AI server rooms draw huge amounts of electricity—often requiring a new **power substation** (utility equipment that steps down high-voltage grid power for the building). Most cloud companies rent cages inside a third-party **data center** (a specialized power-and-cooling building). Legally, that hosting deal is a **service permission**, not a real building lease.

#### Why It Works
Renting an existing power room lets a cloud company launch in months instead of spending years building power stations from scratch. If the borrower stops paying, a pre-signed **three-way landlord entry agreement** lets the lender step into the room with a backup operator so the racks stay powered and earning rent—recovering **$89.5 million (89.5%)** on a **$100 million** defaulted loan (`lab12`).

#### Why It Breaks
- **Tiny building damage caps:** On **$25 million** of servers inside a room, standard hosting permissions cap the building owner's damage payout at three months of fees (**$0.9 million**)—leaving **$24.1 million** of hardware risk on the server owner and lender.
- **Costly power delays (`lab05`):** A **45-day** power substation delay pushes launch from **120** to **165 days**—missing a **150-day** customer walk-away deadline while burning **+$1,566,986** in extra interest before any rent arrives (**$34,821.92/day**).
- **Locked doors during default (`lab12`):** Without a pre-signed landlord entry agreement, the building owner can shut off power or block the door when bills go unpaid, forcing the lender to unbolt and sell the racks for **$45.0 million (45.0%)**—losing **$44.5 million** more than keeping power on.

#### Why It Is Hard to Fix
Data-center owners control scarce electrical power and do not want to give lenders free grace periods or automatic door access unless lenders insist on signing a three-way agreement *before* wiring loan money.

#### Deep 5-Whys
1. **Why does keeping racks powered in place recover $89.5 million vs. $45.0 million in a pull-out?** Because running servers keep collecting customer rent while unplugged servers sell at steep used-hardware discounts.
2. **Why can a building owner lock a lender out of the server room?** Because a hosting permission lacks legal tenant rights and lets landlords shut off power on unpaid bills.
3. **Why does a 45-day power delay threaten the entire loan?** Because daily interest ($34,821.92/day) burns cash while crossing the 150-day deadline lets the customer cancel.
4. **Why won't the building owner pay if servers are damaged?** Because standard hosting permissions cap the building's liability at three months of fees ($0.9 million on $25 million of hardware).
5. **Real walls (`boundary_constraint` & `feedback_or_delay`):** Physical room doors and power shutoffs decide whether servers stay alive, and building delays trigger customer cancellation.
- **Test that proves this wrong:** If lenders routinely unbolt defaulted AI racks, ship them out, and recover 85%+ of loan principal with no pre-signed landlord entry agreement, this explanation is wrong.

---

### Part 6: Chip-Maker Promises, Insurance Gaps & Bankruptcy Court Freezes (`lab04`, `lab06`)

#### What Is Happening (From Scratch)
Big headlines often mention chip makers signing huge agreements—**$36 billion** in promises to rent unsold capacity, **$3.5 billion** in building rent guarantees, and a **$105 billion** campus lease cap. Operators also buy standard hardware insurance (for fires, floods, and storms). Separately, if a borrower runs out of cash and enters bankruptcy court, a judge freezes all lenders from taking machines while the court decides what happens next.

#### Why It Works
Headline capacity agreements show strong demand for running chips. Separately, a written **$4.5 million** resale-price insurance policy (which specifically promises to pay if used chip prices crash) cuts a Year-3 crash loss on a $10 million fleet from **$1.2 million** down to **$0.05 million** (`lab06`).

#### Why It Breaks
- **Zero signed resale-price guarantees (`lab06`):** Across all those billions in capacity and rent promises, public filings state **zero** signed dollar guarantees for what a used GPU will sell for. When Year-3 resale crashes to **$3.0 million** on a **$10 million** fleet, standard fire-and-storm hardware insurance pays **$0.0 million** and chip-maker capacity promises pay **$0.0 million**—leaving a **$1.2 million** lender loss. Even physical storm insurance leaves large out-of-pocket costs before insurance pays a dollar: **2%–5%** for hurricanes (**$0.72M–$1.8M**) and **10%–15%** for earthquakes (**$3.6M–$5.4M**) on a $36 million room.
- **15-month bankruptcy court freeze (`lab04`):** Because AI servers lack the 60-day federal return law that applies to commercial planes, a bankruptcy filing locks servers inside the failing borrower. In `lab04`, a **15-month** court freeze cuts recovery on a **$30 million** loan from **88.0% ($26.39 million)** under a 2-month step-in down to **56.6% ($16.98 million)**—losing **$9.41 million** purely from waiting.

#### Why It Is Hard to Fix
True resale-price insurance is rare and costly because one new chip launch drops the value of *every* older fleet at the exact same time. Avoiding a 15-month court freeze requires keeping servers inside a separate legal company box with pre-signed landlord entry rights before trouble starts.

#### Deep 5-Whys
1. **Why do $36 billion in capacity promises pay $0.0 million when used chip prices crash?** Because they promise to rent idle hours while the room runs; they do not promise to buy used chips at a set price.
2. **Why does standard hardware insurance pay $0.0 million when resale drops 70%?** Because hardware policies cover fire, flood, and storm damage, never market price drops from newer chips.
3. **Why does a 15-month court freeze erase $9.41 million on a $30 million loan?** Because AI chips lose real resale value every single month they sit locked in court.
4. **Why don't AI server lenders get their machines back in 60 days?** Because federal law gives the 60-day fast-return rule only to commercial planes, ships, and railcars—not AI servers.
5. **Real walls (`incentive_or_proxy_gap`, `feedback_or_delay`, `boundary_constraint`):** Headline promises do not match resale-price risk, and court freezes turn calendar delay straight into lost loan money.
- **Test that proves this wrong:** If standard hardware insurance or chip-maker capacity promises pay cash during a pure resale-price drop, or if bankruptcy courts regularly return AI servers in 60 days, this explanation is wrong.

---

## 4. How All Six Parts Connect & What ComputeCredit OS Checks

These six parts form one unbroken chain from Day 1 to final repayment:
1. **Separate company box & customer check** (`lab01`, `lab11`) sets the interest rate and owner cash cushion.
2. **Voting seats & serial-number wire checks** (`lab09`, `lab10`) control who votes in trouble and stop cash from leaving on unverified quotes.
3. **Parts-bill & repair-plan check** (`lab02`, `lab07`) strips out padded bills, locks transferable repair plans, and tracks real resale value.
4. **Busy-rate & price-list check** (`lab03`, `lab08`) watches the 69.79% break-even line and caps any one trader's weight in rental price averages.
5. **Power & room-entry check** (`lab05`, `lab12`) tracks substation dates and locks three-way landlord entry rights before wiring money.
6. **Resale-floor & court-freeze check** (`lab04`, `lab06`) replaces headline illusions with written resale floors and tested step-in plans.

**ComputeCredit OS** records every step in exact whole cents (so pennies never drift), locks every record with a tamper-evident digital fingerprint, holds cash automatically whenever proof is missing or withdrawn, and lets a second officer verify the entire record offline in their own browser without trusting the live server.

---

## 5. Honest Limits: Five Real-World Checks Still Open

Software and math tests prove that our calculations and record checks work internally. They **do not** prove legal enforceability, bank adoption, or real-world cash settlement. Five real-world checks remain **OPEN**:

1. **Six Real Past Loan Replays:** Replaying real draw, delay, and rule-change files from at least two real lending institutions.
2. **Live Shadow Use:** Running alongside a real lending desk with repeat use or payment.
3. **Security & Custody Sign-Off:** Written institutional approval of login, data separation, key storage, audit logs, and backup/restore rules.
4. **Partner Recovery Rehearsal:** A real dry run with named building owners, backup operators, and lawyers using real procedures.
5. **Real Verified Sales Price Feed:** A price reference built from real, permissioned, independently checked buyer-and-seller sales.

---

*Every number is pinned to `data/exports/lab-verification-results.json` (`lab01`–`lab12`) and verified repository sources. Zero assumed background. Plain everyday words only. Zero jargon. Zero analogies. Zero clichés.*
