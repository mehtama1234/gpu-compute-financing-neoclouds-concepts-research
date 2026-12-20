# How AI Computer Loans Actually Work (2023–2026)

**One Question:** Who gets paid, and when, if a room full of AI chips loses its customer or loses its resale value?
**Standard:** Simple everyday words only. No jargon. No analogies. No vague claims. Every number comes from our 12 checked math tests (`lab01`–`lab12`) and pinned filings.

---

## 1. The Big Picture: What Is Actually Happening?

Between 2023 and 2026, companies borrowed tens of billions of dollars to buy AI server racks.

Four physical and legal facts decide whether those loans get paid back or lose money:

1. **Used chip prices fall much faster than accounting books show.** Companies spread the cost of servers evenly across 6 years on paper. In the real market, resale prices drop 30% to 60% right after a newer chip model goes on sale.
2. **An unused hour is gone forever, while bills never stop.** If an AI server sits idle for an hour, you cannot save that hour and sell it next week. Power, cooling, room rent, staff, and loan payments keep running every single day.
3. **A server rack needs a building's power and cooling to earn money.** Unplugged AI servers are heavy metal boxes. Most operators do not own the building; they hold a short service permission, not a real building lease. The building owner caps its own damage payout at about three months of rent.
4. **Bankruptcy court freezes the machines for over a year.** Federal law gives plane lenders a 60-day return rule when an airline goes broke. AI server lenders have no such rule. A court freeze can lock machines inside a failing company for 13 to 15 months while chip value keeps falling.

Because of these four facts, loans split into two very different prices between 2023 and 2026:
- **Loans backed by one strong, signed customer contract** inside a separate legal company box dropped by **7.37 percentage points** from 2023 to 2026—down to **6.36% interest** with **$20M** of owner cash required per $100M (`lab11`).
- **Loans without a strong customer contract** pay **8.73% to 14.04% interest**, require **$50M** of owner cash per $100M (`lab11`, `lab01`), burn cash fast if usage falls below **69.79%** (`lab03`), and recover only **45.0%** in a forced pull-out sale (`lab12`).

---

## 2. The Six Real Walls Behind Every Failure

Every loss in AI server lending hits one of six real walls:

1. **Missing truth (`information`):** Anything a lender does not verify before wiring cash—who pays the rent, whether the parts bill is padded, whether the buyer can walk away—turns into a surprise loss later.
2. **Split goals (`incentive_or_proxy_gap`):** The party that votes on a rule change or writes a headline promise does not always suffer the same cash loss as the lender holding the debt.
3. **Cost of waiting (`feedback_or_delay`):** Every month of delay adds daily interest bills while used chip prices keep dropping.
4. **Too few real sales (`sample_support`):** When only a few used servers or rental hours trade in public, published price numbers jump around and mislead lenders.
5. **Fixed daily bills vs. vanishing hours (`waiting_or_movement`):** Monthly bills stay fixed while unsold server hours disappear every night.
6. **Physical and legal walls (`boundary_constraint`):** Locked server-room doors, power shutoffs, repair-plan transfer rules, and court freezes decide who actually controls the machines.

---

## 3. Deep First-Principles Breakdown (All Six Parts)

For every part below, we answer four direct questions in plain words: **Why it works**, **Why it breaks**, **Why it is hard to fix**, and the **Deep 5-Whys**.

---

### Part 1: Separate Company Boxes & Customer Credit Pricing (`lab01`, `lab11`)

#### Why It Works
Putting one signed customer rent contract and its dedicated AI racks inside a separate company box cuts those racks off from the parent company's other debts. A strong, cash-rich customer pays rent straight into a locked bank account inside that box. Lenders price the loan on the customer's ability to pay, not the young operator's own credit. In `lab01`, this lowers the interest rate from **14.04%** (parent company debt) or **12.75%** (private loan) down to **6.50%**—saving **$11.25M to $13.57M** per $100M borrowed. In `lab11`, strong-buyer rates fell **7.37 percentage points** from 2023 to 2026 to **6.36%** with **$20M** of owner cash on a $100M fleet, compared to **8.73%** and **$50M** of owner cash for a weaker buyer (**$2.37M/year** extra interest per $100M).

#### Why It Breaks
The separate box only protects the lender while the customer is legally forced to keep paying. Most rent contracts let the customer cancel if the racks or power arrive past the promised date. In `lab01`, a single delivery cancellation cuts the cash coming in divided by the debt bill due from **1.29x** down to **0.58x**—meaning the box suddenly collects barely half of what it owes.

#### Why It Is Hard to Fix
Lenders want strict walls so the parent company cannot move racks or mix cash during trouble. Operators want freedom to shift machines across many customers. Keeping the wall solid takes strict separate bank accounts, separate contracts, and legal proof that a court will not merge the box back into a failing parent.

#### Deep 5-Whys
1. **Why does a separate company box borrow 6 to 7 percentage points cheaper than its parent?** Because lenders are judging the strong customer's signed promise to pay, not the operator's other debts.
2. **Why does the customer's promise matter more than the AI chips?** Because used AI chips have no guaranteed sale price, while a large cash-rich customer has steady money to pay rent.
3. **Why can that safety disappear in one day?** Because late power or late servers trigger contract walk-away clauses, dropping cash coverage from **1.29x** to **0.58x**.
4. **Why can't the box just sign a new customer right away?** Because finding and setting up a new large customer takes months while loan bills keep arriving every month.
5. **Real wall (`information`):** The interest rate depends on verified contract strength and buyer payment strength, not on the sticker price of the chips.
- **Test that proves this wrong:** If an AI server cluster with no strong customer contract regularly borrows at **6.36%–6.50%** with only **20%** owner cash, this explanation is wrong.

---

### Part 2: Group Loans, Silent Lenders & Pay-As-Racks-Arrive Draws (`lab09`, `lab10`)

#### Why It Works
No single bank wants to lend $500M to $1B alone, so a group of banks and insurers splits the loan. At the same time, a pay-as-racks-arrive loan lets the borrower pull cash only when servers ship instead of paying full interest on cash sitting unused. In `lab10`, on a **$725M** loan, paying a 90-day waiting fee costs **$476,712** instead of **$8,020,684** in full interest on idle cash—saving **$7.54M** before the first server turns on.

#### Why It Breaks
Two structural traps sit inside group loans and cash releases:
- **No vote for silent lenders (`lab09`):** Commercial banks hold **72.41%** of lead seats, while insurers hold **0** lead seats and **4** side seats. With a **60.0%** lead vote, lead banks can approve a rule delay over objections while a silent side lender holds **0.0%** direct vote—creating **$27.75M** of extra loss as chip values keep falling during the delay.
- **Sending cash on a price quote (`lab10`):** If the bank wires cash based on a seller's *price quote* instead of checking real delivered serial numbers, a stalled shipment strands **$241.67M** of debt with no working servers behind it—versus **$0** stranded when an outside inspector checks every serial number before cash leaves.

#### Why It Is Hard to Fix
Chip sellers demand fast upfront deposits, and lead banks earn upfront fees that reward keeping a borrower alive with delays rather than taking an early loss. Checking every rack's serial number, shipping receipt, and power-on test takes real engineering work before each wire.

#### Deep 5-Whys
1. **Why do silent side lenders lose $27.75M more during trouble?** Because they bought a share of the payments without a direct vote at the decision table (`0.0%` vote).
2. **Why do lead banks vote to delay action even when chips are losing value?** Because relationship fees and avoiding an immediate loss mark can make waiting look better to the lead bank.
3. **Why does wiring cash on a seller's price quote strand $241.67M?** Because a quote is only an estimate, not proof that real servers with serial numbers are bolted into a powered rack.
4. **Why can't lenders fix a bad wire afterward?** Because once cash leaves the account, the seller already has the money and the lender has no working machines to hold.
5. **Real walls (`incentive_or_proxy_gap` & `feedback_or_delay`):** Split voting separates who decides from who pays the loss, and unverified cash wires turn shipping delays into unbacked debt.
- **Test that proves this wrong:** If silent side lenders recover the exact same dollar share as voting lead banks across delayed defaults, or if quote-based wires suffer zero stranded debt during shipment stalls, this explanation is wrong.

---

### Part 3: Paper Book Value vs. Real Resale Price, Padded Parts Bills & Repair Plans (`lab02`, `lab07`)

#### Why It Works
Accounting rules let companies write down server cost evenly over 6 years so yearly profits look smooth. Financing the full rack—chips, switches, cables, and setup—lets operators build large rooms without paying all cash on Day 1.

#### Why It Breaks
Three hidden value drops eat away the lender's safety cushion:
- **Paper value vs. real sale price (`lab02`):** On a **$10M** chip purchase, Year-3 accounting books still list **$5.0M**, while the real resale price has already fallen to **$3.01M**—a **$1.99M** gap. On a loan that started at 70% of purchase price, the remaining loan rises to **93.5%** of real resale value in Year 2, leaving almost no safety margin.
- **Padded parts bills (`lab07`):** A **12.5%** markup hidden inside the parts bill on 64 servers (**$20.16M** billed vs. **$17.92M** true hardware cost) pushes the true Day-1 loan share from **70.0%** up to **78.7%** before the servers even run one job.
- **Lost manufacturer repair plans (`lab07`):** If the servers lose their transferable manufacturer repair plan when a lender takes them back, Year-2 resale drops from **$9.86M** to **$6.81M**—wiping out **$3.05M**.

#### Why It Is Hard to Fix
Used AI servers do not trade on an open public exchange. Seller bills mix setup labor and cables into hardware totals, and manufacturers often block repair-plan transfers unless the lender gets written permission before closing.

#### Deep 5-Whys
1. **Why does a 70% Day-1 loan climb to 93.5% of real machine value by Year 2?** Because the loan pays down slower than used chip prices fall.
2. **Why do used chip prices fall faster than a 6-year straight line?** Because each new chip generation does the same work for less power and money, immediately cutting what buyers will pay for older chips by 30%–60%.
3. **Why does a 12.5% parts-bill markup permanently weaken the loan?** Because soft setup costs have zero resale value if the lender has to sell the hardware.
4. **Why does losing the manufacturer repair plan destroy $3.05M of resale value?** Because buyers will not pay full price for complex liquid-cooled AI servers that the maker refuses to fix or replace.
5. **Real walls (`sample_support` & `boundary_constraint`):** Few public used-chip sales hide the true price drop, and repair-plan transfer rules create a hard legal wall around resale value.
- **Test that proves this wrong:** If 3-year-old AI servers regularly resell at or above their 6-year straight-line accounting value even without transferable manufacturer repair plans, this explanation is wrong.

---

### Part 4: Vanishing Server Hours, Usage Cliffs & Thin Rental Price Lists (`lab03`, `lab08`)

#### Why It Works
When a room of AI servers stays busy on signed contracts, it brings in strong cash. In `lab03`, **1,024 H100 chips** running **85%** busy clear **+$341,176/month** in net cash after paying power, room rent, staff, and debt bills.

#### Why It Breaks
Because every major running cost is fixed, usage has a sharp drop-off:
- **The 69.79% usage cliff (`lab03`):** Those 1,024 H100 chips carry a fixed monthly bill of **$1.565M/month**. Break-even sits at **69.79%** busy. Dropping from **85%** busy to **55%** busy flips monthly cash from **+$341,176** to **-$331,592**—a **$672,768/month** swing straight into cash loss.
- **Unreliable public rental price lists (`lab08`):** Public GPU rental price trackers have very thin trading. Historical GPU Rental Prices were revised downward by **-10.77%**; the Ornn price list changed **83.1%** of past days (up to **5.6%** in a single day); and one **$480** trade moves an uncapped 1-hour average price by **5.71%**, compared to **2.0%** when one trader is capped at **10%** of hourly volume.

#### Why It Is Hard to Fix
Standard operating profit numbers hide the cash cliff because they leave out loan principal payments. Building an honest rental price list requires verified, real buyer-and-seller invoices that private cloud operators rarely share in public.

#### Deep 5-Whys
1. **Why does a 30-point drop in usage (85% → 55%) swing monthly cash by $672,768?** Because power, room rent, staff, and debt payments ($1.565M/month) stay fixed even when servers sit empty.
2. **Why can't an operator store unsold server hours for next month?** Because computing time expires every second; an unused hour at night disappears forever.
3. **Why do public GPU rental trackers rewrite 83.1% of past days?** Because thin trade volume forces trackers to revise earlier estimates after late reports arrive.
4. **Why can a $480 trade move an uncapped hourly average price by 5.71%?** Because low trading volume makes it cheap for one small trade to skew the average unless each participant's weight is capped (10%).
5. **Real walls (`waiting_or_movement` & `sample_support`):** Fixed monthly bills collide with expiring server hours, and thin public trading breaks price reliability.
- **Test that proves this wrong:** If operators can pause power, room rent, and loan bills whenever servers sit idle, or if public GPU rental price lists show zero revisions and under 0.1% movement on a $480 trade, this explanation is wrong.

---

### Part 5: Data-Center Power, Building Delays & Landlord Step-In Rights (`lab05`, `lab12`)

#### Why It Works
Renting space, power, and cooling inside an existing data center lets operators launch clusters in months instead of spending years building power substations.

#### Why It Breaks
A data-center hosting contract is legally a **service permission**, not a real building lease:
- **Tiny damage caps:** On **$25M** of servers in a room, the building owner's standard damage cap is about three months of fees (**$0.9M**)—leaving **$24.1M** of hardware risk on the server owner and lender.
- **Costly power delays (`lab05`):** A **45-day** power substation delay pushes launch from **120** to **165 days**—missing a **150-day** customer walk-away deadline while burning **+$1,566,986** in extra interest before revenue starts (**$34,821.92/day**).
- **Locked doors during default (`lab12`):** If the operator stops paying and the lender has no pre-signed landlord step-in agreement, the landlord can shut off power or block entry, forcing a rushed pull-out sale. On a **$100M** defaulted loan, forced pull-out recovers **$45.0M (45.0%)**. With a pre-signed landlord step-in agreement and a ready backup operator, the racks stay powered and earning—recovering **$89.5M (89.5%)**, a **+$44.5M** gain.

#### Why It Is Hard to Fix
Data-center landlords own scarce electrical power and do not want to give lenders free grace periods or automatic entry rights unless lenders insist on signing a three-way agreement *before* wiring loan money.

#### Deep 5-Whys
1. **Why does keeping racks powered in place recover $89.5M vs. $45.0M in a pull-out?** Because running servers keep collecting rent while unplugged servers sell at steep used-hardware discounts.
2. **Why can a building owner lock a lender out of the server room?** Because a hosting contract is a service permission without legal tenant protection, and unpaid power bills give landlords shutoff rights.
3. **Why does a 45-day power delay threaten the entire loan?** Because daily interest ($34,821.92/day) burns cash reserves while crossing the 150-day deadline lets the customer cancel.
4. **Why won't the data center pay if servers are damaged?** Because standard hosting permissions cap the provider's liability at three months of fees ($0.9M on $25M of hardware).
5. **Real walls (`boundary_constraint` & `feedback_or_delay`):** Physical room access and power shutoffs decide whether servers stay alive, and building delays trigger customer cancellation.
- **Test that proves this wrong:** If lenders routinely unbolt defaulted AI racks, ship them out, and recover 85%+ of loan principal with no pre-signed landlord step-in agreement, this explanation is wrong.

---

### Part 6: Chip-Maker Promises, Insurance Gaps & Bankruptcy Court Freezes (`lab04`, `lab06`)

#### Why It Works
Large chip-maker commitments—such as **$36B** in unsold-capacity promises, **$3.5B** in data-center rent guarantees, and a **$105B** campus lease cap—show strong demand for running chips. Separately, a written **$4.5M** resale-price insurance policy cuts a Year-3 crash loss on a $10M fleet from **$1.2M** down to **$0.05M**.

#### Why It Breaks
The fine print exposes two major gaps:
- **Zero signed resale-price guarantees (`lab06`):** Across all those billions in capacity and rent promises, filings state **zero** signed dollar guarantees for what a used GPU will sell for. When Year-3 resale crashes to **$3.0M** on a **$10M** fleet, standard fire-and-storm hardware insurance pays **$0.0M** and chip-maker capacity promises pay **$0.0M**—leaving a **$1.2M** lender loss. Even physical storm insurance leaves large out-of-pocket deductibles: **2%–5%** for hurricanes (**$0.72M–$1.8M**) and **10%–15%** for earthquakes (**$3.6M–$5.4M**) on a $36M room.
- **15-month bankruptcy court freeze (`lab04`):** Because AI servers lack the 60-day federal return rule that applies to commercial aircraft, a Chapter 11 filing traps servers inside the failing borrower. In `lab04`, a **15-month** court freeze cuts recovery on a **$30M** loan from **88.0% ($26.39M)** under a 2-month step-in down to **56.6% ($16.98M)**—creating **$9.41M** in pure wait-driven loss.

#### Why It Is Hard to Fix
True resale-price insurance is rare and costly because one new chip launch drops the value of *every* older fleet at the exact same time. Avoiding a 15-month court freeze requires keeping the servers inside a separate legal company box with pre-signed step-in rights before trouble starts.

#### Deep 5-Whys
1. **Why do $36B in capacity promises pay $0.0M when used chip prices crash?** Because they promise to rent idle hours while the cluster runs; they do not promise to buy used chips at a set price.
2. **Why does standard hardware insurance pay $0.0M when resale value drops 70%?** Because hardware policies cover fire, flood, and storm damage, never market price drops from newer chips.
3. **Why does a 15-month court freeze erase $9.41M on a $30M loan?** Because AI chips lose real resale value every single month they sit locked in court.
4. **Why don't GPU lenders get their machines back in 60 days?** Because Congress wrote the 60-day fast-return rule only for aircraft, ships, and railcars—not AI servers.
5. **Real walls (`incentive_or_proxy_gap`, `feedback_or_delay`, `boundary_constraint`):** Headline promises do not match resale-price risk, and court freezes turn calendar delay straight into lost principal.
- **Test that proves this wrong:** If standard hardware insurance or chip-maker capacity promises pay cash during a pure resale-price drop, or if bankruptcy courts regularly return AI servers to lenders in 60 days, this explanation is wrong.

---

## 4. How All Six Parts Connect & What ComputeCredit OS Checks

These six parts form one unbroken chain from the day a loan is signed to the day the last dollar is collected:
1. **Separate box & customer check** (`lab01`, `lab11`) sets the interest rate and owner cash cushion.
2. **Voting rules & serial-number draw checks** (`lab09`, `lab10`) control who votes in trouble and stop cash from leaving on unverified quotes.
3. **Parts-bill & repair-plan check** (`lab02`, `lab07`) strips out padded bills, locks transferable repair plans, and tracks real resale value.
4. **Usage & price-list check** (`lab03`, `lab08`) watches the 69.79% break-even line and caps single-trader weight in rental price averages.
5. **Power & room step-in check** (`lab05`, `lab12`) tracks substation dates and locks three-way landlord entry rights before wiring money.
6. **Resale-floor & court-freeze check** (`lab04`, `lab06`) replaces headline illusions with written resale floors and tested step-in plans.

**ComputeCredit OS** records every step in exact whole cents (never rounded decimals), locks every record with a tamper-evident fingerprint, holds cash automatically when proof is missing or withdrawn, and lets a second officer verify the entire record offline in their own browser without trusting the live server.

---

## 5. Honest Limits: Five Real-World Checks Still Open

Software and math tests prove that our calculations and record checks work internally. They **do not** prove legal enforceability, bank adoption, or real-world settlement. Five real-world checks remain **OPEN**:

1. **Six Real Past Loan Replays:** Replaying real draw, delay, and rule-change files from at least two real lending institutions.
2. **Live Shadow Use:** Running alongside a real lending desk with repeat use or payment.
3. **Security & Custody Sign-Off:** Written institutional approval of login, data separation, key storage, audit logs, and backup/restore rules.
4. **Partner Recovery Rehearsal:** A real dry run with named building owners, backup operators, and lawyers using real procedures.
5. **Real Verified Sales Price Feed:** A price reference built from real, permissioned, independently checked buyer-and-seller sales.

---

*Every number is pinned to `data/exports/lab-verification-results.json` (`lab01`–`lab12`) and verified repository sources. Plain everyday words only. Zero jargon. Zero analogies. Zero clichés.*
