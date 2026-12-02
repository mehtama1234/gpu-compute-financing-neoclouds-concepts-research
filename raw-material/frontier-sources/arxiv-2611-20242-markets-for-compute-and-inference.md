# Markets for Compute and Inference: Structure, Financing, and Risk (arXiv:2611.20242, Nov 2026)

- **Lens:** `academia`
- **Source URL:** https://arxiv.org/html/2611.20242v1
- **Content-Type:** `text/html; charset=utf-8`
- **Original Length:** 126486 chars

---

Markets for Compute and Inference:Structure, Financing, and Risk Transfer
Skip to main content
Report GitHub Issue
×
Title:
Content selection saved. Describe the issue below:
Description:
Submit without GitHub
Submit in GitHub
Why HTML?
Report Issue
Back to Abstract
Download PDF
Contents
Reading mode
Colour theme
Abstract
1 Introduction
2 Notation and definitions
2.1 The two goods
2.2 Quantities
2.3 The bridge between the two prices
2.4 Note and hedge quantities
2.5 Process parameters
3 The landscape: supply and demand
3.1 Supply
3.2 The binding constraint is power
3.3 Demand, and where it is moving
3.4 Why the two sides do not net out
4 What is traded, and what each contract means
4.1 The physical market
4.2 Venues away from an exchange
4.3 The reference indices
4.4 The exchange contracts
4.5 The inference leg
4.6 What remains uncovered
5 Compute and inference
5.1 Without a carry trade, the forward curve is not pinned to spot
5.2 An accelerator-hour is not one good
5.3 The token is the better unit of account and the harder one to
standardise
5.4 Why one hedge does not cover the other
5.5 Utilisation is the transmission channel
6 Price formation
6.1 What moves the rental rate
6.2 What moves the token price
6.3 Price at a fixed capability
6.4 Substitution toward open weights
6.5 A specification for the rental rate
6.6 Why not geometric Brownian motion
6.7 Why we do not estimate it
7 Financing raised against future capacity revenue
7.1 What has been raised
7.2 The asset class repriced, and then split
7.3 What the loan documents price, and what trades on it
7.4 Circularity
7.5 What the rating agencies now say
8 Demand and supply for risk transfer
8.1 Hedging demand is a duration mismatch, not a fleet size
8.2 The two legs are disclosed under different accounting standards
8.3 The one mismatch the filings prove
8.4 The larger exposure is the part nobody dates
8.5 How long contracts actually run
8.6 What operators already pay for certainty
8.7 Take-or-pay fixes volume, not price
8.8 The one renewal risk with a price
8.9 What becomes observable once contracts trade
9 A note that sells protection on the rental rate
9.1 The instrument
9.2 A worked example
9.3 Who takes each side
9.4 Collateral
9.5 What can be hedged on an exchange
9.6 Credit as the other hedge
9.7 What we cannot yet price
10 Conclusion
References
License: CC BY-NC-ND 4.0
arXiv:2611.20242v1 [q-fin.CP] 15 Nov 2026
Markets for Compute and Inference:
Structure, Financing, and Risk Transfer
Gabriel Borrageiro
Affiliation: Department of Computer Science, University College London
Affiliation: Gower Street, London WC1E 6BT, United Kingdom
Affiliation: g.borrageiro@ucl.ac.uk
ORCID 0000-0002-0063-7103
13 November 2026
Abstract
Capacity to run large language models is rented by the accelerator-hour, and
their output is sold by the million tokens. Both goods now have published price
indices, an over-the-counter forward has traded on one, a perpetual future
on one is listed offshore, and CME and ICE have specified futures on rental indices that await the
United States regulator. We ask what in these two markets can be hedged,
by whom, and at what price.
Three findings stand out. First, the price that exchange contracts settle on
is not the price that drives operators’ revenue. Every contract references the
published short-dated rental rate, while most revenue, and with it credit
quality, comes from private multi-year contracts whose prices are largely
undisclosed. Second, the token price and the rental rate are linked by an
identity through throughput and margin, but they are different exposures, so a
hedge on the rental rate does not hedge the cost of inference; at the
measured capability of GPT-5 the cheapest list price fell by a factor of
17 in twelve months, and by far less at lower capability. Third, the demand for hedging already sits in credit
agreements, as the years by which operators’ debt outlives their contracted
revenue. Filings cannot measure that gap, because debt is scheduled year by year while
contracted revenue rarely is, and the one
loan that prices it settles the risk by cash prepayment against a model only
the parties see.
We design a reverse convertible note through which leveraged operators could
buy protection against falling rental rates. Its coupon depends steeply on the
annualised volatility of the rental rate, which the two public indices put
between about 5% and 89% according to how each
is built and the horizon measured; across that range the fair one-year coupon
runs from 4.1% to 31.5%.
Contents
1 Introduction
2 Notation and definitions
2.1 The two goods
2.2 Quantities
2.3 The bridge between the two prices
2.4 Note and hedge quantities
2.5 Process parameters
3 The landscape: supply and demand
3.1 Supply
3.2 The binding constraint is power
3.3 Demand, and where it is moving
3.4 Why the two sides do not net out
4 What is traded, and what each contract means
4.1 The physical market
4.2 Venues away from an exchange
4.3 The reference indices
4.4 The exchange contracts
4.5 The inference leg
4.6 What remains uncovered
5 Compute and inference
5.1 Without a carry trade, the forward curve is not pinned to spot
5.2 An accelerator-hour is not one good
5.3 The token is the better unit of account and the harder one to
standardise
5.4 Why one hedge does not cover the other
5.5 Utilisation is the transmission channel
6 Price formation
6.1 What moves the rental rate
6.2 What moves the token price
6.3 Price at a fixed capability
6.4 Substitution toward open weights
6.5 A specification for the rental rate
6.6 Why not geometric Brownian motion
6.7 Why we do not estimate it
7 Financing raised against future capacity revenue
7.1 What has been raised
7.2 The asset class repriced, and then split
7.3 What the loan documents price, and what trades on it
7.4 Circularity
7.5 What the rating agencies now say
8 Demand and supply for risk transfer
8.1 Hedging demand is a duration mismatch, not a fleet size
8.2 The two legs are disclosed under different accounting standards
8.3 The one mismatch the filings prove
8.4 The larger exposure is the part nobody dates
8.5 How long contracts actually run
8.6 What operators already pay for certainty
8.7 Take-or-pay fixes volume, not price
8.8 The one renewal risk with a price
8.9 What becomes observable once contracts trade
9 A note that sells protection on the rental rate
9.1 The instrument
9.2 A worked example
9.3 Who takes each side
9.4 Collateral
9.5 What can be hedged on an exchange
9.6 Credit as the other hedge
9.7 What we cannot yet price
10 Conclusion
References
1 Introduction
Capacity to run large language models is rented by the accelerator-hour, and
the output of those models is sold by the million tokens. Both have become
priced goods with published indices. An over-the-counter trade has been
executed against one of those indices and a perpetual future on it lists
offshore. CME and ICE have
specified monthly futures on rental indices, Nodal Exchange and Architect have
announced their own, and the Commodity Futures Trading Commission has asked
publicly how such contracts should be listed. We ask what in these two markets
can be hedged, by whom and at what price, and what can at present only be
assumed.
The question is harder than its counterpart in an established commodity, for
two reasons. The first is that capacity cannot be held. In a market for a
storable commodity, or for currency or a bond, a forward price is tied to spot
by a buy-and-hold trade: buy now, finance the position and deliver later. An
hour of accelerator time used today cannot be delivered next month, so no such
trade exists, and the forward curve is set by expectations and risk premia
rather than by spot plus the cost of carry. The second reason is that the visible price is not the one that matters.
In most commodity markets the liquid, visible, short-dated price is the
benchmark off which long-dated bilateral deals are priced. Here the multi-year
committed contracts are the economics, because they are what lenders
underwrite, yet they are bilateral and largely undisclosed, while the visible
hourly rate cards set a small share of operators’ revenue. Every cash-settled
contract filed, announced or listed settles on that visible rental rate. Tokens
can be bought forward only physically, and no option on either good is listed.
We make five contributions. First, we describe the physical market, the venues,
the reference indices and the exchange contracts, and record the status of each
contract as at the date of this paper. Second, we state the identity linking
the token price to the rental rate through throughput and margin, show that a
hedge on one is not a hedge on the other, and read the identity from published
data: at the measured capability of GPT-5 the cheapest list price fell by a
factor of 17 in twelve months, and by a factor of two or less at
lower levels of capability. Third, from filings we document the debt
raised against capacity revenue and show that hedging demand is the gap between
when operators’ debt falls due and when their contracted revenue runs out. That
gap cannot be measured from published information, because operators schedule debt year by year and, with few exceptions, report
contracted revenue in coarse bands or as a single total; one credit
agreement settles it by cash prepayment against a model that is not public.
Fourth, we specify a process for the rental rate and show why it cannot yet be
estimated: the two rental indices freely available to us, one built from rate
cards and one from transactions, disagree about its volatility by a factor of about seven to
twelve, according to the horizon measured. Fifth, we design a reverse convertible note through which leveraged
operators could buy protection against a fall in rental rates, and show that
its coupon depends steeply on that unmeasured volatility.
Prices, index levels, filings and model scores are collected from public
sources, every figure and table is generated from those records, and the data
end on 13 November 2026.
Section 2 fixes notation. Section 3
describes supply and demand, Section 4 the instruments,
and Section 5 the relationship between the two
goods. Section 6 turns to price formation,
Section 7 to financing, and Section 8 to
the demand for risk transfer. Section 9 sets out the note and
Section 10 concludes.
2 Notation and definitions
This section collects the notation used across the whole document. Sections
6 and 9 introduce further quantities
local to their own arguments.
2.1 The two goods
An accelerator is a processor built for the dense parallel arithmetic
that neural networks require: a graphics processing unit or a purpose-built
equivalent. The NVIDIA H100 and B200 are the models on which CME and ICE have
written their compute futures (Section 4.4 ). The accelerator is
the unit of capacity the industry buys, installs, finances and rents, and we
prefer the word to “GPU” because several of the devices in question are not
graphics processors.
A frontier laboratory is a firm that trains and sells access to
general-purpose models at the leading edge of capability. Frontier
laboratories are the largest single buyers of compute and the sellers of most
inference; they appear throughout as buyers rather than sellers of capacity,
which is why Section 9 finds them on the same side of a
protection trade as the investors rather than opposite them.
Definition 2.1 (Compute) .
Compute is the rental of accelerated hardware for a period of time. The
buyer obtains the exclusive use of a stated number of accelerators of a stated
model, in a stated location, for a stated interval. Compute is an input good:
it is consumed to produce something else.
Definition 2.2 (Inference) .
Inference is the sale of model output. The buyer submits text or other
data to a trained model and pays for the output returned, metered by token
count. Inference is a finished good: it is what compute is consumed to
produce.
Neither good can be bought today and held for later. An accelerator-hour that
passes unused is gone, and so is an idle inference endpoint. For a storable
commodity, a currency or a bond, a forward price is tied to the spot price by
exactly that trade: buy the good now and carry it to delivery, paying the cost
of financing and storage and earning any yield it provides. Without it, the
forward curve still has a shape, set by expected supply and demand, by a risk
premium and by speculative positioning, but nothing pins it to today’s price.
Section 5.1 draws the consequences.
2.2 Quantities
We index calendar time by t t and write T T for the settlement or maturity date
of a contract. Two clocks are in use and we state which applies throughout: the
price dynamics of Section 6 are written in days,
because that is the sampling frequency of the underlying indices, while the
contract and discounting arithmetic of Section 9 is written in
years, because that is how rates and coupons are quoted. Where both appear, 365
days is one year.
An accelerator model is a specific piece of hardware, such as the
NVIDIA H100 or B200. We index accelerator models by g g .
The rental rate is the price paid to rent one accelerator for one hour.
It is the observable price of compute, and it is what capacity indices and
listed futures settle against. We write it R t ( g ) R^{(g)}_{t} , in US dollars per
accelerator-hour.
The futures price is the price agreed today for rental delivered in a
future settlement month. It is the quantity a hedger transacts in. We write it
F t ( g ) ​ ( T ) F^{(g)}_{t}(T) , in dollars per accelerator-hour.
A language model is a specific trained model sold through an inference
endpoint. We index language models by m m .
The token price is the price paid for one million tokens of model
output. It is the observable price of inference. We write it P t ( m ) P^{(m)}_{t} , in
dollars per million tokens.
Throughput efficiency is the quantity of output a model produces from
one accelerator-hour. It is the conversion factor between the two goods, and
improvements in it are the mechanism by which inference can become cheaper
while compute does not. We write it ε t ( m ) \varepsilon^{(m)}_{t} , in millions of
tokens per accelerator-hour.
The margin is the fraction by which a provider’s token price exceeds
the rental cost of the accelerator-hours that produce the tokens. It is a
markup on that cost, not a share of revenue, and it absorbs every other cost of
serving a model as well as profit. It is dimensionless and we write it
μ t ( m ) \mu^{(m)}_{t} .
Fleet utilisation is the fraction of installed accelerators earning
revenue at a given moment. It is dimensionless, lies in [ 0 , 1 ] [0,1] , and we write
it u t ( g ) u^{(g)}_{t} .
2.3 The bridge between the two prices
With these terms defined, the relationship between the price of inference
and the price of compute is an accounting identity rather than a model, since
it defines the margin:
P t ( m ) = R t ( g ) ε t ( m ) ​ ( 1 + μ t ( m ) ) . P^{(m)}_{t}\;=\;\frac{R^{(g)}_{t}}{\varepsilon^{(m)}_{t}}\,\bigl(1+\mu^{(m)}_{t}\bigr).
(1)
The units reconcile: dollars per accelerator-hour divided by millions of
tokens per accelerator-hour gives dollars per million tokens, and the margin
term is dimensionless.
Equation ( 1 ) is the reason the two markets require separate
instruments. A rise in ε t ( m ) \varepsilon^{(m)}_{t} , an improvement in throughput,
reduces P t ( m ) P^{(m)}_{t} with R t ( g ) R^{(g)}_{t} unchanged.
A capacity glut reduces R t ( g ) R^{(g)}_{t} while providers hold P t ( m ) P^{(m)}_{t} and take
the difference as margin. Hedging one exposure does not hedge the other.
2.4 Note and hedge quantities
The remaining symbols describe one specific instrument and its hedge. The instrument is a reverse convertible note : a
bond paying an enhanced coupon, whose holder is repaid in full unless a
reference price finishes below an agreed level, the strike, in which case they
absorb the shortfall. Section 9 sets out why that structure fits this
market and who would take each side; here we fix only the vocabulary.
The strike is the rental level below which the holder ceases to receive
principal in full. We write it K K , in dollars per accelerator-hour.
The coupon rate is the rate paid to the note holder over the term of the
note, written c c . For a one-year note it coincides with the annualised rate;
for any other tenor the two differ and we annualise explicitly. The
principal is the amount subscribed, written N N , in dollars.
The hedge ratio is the number of units of a hedging instrument held per
unit of exposure. We write it h t h_{t} , dropping the
subscript to h ∗ h^{*} where we mean specifically the variance-minimising ratio.
Residual variance is the variance of the hedged position that survives
the hedge. It measures the risk a hedger still carries, and we write it Σ t \Sigma_{t} , dropping the subscript where
the statement does not depend on time.
2.5 Process parameters
Where we later model R t ( g ) R^{(g)}_{t} as a mean-reverting process with jumps, the
parameters carry their conventional meanings: κ \kappa is the rate of mean
reversion, per day; θ \theta is the long-run mean level of the logarithm
of the rental rate, so that e θ e^{\theta} carries the units of dollars per
accelerator-hour; σ \sigma is the diffusive volatility, per square root of a
day; λ \lambda is the jump arrival intensity, per day; and J J denotes the jump
size, measured in log points. Where a declining trend is also present, as it is
in Section 6 , θ \theta is the reversion target rather
than the asymptotic level: the process lags a falling target and settles a
fixed distance above it. We defer the
process statement itself to Section 6 , where it is
first used.
3 The landscape: supply and demand
Two things must be true before a commodity market forms. The good must be
produced by parties whose revenue falls when its price falls, and consumed by
parties whose costs rise when its price rises. Compute satisfies both, and
increasingly so, because the two sides are committed on opposite terms: supply
is built for decades and financed with fixed obligations, while the demand
that ultimately pays for it, inference bought by the token, is uncommitted and
reprices in weeks.
3.1 Supply
Installed capacity sits in three tiers that behave differently under price
stress.
A hyperscaler is a firm operating data centres at a scale set by its
own product demand rather than by what it can let to others; Alphabet, Amazon,
Meta, Microsoft and Oracle are the conventional list. They build primarily for
their own workloads and rent the surplus. Oracle apart, which borrows heavily
to build (Section 7 ), they fund their accelerator fleets from
operating cash flow, so a fall in R t ( g ) R^{(g)}_{t} compresses a hyperscaler’s margin
without threatening the firm. An operator whose only business is letting
capacity has no such latitude, because its rate must cover debt service.
The independent operators, conventionally called neoclouds, rent capacity as
their only business. Synergy Research Group put the segment above
$25 billion in 2025, growing at 223% year on year in the fourth quarter,
and forecast it approaching $400 billion by 2031 at a compound rate near
58% ( Synergy Research Group, 2026 ) . These operators matter to us out of proportion
to their size, because they are the participants whose debt service is fixed
while their revenue floats. They are the natural buyers of downside
protection. Section 7 sets out the financing raised across the
sector.
Beneath both sits wholesale colocation: shells, power and cooling leased to
whoever installs the accelerators. This tier is financed like real estate and
transmits price stress on a slower cycle.
Which listed firms depend most on this ecosystem has been mapped from supplier
data. Sona Asset Management put the share of revenue dependent on artificial
intelligence at approximately 87% for Applied Digital, 80% for CoreWeave, 58%
for SK Hynix, 52% for NVIDIA and 46% for TSMC ( Nangle, 2026c ) , read from
a chart published without a data table and so approximate to about a
percentage point. Two cautions attach. The measure is dependence on the
ecosystem as a whole, not exposure to rental rates: SK Hynix’s runs through
memory sales and TSMC’s through the volume of chips ordered. And a revenue
share is not a price sensitivity: fixed-price contracts, prices that already
discount a downturn and leverage can all make two firms with the same
dependence respond very differently to a fall in the rental rate. The ordering
is still a better screen for hedge candidates than intuition, which favours
famous names and misses firms such as Applied Digital, and
Section 9 uses it only as a screen.
3.2 The binding constraint is power
Accelerators can be manufactured faster than they can be energised. McKinsey
projects total data-centre capacity demand rising from 82.3 GW in 2025 to
219.0 GW in 2030, a compound rate near 22% ( McKinsey & Company, 2026 ) . Delivering that requires grid
interconnection, transmission and generation on timescales set by utilities
and regulators rather than by semiconductor lead times.
The consequence for price formation is specific. When capacity is bounded by
energisation rather than by silicon, supply cannot respond to a price spike
within the horizon over which the spike occurs. That is the condition under
which spot prices become sharply and asymmetrically volatile, and it is the
reason Section 6 reaches for a jump process rather
than a diffusion.
3.3 Demand, and where it is moving
Demand divides into training, which consumes capacity in large scheduled
blocks, and inference, which consumes it continuously in proportion to end-user
activity. The mix is shifting toward the latter. On McKinsey’s
projection, inference reaches 93.3 GW by 2030 against 62.2 GW for training
(more than 40% of all data-centre demand against roughly 30%), growing
at 35% a year while training grows at 22%. The remaining 63.5 GW is
conventional computing that does not serve artificial intelligence, growing at
11% a year.
The leg of demand that is growing fastest is thus the leg with no listed
instrument. Every
exchange contract described in Section 4 settles on the
rental rate R t ( g ) R^{(g)}_{t} , and none on the token price P t ( m ) P^{(m)}_{t} , for reasons
Section 4.5 sets out.
3.4 Why the two sides do not net out
Supply is built for decades and financed with fixed obligations. The customer
contracts that support it run for a few years, and the final demand behind
those contracts, inference bought by the token, is not committed at all.
Between them sit the participants holding the mismatch: operators who have
signed for power and hardware against revenue they have not yet contracted. That mismatch is the
exposure a market in risk transfer would exist to carry.
4 What is traded, and what each contract means
We describe the instruments in order of how directly they touch the two
goods: the physical rental market, the venues and indices built on it, and the
exchange contracts that settle against those indices.
4.1 The physical market
Capacity is sold in three shapes. On-demand rental is billed by the
hour with no commitment, and it is the shape that published rate cards quote.
Committed or reserved capacity is contracted for a term, from months to
several years, at a discount to on-demand; the large agreements with frontier
laboratories sit here, and it is what lenders underwrite. Interruptible
capacity is sold at a deep discount and reclaimed when a higher-paying workload
arrives.
Only the first is transparently priced, and this is the central data problem
of the market. Committed rates are bilateral and are disclosed, if at all,
through the filings of whichever party must disclose them. In most commodity
markets the benchmark is the liquid, visible, short-dated price, and long-dated
bilateral deals are priced off it. Here the relation runs the other way: the
long-dated bilateral deals are the economics, because they are what the lender
underwrote, and the visible price is a thin residual. The prices that determine
credit quality are the least visible, and the prices that are visible
determine the smallest share of revenue. Every index and contract described
below is built on the visible part, so each measures the part of the market
that matters least to solvency.
4.2 Venues away from an exchange
One private venue and one dealer already trade compute. Compute Exchange
describes itself as an institutional marketplace in which identity-verified
counterparties trade physical accelerators, reserved cloud capacity and forward
contracts for future-dated delivery at a locked price, with quotes solicited by
auction across providers ( Compute Exchange, 2026a ) . It also offers token
forwards: a buyer commits to a volume of inference tokens on an open-weight
model at a per-token rate locked for up to six months, and draws against it
over the term. Volume is measured in standardised units that weight an
uncached input token at 1.00, a cached input token at 0.20 and an output token
at 4.21 ( Compute Exchange, 2026b ) . These are physically delivered
forward markets, one in compute and one in tokens, and they are where a
physical hedge would be executed. They are also young and privately run: the
only volumes reported are the operator’s own figures for requests, not trades,
we have not transacted on the venue, and nothing about its scale or liquidity
can be checked from outside.
A derivative on compute has also traded over the counter. In May 2026 FalconX
executed what it describes as the first over-the-counter compute forward
trade, referencing Ornn’s H100 index and settled against it, with one named
counterparty; size, tenor and terms were not disclosed ( FalconX, 2026 ) .
One trade is not a market, but it shows that the documentation, fallback and
valuation questions a first trade must answer have been answered once.
4.3 The reference indices
Derivatives settle against published indices rather than against any one
provider’s rate, and the three indices that matter here are published by small
firms whose view of the market is partial. Two of them nonetheless matter for
the exchange contracts of Section 4.4 : CME’s contracts settle on
Silicon Data’s index and ICE’s on Ornn’s.
Silicon Data publishes daily rental indices for individual accelerator models,
normalised for specification, rental term and geography across on-demand,
interruptible and reserved offers; the normalisation is described only in
words, and the data are sold by subscription ( Silicon Data Inc., 2026 ) . Ornn
builds its index only from prices actually paid under running rentals, as a
volume-weighted, trimmed mean over rolling one-hour windows, and leaves out
quotes and reserved contracts ( Ornn AI, Inc., 2026 ) . It also publishes a token
price index for each of four laboratories, weighted by transacted volume, for
which it publishes no methodology ( TechFlow, 2026 ) . A third index, from
GPU Rental Prices, is free, settles nothing and covers only posted rate cards.
It is chain-linked: each day’s change compares each listed configuration with
its own recent price, so a provider entering or leaving cannot move it, and it
stood at 111.4 on 12 November 2026 against a base of 100.0 on
5 July 2026 ( GPU Rental Prices, 2026 ) . Our own price collection
(Section 5 ) and Ornn’s public window are the
only rental series available to us without a subscription.
None of these indices is final once published. On 26 October 2026 GPU Rental
Prices restated every level since its base, replacing an arithmetic mean of
family medians, which drifted upward whenever a price moved up and back. On
that day the earlier method read 122.96 and the restated index
109.72 ( GPU Rental Prices, 2026 ) . Ornn’s index revises too: between our
captures of 23 September and 10 November 2026, 143 of the 172 daily values the
two captures share changed, by up to 5.6%. A contract settling on a published
index therefore needs a stated rule for revisions and for changes of formula.
The two constructions are open to opposite manipulations. A posted-price index
can be moved without trading, by revising a rate card on capacity the provider
barely sells, at almost no cost. A transaction index can be moved only by
trading, but in a thin market a loss-making trade large enough to move it may
be small beside a derivative position settled on it. The first needs volume
weighting and staleness filters; the second needs volume thresholds, caps on
any participant’s share and a settlement window long enough that moving it is
expensive.
4.4 The exchange contracts
Table 1 sets out what exchanges have filed, announced or
listed. The CME and ICE columns are taken from each exchange’s own contract
specification; the Nodal and AX columns rest on each venue’s description of its
own product.
Table 1: Exchange contracts on compute, as at 13 November 2026. None settles on
a token price, and none is an option.
CME
ICE
Nodal
Architect AX
Product
GPU1, GPU2
HPR, BKL
Compute futures
Perpetual future
Reference
Silicon Data
Ornn
Compute Desk
Ornn
daily indices
index
daily indices
index
Accelerators
H100, B200
H100, B200
Hopper,
H100
Blackwell
Contract unit
730 acc.-hours
Hours in month
not disclosed
not disclosed
Settlement
Monthly average
Monthly average
Financial
Daily funding
of daily index
of daily average
Listings
36 monthly
Up to 24 monthly
not disclosed
No expiry
Status
Under review
No listing date
Announced
Listed
by the CFTC
set
3 Sep 2026
(Bermuda)
CME’s contracts are the most fully specified. Each covers 730
accelerator-hours, one month of a single accelerator, and settles in cash
against Silicon Data’s daily index for non-hyperscaler on-demand capacity, with
monthly listings out to 36 months and a tick value of
$7.30 ( CME Group, 2026 ) . They were filed for the regulator’s
approval , rather than self-certified, so they cannot take effect by
default ( New York Mercantile Exchange, 2026 ) . The Commodity Futures Trading Commission
(CFTC) extended its review to 9 November 2026, citing novel or complex issues
and its open request for comment on compute
derivatives ( Commodity Futures Trading Commission, Division of Market
Oversight, 2026 ; Commodity Futures Trading Commission, 2026 ) , and a press report of
11 November, citing the Financial Times, says it has extended the review by at
least sixty days more, putting trading in early 2027 at the
earliest ( Cho, 2026 ) . ICE’s contracts, on Ornn’s index, have no
listing date while that request for comment runs, and ICE meanwhile publishes
hypothetical daily settlement prices ( ICE Futures U.S., 2026 ) . Nodal Exchange has
announced futures on Compute Desk’s indices for 2026, subject to regulatory
compliance ( Nodal Exchange and Compute Desk, 2026 ) . Architect, which acquired a United States
exchange licence, has announced futures and options on compute with an
exchange-for-physical link, through which a futures position can be swapped
for the underlying capacity, and lists nothing yet ( Architect Financial
Technologies, 2026b ) .
The one compute contract that trades on an exchange is offshore: Architect’s
Bermuda venue, AX, lists a perpetual future on Ornn’s H100 index, a
contract with no expiry that is held near the index by a periodic funding
payment instead of being rolled, and it publishes no
volume ( Architect Financial
Technologies, 2026a ) .
Both exchange specifications settle on a monthly average rather than a single
fixing, which makes these average-price futures, the futures counterpart of an
Asian option. Averaging has two consequences. It raises the cost of
manipulating the settlement roughly in proportion to the number of days
averaged. And it changes the hedge: once k k of the n n days in the month have
fixed, only n − k n-k remain uncertain, so a position held into the delivery month
loses its sensitivity to the rental rate linearly as the average accumulates.
If they list, the CME and ICE contracts could draw liquidity that none of the
venues above can, because the banks, funds and commodity firms that would trade
them already clear there. Until then, statements in this document about what
the listed market offers apply from the first day a contract trades.
4.5 The inference leg
No cash-settled contract on a token price is listed or traded, and the reason
is the good itself. A contract on a named model loses its hedgers as the model
is superseded, which now happens within months, and its successor may be
cheaper or dearer per token. A contract on a capability threshold avoids that,
but needs a benchmark whose scale is itself revised as models improve
(Section 6.3 ). Prices are also set by a few
laboratories, and the one published token index has no methodology. A design
in the literature takes the threshold route: it defines a standard token as
output from a model meeting stated benchmark thresholds, sizes a lot at one
million such tokens, and settles in cash against a volume-weighted token price
index in which no provider’s weight exceeds 30% ( AITokenFutures, ) . The
one traded alternative is the physically delivered token forward described
above.
4.6 What remains uncovered
Four exposures would have no exchange instrument even if every filed contract
traded. Accelerator models other than H100 and B200 are hedged only by proxy.
Committed, interruptible and regional capacity carry basis , the gap
between the price of the exposure a hedger holds and the price the contract
settles on, which Section 5 takes up. The token
leg has only a physical forward on open-weight models. And with no option
listed anywhere, any position with a convex payoff must be warehoused or hedged
through instruments on other underlyings, which is where
Section 9 begins.
5 Compute and inference
Section 2 defined the two goods. Here we set out the
properties that determine how they can be priced and hedged, and why an
instrument written on one does not cover exposure to the other.
5.1 Without a carry trade, the forward curve is not pinned to spot
For a storable commodity, a currency or a bond, the forward price is held near
the spot price by a carry trade: buy the good today, finance and hold it, and
deliver it later. The forward therefore equals spot grown at the cost of
financing and storage, less any yield or convenience the holder
earns ( Hull, 2015 , ch. 5) . Neither compute nor inference admits the trade,
because an accelerator-hour cannot be bought today and held until next month.
The forward curve still has a shape. It reflects the expected future rental
rate, a risk premium that clears the imbalance between hedgers and
speculators at each maturity, and speculative positioning, some of which will
be transient. What it lacks is an arbitrage that ties it to today’s price, so
calendar spreads, the price differences between delivery months, carry
information about expected supply rather than about financing costs.
The sign of the risk premium is easy to misread. Write
F 0 ​ ( T ) F_{0}(T) for the futures price for delivery at T T and E ⁡ [ R T ] E[R_{T}] for the
expected rental rate at that date. A hedger who is structurally long the good
sells forward and must pay speculators to take the other side, which pushes
the futures price below the expected future spot price,
F 0 ​ ( T ) < E ⁡ [ R T ] F_{0}(T)<E[R_{T}] . This is Keynes and Hicks’s normal backwardation , and it
gives a long futures position a positive expected return, which is the same
statement as a positive risk premium ( Hull, 2015 , sec. 5.14) . It says
nothing about whether the futures price lies above or below today’s spot rate,
which depends also on where the rate is expected to go; the terms are sometimes
used for that comparison, and it is a different one. Operators are long
capacity and want to sell it forward, so a positive premium is what hedging
pressure predicts, and the first asset-pricing treatment of compute, which
builds synthetic futures from term rental contracts, reports preliminary
evidence of one ( Bandi and Su, 2026 ) .
The premium also creates a modelling trap. A futures price is a martingale
under the risk-neutral measure, the probabilities under which every traded
asset is expected to earn the risk-free rate, and not under the real-world
measure from which historical data are drawn. A model estimated on historical
rental rates and used directly to value a forward returns the expected spot
rate and calls it the forward price, overstating the forward by the premium at
every maturity and always in the same direction. Recovering the premium needs
traded forward prices, which is one more reason the listed contracts matter.
Electricity is the closest developed analogue, sharing non-storability,
capacity-bounded supply and inelastic short-run demand, and CME places its compute contracts within its power complex.
5.2 An accelerator-hour is not one good
The rental rate R t ( g ) R^{(g)}_{t} is written as though a given accelerator model
g g defines a homogeneous good. It does not. Two H100-hours differ in
geographical region, interconnect fabric and topology, storage and host
specification, reliability guarantee, security posture, cluster scale, and
whether the capacity is interruptible, and buyers pay for each.
Our own collection of published rate cards shows the dispersion. Across
36 providers, each provider’s median H100-family rate ran from
$1.69 to $10.00 per accelerator-hour, and the median of those
provider medians was $3.22. 1 1
1
Published list prices, not
transacted prices: 5246 H100-family offers in 85 daily snapshots
between 5 July 2026 and 13 November 2026, with none held between
24 September and 8 November or for 11 November. Minimum, maximum and median are
taken over one median per provider, so a provider with many regional offers
does not set the middle.
An index must choose which of these offers it tracks, and that choice creates
basis : the gap between the price of the exposure a hedger holds and the
price the contract settles on. (The word is unrelated to “basis points”,
which we always write in full.) A contract settling on a neocloud on-demand
index does not hedge a hyperscaler’s reserved capacity, and neither hedges
interruptible capacity. Basis risk here is not a residual to be minimised
after the fact; it is chosen when the reference index is chosen.
5.3 The token is the better unit of account and the harder one to
standardise
Buyers of inference want output, not accelerator-hours, and the token price
P t ( m ) P^{(m)}_{t} is what appears in their accounts. As a unit of economic exposure
it is the right one. It is also harder to define, because a token from a
frontier model and a token from a small model are not interchangeable: a
contract must specify capability as well as quantity, and
Section 4.5 explains why no cash-settled contract yet does.
5.4 Why one hedge does not cover the other
Equation ( 1 ) connects the two prices through throughput
efficiency ε t ( m ) \varepsilon^{(m)}_{t} and margin μ t ( m ) \mu^{(m)}_{t} . Both move, and
neither is observable to a counterparty.
An improvement in throughput, whether from better kernels, speculative
decoding, quantisation, distillation or a change in the mix of models serving a
workload, reduces P t ( m ) P^{(m)}_{t} with R t ( g ) R^{(g)}_{t} unchanged. A capacity glut
reduces R t ( g ) R^{(g)}_{t} while providers hold P t ( m ) P^{(m)}_{t} and take the difference as
margin. In the first case a compute future does not move, so a seller of
inference who sold futures against a falling token price collects nothing. In
the second the future falls while the token price holds, so a buyer of
inference who bought futures to fix its costs loses on the hedge and saves
nothing on its tokens.
Figure 1 draws both cases. The left panel holds efficiency
fixed at three levels and varies the rental rate: the compute hedge moves
along the horizontal axis, while what an inference buyer actually pays moves
along the vertical one, and the two coincide only on the middle line. The
right panel reaches a lower token price three different ways. In the middle
case the rental rate does not move at all, so a compute contract registers
nothing while the token price falls; in the third the two effects compound and
the token price falls by half on a rental move of thirty per cent.
Figure 1: The bridge identity, Equation ( 1 ), with the margin term
μ t ( m ) \mu^{(m)}_{t} held fixed. Panel (a): one rental rate is consistent with many
token prices, according to what throughput efficiency ε t ( m ) \varepsilon^{(m)}_{t}
does at the same time; both axes are expressed relative to today, so the
crossing point is the present state. Panel (b): three routes to a lower token
price, only the first of which a compute contract sees in full. Percentages
are changes from today. Both panels are computed from
Equation ( 1 ) rather than drawn.
The ratio R t ( g ) / P t ( m ) R^{(g)}_{t}/P^{(m)}_{t} , which up to the margin term is throughput
efficiency itself, is thus an exposure in its own right, and no venue quotes
it.
Figure 2 shows how the identity can be read from
published data. Ornn publishes both legs, a rental index for four accelerators
and a token price index for four laboratories, though the token index is
available to us only from 23 August 2026. The window is too short to estimate any
relationship, and we use it only to show what the identity can and cannot
reveal.
Figure 2: Equation ( 1 ) on Ornn’s public indices, keyed by the date
each publisher prints. Panel (a) runs from 23 June 2026; the token
index, and therefore panels (b) and (c), from 23 August 2026. Thin dashed segments
join the last value before and the first value after the 18 days on which
no token value is held; they are drawn for legibility only and enter no
statistic. Panel (c) divides the H100 rate by each laboratory’s token price and
rebases to 100 on the mean of its first seven observations. It equals
ε t ( m ) / ( 1 + μ t ( m ) ) \varepsilon^{(m)}_{t}/(1+\mu^{(m)}_{t}) only if that laboratory’s tokens were
served on H100 capacity at the index rate, which is an assumption.
Between 23 August 2026 and 11 November 2026 the H100 rate moved +12%, while token
prices moved − - 43% for Anthropic, − - 60% for DeepSeek,
+18% for OpenAI and +65% for Google, each measured between
the means of its first and last seven observations. The ratio in panel (c) is
therefore not stable, but it cannot say why. The token index is a blend of
input, output and cached tokens across a mix of
models ( TechFlow, 2026 ) , so its level is not throughput and a move in
it can come from a list-price change, which enters μ t ( m ) \mu^{(m)}_{t} , or from a
change of mix, which moves μ t ( m ) \mu^{(m)}_{t} and the effective ε t ( m ) \varepsilon^{(m)}_{t}
together. The pairing with an accelerator matters too: with B200 in place of
H100 the Anthropic ratio changes by +174% rather than
+96%. What the figure establishes is the point of this section in
data: the two prices can move apart, and a hedge on one does not track the
other.
5.5 Utilisation is the transmission channel
Fleet utilisation u t ( g ) u^{(g)}_{t} connects the two markets to the balance sheets
financing them. An operator’s revenue is the product of its installed
capacity, its utilisation and the rental rate it achieves. Debt service is
fixed. A fall in either u t ( g ) u^{(g)}_{t} or R t ( g ) R^{(g)}_{t} therefore transmits
directly to credit quality, and the two tend to fall together, because the
same excess supply that depresses the rate also leaves accelerators idle.
This is why Section 7 belongs in a document about derivatives:
the financing written against future capacity revenue determines who needs to
hedge, in what size, and when they can no longer afford to.
6 Price formation
6.1 What moves the rental rate
Five quantities drive R t ( g ) R^{(g)}_{t} , on different timescales. Energised
capacity sets the ceiling: it moves at the pace of grid connection rather than
of manufacturing (Section 3 ), so over any horizon a
derivative trades, supply is close to fixed. Power cost sets the floor:
electricity is the largest variable input to operating an accelerator, so
wholesale power prices pass into rental rates, and a rental contract is in
part a power contract. The release cycle resets the whole curve: each
new generation raises performance per unit of power and reprices its
predecessor downward, which is why the long-run level of the rental rate
declines. The depreciation debate in the accounts of the operators of
Section 7 is the same fact seen from the balance sheet, since
the useful life assumed for an accelerator is an assumption about how fast its
rental rate decays. Utilisation converts these into realised revenue,
and contract concentration determines how abruptly it can change: an
operator whose capacity is committed to two or three counterparties does not
experience demand as a continuous variable.
6.2 What moves the token price
Equation ( 1 ) makes the token price a function of the rental
rate, throughput efficiency and margin. The rental rate transmits as above.
Throughput efficiency improves in discrete steps as serving techniques and
model architectures change, and those steps have historically been large.
Margin is set competitively and compresses when providers with idle capacity
compete for the same workload.
The important structural point is one of sign. Efficiency improvement pushes
P t ( m ) P^{(m)}_{t} down while leaving R t ( g ) R^{(g)}_{t} untouched, so the two series can
move in opposite directions for extended periods without any inconsistency.
Correlation estimated over a window containing a large efficiency step will
therefore not survive out of sample.
6.3 Price at a fixed capability
A token price quoted for a model name is not a price for a fixed amount of
capability. A laboratory’s small model of one year can outperform its large
model of the year before, so a series by model tier mixes a change in price with
a change in what the price buys. To separate them we hold capability fixed.
Epoch AI’s Capabilities Index combines scores from more than fifty benchmarks
into one scale, anchored so that Claude 3.5 Sonnet scores 130 and GPT-5 scores
150 ( Epoch AI, 2026b ) . We paired 100 of the 116 rows in our table
of Anthropic, OpenAI, Google and DeepSeek list prices with the index’s score for
the model, using the capture of 13 November 2026. 7 rows have no score,
and gated or coding-only models are set aside. For each threshold and day, the
series is the cheapest list price, blending input and output prices three to
one, among the models whose score reaches it.
Figure 3: The cheapest list price at which a given score on Epoch’s
Capabilities Index can be bought, by threshold, from four laboratories’ own
price lists. Prices blend input and output three to one. Each line starts on the
day the first model reaches its threshold, and steps when a cheaper qualifying
model or a price change replaces the minimum. The labels are the thresholds.
A score of 150, the level of GPT-5, was first available on 7 August 2025 at
$3.44 per million tokens (gpt-5). On 10 November 2026 the
cheapest model that reaches it is claude-haiku-5-5 at $0.20, and a year
earlier the cheapest was $3.44, a factor of 17 in twelve
months. The factors over the same twelve months are 2 at a score of 140
and 1 at 130.
Four limits apply. The lines are the cheapest of four laboratories’ list prices,
not of the market: models served by other providers, open-weight ones among
them, are absent, so each line is an upper bound on the cheapest price
available. List prices are posted, not paid; the realised-price series we hold is
Ornn’s token index, over the 63 days described in
Section 5 . The first price at a threshold is set by
whichever model first reaches it, so a fall measured from that price overstates
the trend, and the twelve-month factor at 150 is such a fall: a year before
10 November 2026 the cheapest model at that score was still gpt-5 itself.
Measured from 17 December 2025, when a cheaper model first reached the score
at $1.13, the factor is 5.6. And Epoch
refitted its scale in November 2026, moving the scores of existing models, those
below 125 down by 13.7 points on average ( Epoch AI, 2026a ) . We hold one
capture, taken after the refit, and the lines will be re-estimated whenever the
scale changes.
These lines are a fall in P t ( m ) P^{(m)}_{t} at fixed capability. They do not say whether
efficiency, margin or the mix of models produced it, and they are not a fall in
R t ( g ) R^{(g)}_{t} . The rental series we hold beside a token index covers 11 weeks
(Figure 2 ) and cannot be set beside a series spanning two
years, so we make no claim about how the two moved together.
Section 5 explains why a hedge on the rental rate
would not cover this fall.
6.4 Substitution toward open weights
A model has open weights when its trained parameters are published, so
anyone can run it on capacity they rent or own instead of buying output from
its developer. Substitution toward such models moves demand from the token
market to the compute market without reducing it.
During 2026 that substitution became visible in usage, though not in a price
series. Over the year the share of queries the routing service
OpenRouter sent to closed-weight models fell from around three-fifths to
roughly a quarter, and AT&T reported open models rising from 20% to 40% of
its usage, with savings of up to 80% ( Nangle, 2026a ) . The
benchmarking work behind that reporting puts the saving from routing between
local and cloud models at 60 to 80% against a batched cloud
baseline ( Saad-Falcon et al., 2026 ) .
This establishes that buyers leave closed-weight models when a cheaper option
is adequate, and that the saving is large. It does not establish that the token
price has decoupled from the rental rate. Through
Equation ( 1 ), the substitution compresses the laboratories’
margin μ t ( m ) \mu^{(m)}_{t} and changes the effective throughput
ε t ( m ) \varepsilon^{(m)}_{t} of the mix in service, both terms within the identity,
and large open models consume accelerators much as closed ones do: what moves
is who captures the margin, not necessarily how many accelerator-hours are
used. The reporting itself says the extent of the displacement “is far from
clear”, and S&P Global Ratings treats the threat as a known unknown rather
than a settled fact ( Nangle, 2026b ) ; we adopt that framing.
6.5 A specification for the rental rate
We model the logarithm of the rental rate, X t = log ⁡ R t ( g ) X_{t}=\log R^{(g)}_{t} , because the
rate is positive and proportional moves are the meaningful ones. Three features
must be represented. The rate reverts toward a level, because capacity is added
after high prices and withdrawn after low ones. That level declines as newer
accelerators arrive. And the rate makes occasional large moves that a diffusion
cannot produce at realistic volatility: a model launch that absorbs a fleet, a
generational transition, a regional power event.
How the third feature is modelled determines whether the model can be
estimated. The usual specification makes jumps arrive at random, with an
intensity to be estimated. But the large moves in this market are mostly
generational transitions: a new accelerator is announced and its predecessor
reprices downward, on dates known in advance. Assody (2026) models this
with a two-factor specification and a scheduled jump component, and reports
that the two completed transitions with public price records, the A100 across
the H100 ramp and the H100 across the Blackwell ramp, give jumps near − 0.22 -0.22
in log terms, about a fifth, against realised depreciation of the incumbent of
15 to 20% a year. Two transitions are a very small sample, and we quote the
figure as an order of magnitude. We adopt the scheduled formulation.
Time is measured in days. Let W t W_{t} be a standard Brownian motion,
τ 1 , τ 2 , … \tau_{1},\tau_{2},\ldots the announced dates of generational transitions,
J i J_{i} the displacement of the log rate at transition i i , and β \beta the daily
rate at which technological progress lowers the reversion target. With
κ \kappa , θ \theta and σ \sigma as defined in Section 2 ,
d ​ X t = κ ⁡ ( θ − β ​ t − X t ) ​ d ​ t + σ ​ d ​ W t + ∑ i J i ​ δ ​ ( t − τ i ) ​ d ​ t . \mathrm{d}X_{t}\;=\;\kappa\bigl(\theta-\beta t-X_{t}\bigr)\,\mathrm{d}t\;+\;\sigma\,\mathrm{d}W_{t}\;+\;\sum_{i}J_{i}\,\delta(t-\tau_{i})\,\mathrm{d}t.
(2)
Because the reversion target falls and the rate lags it, the process settles
a distance β / κ \beta/\kappa above θ − β ​ t \theta-\beta t rather than at θ \theta . Where a vendor
does not pre-announce, the transition dates are unknown and arrive instead as a
Poisson process of intensity λ \lambda .
Two properties of Equation ( 2 ) matter for pricing. Because
κ > 0 \kappa>0 , the variance of X T X_{T} seen from time t t approaches a finite
limit as T T grows. Implied volatility, the volatility that makes a lognormal
formula return an observed option price, has a square equal to that variance
divided by the time to maturity, so it must decline with maturity, and a
futures price far from delivery moves less than one close to it. This is the
effect Samuelson (1965) identified, familiar from energy markets. And
because no position in the futures reproduces a jump of unknown size, the
market is incomplete ( Tsay, 2010 , sec. 6.9.1) : no trading strategy in the
futures replicates an option payoff, and the premium for jump risk must be
estimated from option prices, of which there are none.
6.6 Why not geometric Brownian motion
A geometric Brownian motion has no reversion, so its variance grows in
proportion to the horizon. Here capacity responds to price, which bounds the
long-run variance. A lognormal model with one volatility applied at every
maturity would therefore overstate long-dated option values relative to
short-dated ones, and misprice calendar spreads in the same direction every
time. That does not rule out a lognormal formula at a single maturity. Without
jumps, the log rate at any one date is normally distributed under
Equation ( 2 ), so Black’s formula holds with the volatility
appropriate to that date, which is how Section 9 uses it.
6.7 Why we do not estimate it
We state the specification and do not fit it, because the data do not yet
support estimation. Equation ( 2 ) carries four parameters,
κ \kappa , θ \theta , β \beta and σ \sigma , before the jump sizes and, where the
calendar is unknown, the intensity λ \lambda . Jump sizes can be identified only
from observed transitions, and the commercial rental indices span a few years
containing a handful of them. A jump size estimated from so few events has a
confidence interval spanning most of an order of magnitude, and every option
value inherits it.
Two rental indices are published free of charge, built on the opposite
principles set out in Section 4 .
The posted-price index has 131 daily levels from 5 July 2026 and
spans several accelerator families. Ornn’s transaction index for the H100 has
143 daily levels from 23 June 2026 to 12 November 2026.
That is enough to measure the diffusive part of the process and not the
jumps, and on the diffusive part the two series disagree by an
order of magnitude. The posted-price index returns a standard deviation of
0.395% a day, which annualises to 6.3% on 252 trading
days or 7.6% on 365 calendar days, and to 5%
a year when measured over 20-day changes. The transaction index
returns 4.68% a day, which annualises to 89% on 365
calendar days, but to only 33% over 20-day changes:
the variance of its 20-day changes is 0.14 times what
independent daily moves would give, a variance ratio in the sense
of Lo and MacKinlay (1988) , so most of a day’s move reverses within
weeks, through fast mean reversion, noise in a fixing struck from thin
trading, or both. 2 2
2
Standard deviations are of log changes in the published levels; neither publisher reports a volatility. The 20-day
figures use overlapping changes and rest on only 7 non-overlapping
windows, so they are indicative. The largest single-day change of the
posted-price index is 1.79%, its publisher’s own printed figure. Its
levels are the series as restated on 26 October 2026
(Section 4 ); over the 80 levels to 22 September that we
measured before the restatement, the restated index gives 7.0% and 8.4% a year
where the earlier construction gave 14.6% and 17.6%, so the construction alone
moved the measured volatility by a factor of two. Ornn’s levels are those of
our latest capture, which differ from earlier captures of the same days
(Section 4 ).
Neither series measures what an option on a one-year rental rate needs, which
is variance over a year, and at this sample length none could. What they
establish is a range. Measured volatility runs from about 5%
to about 89% a year according to how the index is built and
the horizon over which it is measured. Posted rate cards move in steps and the
index averages across families, which damps the first figure; a transaction
fixing struck from thin trading passes its noise into daily changes, which
inflates the second. The settlement convention decides which of these a contract inherits:
a contract settling on a single daily print passes the noise to its holder,
while a monthly average of daily prices, the convention in both the CME and
the ICE specification, washes most of it out. Section 9 returns to the range, because the worked
example there assumes 60% and its coupon depends steeply on that figure.
Sampling more often would not help where it matters. Intraday data would
sharpen the estimate of the diffusive volatility σ \sigma and help to separate
continuous moves from jumps, but it cannot create generational transitions:
sampling a hundred times faster yields a hundred times the diffusive
observations and the same two launches, and the option value sits in the
discontinuous part.
We therefore carry the specification forward as a structure, not a fitted
model. A jump size or intensity calibrated to a handful of events would be
precise enough to be used and too weakly identified to be trusted.
7 Financing raised against future capacity revenue
An accelerator has almost no value apart from what it can be rented for. Its
second-hand price is set by the rental income a buyer expects to earn from it
before a newer generation arrives, so lending against accelerators is lending
against R t ( g ) R^{(g)}_{t} . The lender is repaid in full while rental income covers
the debt and bears the shortfall when it does not, with no share in any rise:
it is in the position of someone who has sold a put on the rental rate. Tens of billions of dollars of that
exposure have been written into credit agreements since mid-2024, and the only
listed instrument on the rental rate is an offshore perpetual future of
undisclosed volume (Section 4.4 ). The demand for the products of
Section 9 does not have to be created; it is already on
balance sheets.
7.1 What has been raised
Table 2 records the transactions we have been able to source. It
is a sample of representative structures, not a census. A delayed draw
term loan (DDTL) is a committed facility drawn in tranches as assets are
delivered; an asset-backed security (ABS) is a bond serviced by the cash
flows of a ring-fenced pool of assets rather than by its sponsor; a rating
suffixed “(sf)” applies to such a pool rather than to a company. Floating-rate
pricing is quoted as a spread over the secured overnight financing rate (SOFR),
the benchmark United States dollar lending rate, in basis points, each one
hundredth of a percentage point. The 13 completed transactions
total $78.9 billion, of which $51.6 billion across
12 transactions rests on the issuers’ own documents. An announced
financing plan is never added to completed transactions, and each subtotal is a
floor on its category.
Table 2: Financing raised against compute capacity and the facilities housing it. Face amounts are committed, not drawn. The source column says whether the face amount comes from the issuer’s own filing or announcement or from a press report. An announced financing plan is not a completed issue and is subtotalled separately.
Announced
Sponsor
Instrument
$bn
Pricing, rating
Collateral
Source
2024-05
CoreWeave
DDTL
7.50
SOFR+600/650;+1300bp
unspecified
issuer
2025-05
CoreWeave
unsecured notes
2.00
9.250% fixed
unsecured
issuer
2025-07
CoreWeave
DDTL
2.60
SOFR+400bp
all assets
issuer
2025-10
Meta
secured notes
27.30
6.581% fixed, A+
real estate
press
2026-02
Oracle
financing plan
50.00
IG
unsecured
issuer
2026-03
CoreWeave
DDTL
8.50
SOFR+225bp, A3
accelerators
issuer
2026-04
Switch
ABS
0.77
AAA (sf)
real estate
issuer
2026-04
Core Scientific
secured notes
3.30
7.750% fixed
unspecified
issuer
2026-06
Applied Digital
secured notes
1.59
7.000% fixed
unspecified
issuer
2026-07
Nebius
secured facility
0.78
SOFR+250bp
accelerators
issuer
2026-07
Meta
secured notes
12.50
7.534% fixed, A+
real estate
issuer
2026-08
CoreWeave
DDTL
2.60
Term SOFR+550bp, Ba2
all assets
issuer
2026-08
Nebius
convertibles
5.75
0.50%/4.50%
unsecured
issuer
2026-09
CoreWeave
convertibles
3.70
2.875% fixed
unsecured
issuer
Completed transactions
78.88
13 transactions
of which from issuers’ own documents
51.58
Announced plan, not yet issued
50.00
excluded from the above
Figure 4: The transactions of Table 2 , built from the same
records. Panel (a): face amount by transaction, coloured by what secures it;
grey marks collateral we could not establish from a primary source, which is
not the same as unsecured, and the hatched Oracle bar is an announced plan.
Panel (b): the spread over SOFR for the facilities that record one, labelled by
sponsor and by whether an agency had rated the facility. The May 2024 facility
priced off a grid keyed to the credit of the contract each draw serves; the
shaded bar spans its investment-grade tier, and its non-investment-grade tier,
at 1,300 basis points, is off the scale.
Five structures appear. Accelerator-secured term loans lend against the
hardware and the contract it serves, to a borrower that is
bankruptcy-remote (structured so the lender’s claim survives the
sponsor’s insolvency) and usually non-recourse (enforceable against the
vehicle’s assets and not the parent); CoreWeave’s successive DDTLs are the
archetype, and Nebius’s first secured facility is the same idea with the parent
as borrower ( Nebius Group N.V., 2026c ) . Corporate unsecured issuance funds
capacity from the sponsor’s own credit, as in CoreWeave’s 9.250% senior notes
due 2030, the convertible issues of Nebius and CoreWeave, and Oracle’s announced
plan to raise $45 to $50 billion in calendar 2026, split between debt and
equity ( CoreWeave, Inc., 2025c ; CoreWeave, Inc., 2026b ; Oracle Corporation, 2026 ) . Project notes
finance one facility at the entity that owns it, with the parent guaranteeing
completion rather than repayment, as in Applied Digital’s $1.59 billion issue
against a North Dakota building ( Applied Digital Corporation, 2026a ) . Property
securitisation finances buildings rather than machines: Switch’s Series 2026-1
raised $768 million against eleven data centres serving more than 550
customers, roughly 84% of trust revenue from investment-grade tenants, with a
AAA(sf) senior tranche ( Switch, Inc., 2026 ) . And off-balance-sheet joint
ventures move the largest projects off the sponsor’s accounts, as in Meta’s
Hyperion arrangement with funds managed by Blue Owl
Capital ( Meta Platforms, Inc., 2025a ) .
The accelerator rows and the property securitisation are both called secured
financing of AI infrastructure, but they are not the same risk. The
securitisation rests on real property and a diversified, mostly
investment-grade tenant base; the accelerator facilities rest on one offtaker
and one depreciating asset class.
7.2 The asset class repriced, and then split
The clearest signal in the table is how far one sponsor’s secured borrowing
repriced while its structure stayed the same: non-recourse loans to a
special-purpose vehicle, drawn as accelerators are delivered and serviced by
the contracts they run. CoreWeave’s May 2024 facility of $7.5 billion priced
off a grid, at SOFR plus 600 to 650 basis points where the contract a draw
served was investment grade and 1,300 where it was not, and was
unrated ( CoreWeave, Inc., 2024 ; CoreWeave, Inc., 2025b ) . Its July 2025 facility of
$2.6 billion priced at SOFR plus 400, unrated ( CoreWeave, Inc., 2025a ) . Its
March 2026 facility of $8.5 billion priced at SOFR plus 225, about 5.9% fixed,
rated A3 by Moody’s and A (low) by DBRS ( CoreWeave, Inc., 2026a ) , and Nebius’s
facility of July 2026 priced within 25 basis points of it. That is 175 basis
points of compression in eight months and about 400 over twenty-two, as
accelerator-backed paper went from unrated to single-A. Nothing in the
underlying, whether useful life, rental-rate volatility or offtaker
concentration, changed in anything like that proportion: the compression is a
repricing of perception, and perception reprices in both directions.
It did. An incremental $3.0 billion tranche added to the May 2024 agreement in
September 2025 priced at SOFR plus 425, wider than the facility two months
before it ( CoreWeave, Inc., 2025b ) . And in August 2026 CoreWeave’s DDTL 5.5
raised $2.6 billion at SOFR plus 550, rated Ba2 by Moody’s and BB+ by Fitch,
325 basis points wider than the March facility and below investment
grade ( CoreWeave, Inc., 2026c ) . By the issuer’s account the earlier facilities
were backed by customer contracts running to the maturity of the debt, while
this one runs about five years against contracts averaging about three
(Section 8.8 ). Sponsor and structure are the same; what differs is
whether the offtake covers the loan. An investment-grade rating on such a
facility is a statement about the offtaker, not about the hardware, and when
the contracts end before the debt the rating falls from single-A to double-B.
The compression was not market-wide either. Meta financed two campuses
through the same structure, each rated in the A category: Hyperion in October
2025 at 225 basis points over Treasuries, and El Paso in July 2026 at
287.5 ( International Financing Review, 2025 ; Meta Platforms, Inc., 2026 ) . 3 3
3
Both spreads come from
trade press; Meta’s own release states the size and structure of the El Paso
financing but not its pricing. Over a period overlapping CoreWeave’s
compression, the same sponsor’s property debt widened.
7.3 What the loan documents price, and what trades on it
The rows of Table 2 rank differently in a capital structure.
Safest is secured debt at the vehicle that owns the assets, CoreWeave’s DDTLs
and Applied Digital’s project notes; behind it comes senior unsecured debt of
the operating company, with convertible notes ranking alongside; and equity
takes the first loss. One loan document states the dependence
on the rental economy outright. The pricing grid of CoreWeave’s May 2024
facility is keyed not to the borrower’s credit but to the credit of the
contract each draw serves, and prices a non-investment-grade offtaker at
roughly double the spread ( CoreWeave, Inc., 2025b ) : the lender wrote the
offtaker’s credit into the interest rate.
The same sponsor sold secured and unsecured debt two months apart, which gives
a rough price for the collateral. Converting its 9.250% unsecured notes of May
2025 to a floating spread with the 3.65% reference rate implied by its March
2026 facility, quoted both ways, puts them near SOFR plus 560, against SOFR
plus 400 on the secured facility of July 2025: about 160 basis points for the
security interest ( CoreWeave, Inc., 2025c ; CoreWeave, Inc., 2025a ; CoreWeave, Inc., 2026a ) .
The conversion anchor is ten months later, the maturities differ, and the
unsecured notes are a claim on the parent rather than the vehicle, so the
figure is a magnitude rather than an estimate.
A desk with a view on capacity prices can express it in credit today, but the
instruments sit in the wrong names. Single-name credit default swaps, contracts
that pay out if a named issuer defaults, now exist on several of these issuers,
CoreWeave’s from late September 2025 ( International Financing Review, 2026 ) . Oracle’s is the liquid
one: in March 2026 it was the most actively traded single name among United
States corporates, at 311 trades against 138 for the next ( Clarus Financial Technology, 2026 ) ,
and protection outstanding on it runs to tens of billions of dollars against
hundreds of millions on CoreWeave ( International Financing Review, 2026 ) . No single-name contract
could be established on Nebius or Applied Digital, the two sponsors whose
exposure to the rental rate is least diluted. The standard North American
investment-grade index holds Oracle among 125 names chosen for liquidity, so
protection bought on it is mostly protection on unrelated
credit ( Intercontinental Exchange, 2026 ) . Single-name protection is thin in general, with
fewer than three per cent of reference entities averaging more than ten trades
a day over the five years to 2023 ( International Organization of Securities
Commissions, 2025 ) , and protection bought
from a counterparty exposed to the same downturn carries wrong-way risk :
the protection seller is likely to be under strain in exactly the state in
which the protection pays.
There is, however, traded volatility on these issuers, and it arrived through
convertible bonds, which are debt with a share option attached. CoreWeave’s
September 2026 issue of $3.7 billion of 2.875% notes due 2033 carried a
conversion premium of about 22.5% and capped calls costing about
$499 million, roughly 13.5% of the principal, and the release records that
dealers expected to hedge in the shares ( CoreWeave, Inc., 2026b ) . It is volatility
on the equity rather than on the rental rate, but it is the only option
position in this complex that can be put on at size, which is why
Section 9 returns to it.
We found no work relating rental rates to the credit spreads of the operators
borrowing against them; the one asset-pricing treatment of compute does not
examine credit ( Bandi and Su, 2026 ) . Both series exist, and the
variance-minimising hedge ratio of Section 9 is computable on
them today.
7.4 Circularity
Sona Asset Management catalogued 176 transactions totalling $3.6 trillion
between 202 entities over the three and a half years to August 2026, about 120
of them flagged as highly circular, with capital flowing in a loop between
counterparties connected several ways ( Nangle, 2026c ) . Amazon invested
about $50 billion in OpenAI while securing a compute commitment of about
$100 billion from it; Microsoft’s recapitalisation of OpenAI, about
$135 billion, sits beside an OpenAI commitment of about $250 billion to Azure;
and NVIDIA committed conditionally to invest up to about $100 billion in
OpenAI, which in turn committed to Oracle, Microsoft and Amazon, among the
largest buyers of NVIDIA’s chips. These are equity and purchase commitments,
not debt raised against capacity, and they stay out of Table 2 .
Circularity is not fraud, but it means no node’s credit can be assessed in
isolation, and a proxy hedge chosen from within this web is not independent of
the exposure it is meant to offset.
7.5 What the rating agencies now say
S&P Global Ratings has published downgrade thresholds for the six largest
United States hyperscalers, in adjusted debt to EBITDA: Oracle may reach 4.5
times, SpaceX 2 times, Amazon 1.5 times and the rest 1
time ( Nangle, 2026b ) . Oracle is the consequential case, because a
downgrade from BBB − - would take roughly $117 billion of its bonds out of
investment-grade indices and force index-tracking funds to sell. The agency also states why operators are natural buyers of protection: customer
contracts run three to five years against a data-centre life of twenty or
more, so the asset is financed over a horizon no customer has contracted.
We infer, as a hypothesis and not a finding, a channel from the rental rate to
forced selling: lower rental revenue compresses EBITDA, which approaches a
published threshold, a breach of which would oblige index trackers to sell.
The agency’s own framing is that thresholds are approached through rising
commitments or an earnings miss generally, not specifically through rental
rates, and a threshold is not a trigger. The channel bites on leveraged
operators, whose debt service is fixed against floating revenue, and not on
hyperscalers funding fleets from operating cash flow; Oracle appears on the
list because of its leverage, not because its rental income is unusually
exposed.
8 Demand and supply for risk transfer
The preceding sections describe a physical market and the debt raised against
it. Whether a derivatives business exists there depends on a different
question: who is structurally long or short the rental rate, in what size, over
what horizon, and with what capacity to bear it. A large physical market can
carry no hedging demand if every participant is naturally flat, and a small one
can carry a great deal if they all sit on the same side.
We establish three things. Hedging demand is a duration mismatch, concentrated
in operators whose debt runs past their disclosed contracted revenue, and at
least one single-year shortfall is provable from filings alone. The mismatch
cannot otherwise be measured from published information, because the two legs
are disclosed under different accounting standards. And in one publicly
syndicated loan, lenders finance the uncontracted tail and settle it by cash
prepayment against a private model, because the rental rate, unlike the
interest rate and the energy price beside it, has no market to hedge it in.
We do not establish demand: exposure is not willingness to pay. The evidence
covers listed operators only, while our price collection shows private
providers to be the majority by count, and no filing we read states the price
mechanism in its main contracts, so we quote no aggregate figure for the
hedging demand D D defined below.
8.1 Hedging demand is a duration mismatch, not a fleet size
An operator that has sold capacity forward at a fixed price under a
multi-year contract has hedged its price risk for the life of that contract — contractually, not
financially. Its residual exposure is capacity not under contract, and the
years by which its debt outlives its contracted revenue. Hedging demand is
therefore not proportional to installed fleet. It is
D = ∑ operators financed capacity × ( years of financing − years of contracted offtake ) + , D\;=\;\sum_{\text{operators}}\;\text{financed capacity}\;\times\;\bigl(\text{years of financing}-\text{years of contracted offtake}\bigr)^{+},
(3)
where ( ⋅ ) + (\cdot)^{+} denotes the positive part, because an operator whose
contracts outlast its debt has no exposure to measure.
Section 7 already records the agency observation that makes this
quantity large: customer contracts run three to five years against
data-centre lives of twenty or more, with the financings in between.
8.2 The two legs are disclosed under different accounting standards
Equation ( 3 ) looks computable from public filings. It is
mostly not, for a structural reason.
Debt maturity disclosure is standardised and granular: every filer publishes
five years plus a residual. Contracted revenue disclosure is not standardised
at all. Across the six operators we examined we found four different measures
in use — remaining performance obligations under the revenue standard, lessor
lease receivables under the lease standard, maximum consideration under named
contracts, and megawatts or a single transaction’s press-release value. The two
legs of the mismatch are therefore measured on different bases at different
granularities, and only one company in the set, Applied Digital, publishes a year-by-year
run-off of its contracted revenue on the same grid as its debt table.
The asymmetry shows in the tagging itself. CoreWeave reports its debt
maturities as a machine-readable ladder — the remainder of this fiscal year,
each of the next four, and everything beyond — and reports its contracted
revenue as a single undated total. One leg arrives as a schedule; the other
arrives as a number.
That also gives us a way to derive the undated bucket rather than read it off a
table. At 30 September 2026 the issuer tags total debt of $47.51 billion
against dated maturities summing to $27.86 billion, leaving
$19.64 billion with no disclosed year: 41.4% of the total,
which is the CoreWeave row of Table 4 .
The consequence is commercial, not only a matter of data: the market
cannot see its own duration mismatch , and neither can its lenders on
published information alone.
8.3 The one mismatch the filings prove
Applied Digital is the only operator in our sample whose debt schedule and contracted revenue
schedule share a fiscal-year grid, so no interpolation is
required ( Applied Digital Corporation, 2026b ) . In its fiscal year 2031, ending 31 May, scheduled debt principal of $4.19 billion exceeds contracted lease receipts of
$2.30 billion by about $1.9 billion (Table 4 , in $ thousand).
The cause is bullet maturities bunching: two note issues and a convertible fall
due in one fiscal year. Adding the $1.59 billion issued in June
2026 ( Applied Digital Corporation, 2026a ) , which also matures in 2031, widens the shortfall to
approximately $3.5 billion. The table is struck at 31 May and so omits a
fifteen-year, 210-megawatt lease of approximately $5.2 billion signed on
5 June 2026 ( Applied Digital Corporation, 2026b ) ; spread evenly over its base term, that
narrows the fiscal-2031 gap by some $0.35 billion, to approximately
$3.1 billion.
Core Scientific, a colocation lessor outside that sample, shows why a shared
grid is not enough. It reports both legs by calendar year, but its schedule of
lease receipts ends at 2030, and $3.93 billion of its $4.39 billion of notes
falls due in 2031, the first year the schedule does not date: $3.30 billion
of secured notes in May and $0.63 billion of convertible
notes ( Core Scientific, Inc., 2026 ) . Against that maturity the schedule offers only
$4.24 billion of receipts spread across every later year, before a further
$3.1 billion from twelve-year leases not yet commenced. The mismatch is dated
on the debt side and undated on the other.
8.4 The larger exposure is the part nobody dates
The provable gap is not the largest one. Across the sample, a substantial share
of debt matures in an undated residual bucket that begins after the point at
which the same company stops saying when its remaining contracted revenue will
be recognised.
Table 3: Applied Digital: scheduled debt maturities against contracted lease
receipts. The final column is the only single-year shortfall provable from
filings in our sample. Gross debt principal against gross lease receivables;
refinancing and new contracts are ignored.
FY2027
FY2028
FY2029
FY2030
FY2031
Thereafter
Debt maturing
16,591
196,648
290,798
295,689
4,194,954
312,000
Lease receipts
451,065
1,453,748
2,251,769
2,280,829
2,299,574
27,107,897
Shortfall
—
—
—
—
1,895,380
—
Table 4: Debt maturing beyond the disclosed horizon. Percentages are of each
company’s total debt principal at its most recent balance sheet date, computed
from each issuer’s own tagging as total debt less the buckets it dates. A dash
means the two cannot be put on one basis: TeraWulf’s most recent tagged
carrying amount predates its dated buckets, and we leave the row empty rather
than mix reporting dates. How far each company’s own contracted-revenue
disclosure extends is not computable from the tagging and is given in the text
below.
Residual bucket
Share of debt
IREN
$6.43bn
64%
CoreWeave
$19.64bn
41%
TeraWulf
—
—
Nebius
not disclosed
—
What the tagging cannot show is how far each company’s own disclosure of
contracted-revenue timing extends. IREN
gives none at all for its $11.4 billion lease component. CoreWeave’s runs to
seventy-eight months but in three bands, the last of which places a fifth of
its $103.7 billion backlog somewhere in months 49 to 78 ( CoreWeave, Inc., 2026d ) . TeraWulf
discloses no portfolio figure, and Nebius no annual schedule. The debt side is a schedule in every case, and the revenue side is a
year-by-year schedule in none.
The largest backlog in the sector is dated no better: Alphabet reports
$519.5 billion of remaining performance obligations at 30 June 2026,
$513.9 billion of it Google Cloud, and says only that just over half falls
within twenty-four months ( Alphabet Inc., 2026 ) .
IREN is structurally the most exposed: most of its debt has no matching revenue
timing at all: at 30 September 2026, 64.0% of $10.04 billion fell beyond the
years it dates, against a debt base that grew roughly
eightfold in one fiscal year, from $0.99 billion to $7.71
billion ( IREN Limited, 2026 ) , and by a further 30% in the following quarter.
8.5 How long contracts actually run
Contract duration varies widely by facility type. Weighted-average remaining contract terms disclosed in
rating actions run from 2.0 years for a multi-tenant retail colocation
portfolio and 2.4 years for another, through 3.9 years for a third, to
approximately 13.8 years for a single-tenant hyperscale
property. 4 4
4
Rating agency rating-action releases
( Kroll Bond Rating Agency, 2026a ; Kroll Bond Rating Agency, 2026b ; Kroll Bond Rating Agency, 2025 ; Kroll Bond Rating Agency, 2026c ) .
An industry primer gives the same spectrum from the pricing side: hyperscale
capacity at $100 to $150 per kilowatt-month on ten to fifteen year triple-net
terms, wholesale colocation at $150 to $250 on five to ten years, and retail
colocation at $200 to $400 on one to three years, with base rent
supplying 70 to 80% of hyperscale revenue and metered power passed through
separately. 5 5
5
An industry association primer ( CRE Finance Council, 2026 ) .
Two things follow. The mismatch of Equation ( 3 ) is
structurally worst at the short-tenor end, where a two-year contracted book
supports five- to seven-year debt. But the short-tenor end rents space and
power rather than accelerators, so its exposure is to data-centre rent and not
to R t ( g ) R^{(g)}_{t} . It is the same structure of risk on a different underlying, and a candidate
for a separate product.
8.6 What operators already pay for certainty
The best available evidence on the price of revenue certainty comes from an
operator disclosing its own contract economics. Nebius reports long-term
committed capacity at $20 to $25 million per megawatt of annual contract
value against $40 to $50 million per megawatt for short-term capacity, and
states that roughly 70% of one quarter’s deals carried customer prepayments
covering 50 to 60% of the associated capital expenditure, with more than $9
billion of prepayments expected across the year, in its shareholder letter
rather than its financial statements ( Nebius Group N.V., 2026a ) .
That is a steep term structure of physical capacity prices: the long-term
rate is roughly half the short-term one. The disclosure does not say which side
pays. On one reading, the operator accepts a lower rate in
exchange for revenue certainty and is already paying something of that size for
it. On the other, the buyer of immediate capacity is paying a scarcity premium
and the operator earns it by holding capacity back, spending nothing. Some of
the gap is neither, being scale, credit quality and service level rather than
term at all, and we do not decompose it.
Under the first reading a financial hedge offers an operator a different way
to buy what it already buys, and the physical discount bounds what the hedge
can charge. Under the second, the hedge has to beat simply withholding
capacity. The prepayment figure makes a further point: a prepaid forward on
capacity would not have to be introduced to this market, since it is already
among its main financing forms.
8.7 Take-or-pay fixes volume, not price
Operators rarely say whether the price in a customer contract is fixed for the
term, subject to escalators, or reset against an index. We read the most recent
annual or quarterly filing of four listed operators for the answer. None gives it for
its main contracted book.
Applied Digital reports approximately 1,410 megawatts of contracted critical
IT load across five campuses and approximately $36.2 billion of total
contracted revenue over initial fifteen-year base lease terms, every lease held
directly with CoreWeave or an investment-grade hyperscaler, each structured on
a take-or-pay basis and non-cancellable, so that a termination for convenience
requires payment of the full remaining contractual value ( Applied Digital Corporation, 2026b ) .
Its revenue policy states a fixed rate only for two smaller lines, co-hosting
and the managed GPU cloud of its consolidated affiliate ChronoScale. For the
leases that make up the contracted book it states no price mechanism.
CoreWeave uses the same term, likewise without the price. It sells capacity “through
committed contracts, which are take-or-pay, or on-demand, which are
pay-as-you-go”, and committed contracts supplied 98% of its revenue in the
second quarter of both 2025 and 2026 ( CoreWeave, Inc., 2026d ) . The filing does not
say how the rate in those contracts is set. IREN does not use the term at all:
its reserved contracts “generally specify” capacity, service levels, pricing,
term and prepayments, and again the mechanism is not
stated ( IREN Limited, 2026 ) . TeraWulf, outside the four, states leases of ten
to twenty-five years with contractual escalators but gives no
rate ( TeraWulf Inc., 2026 ) . The smallest operator we read, Axe
Compute, describes “take-or-pay provisions intended to provide income
visibility” and is the only one to schedule its remaining performance
obligations year by year, $60.8 million of them, again with no price
mechanism stated ( Axe Compute Inc., 2026 ) .
Nebius discloses the one arrangement in the sample that transfers utilisation
rather than price. Under an agreement of 13 March 2026, Meta took dedicated GPU clusters, with associated
storage and connectivity, for five years at a total contract value of $12 billion, and under a
further order undertook that where capacity in certain clusters “is not sold
by Nebius to other customers, Meta is obligated to purchase such unsold
capacity” for the remainder of five years from its deployment, a potential
contract value of up to $15 billion ( Nebius Group N.V., 2026b ) . Meta has in effect
written Nebius a five-year put on the capacity it cannot sell, at a price the
filing does not state. It is the only bilateral hedge in this market we can
document from a statement of record, and it hedges quantity, not the rate.
Take-or-pay is therefore general but not universal, and where it appears it
contracts away volume risk rather than price risk. If a book is also fixed-price, neither party holds a residual rate exposure
within the term, the exposure sits at renewal, and
Equation ( 3 ) measures all of it. If prices reset within
the term, exposure sits inside the contracts as well and the equation is a
lower bound. No filing we read says whether any book is, and the
silence is probably structural. Meta’s subsequent-event note on the Hyperion joint
venture states the initial lease term, the renewal ceiling, the commitment
amount and a sixteen-year residual value guarantee with its opening threshold,
and says nothing about escalation or indexation ( Meta Platforms, Inc., 2025b ) .
A filer that discloses this much about its largest such arrangement does not
omit a pricing mechanism by oversight; the mechanism is not a required
disclosure. A figure of 3% circulates in secondary
commentary and is attributed to that filing. It does not appear in it, and we
do not use it.
8.8 The one renewal risk with a price
One financing now prices the positive part in
Equation ( 3 ) directly. On 7 August 2026 a CoreWeave
subsidiary entered a $2.6 billion delayed-draw term loan maturing on
1 September 2031, at Term SOFR plus 5.50%, guaranteed by the parent and
secured on the borrower’s assets ( CoreWeave, Inc., 2026c ) . The issuer’s
announcement states what distinguishes it: earlier facilities of this kind were
backed by customer contracts running to the maturity of the debt, whereas this
one runs approximately five years against customer contracts averaging
approximately three, and in financing the difference the lenders show “a
willingness to underwrite renewal risk”. The tenor comparison comes from the
accompanying press release; the loan terms come from the credit agreement. On the issuer’s own averages, some two of the
facility’s five years are financed capacity with no contracted offtake behind
it, and a facility arranged by JPMorgan and MUFG finances that tail at
550 basis points over the reference rate for the loan as a whole.
The credit agreement shows how the lenders protect themselves against the tail,
and the protection is not a hedge. If a customer contract expires or terminates and is not renewed or
replaced, by a deadline itself redacted, with a contract that keeps a projected
debt service coverage ratio of at least 1.35 and a ratio of projected contract
value to outstanding loans of at least 2.40, the borrower must prepay the loan
within five business days by whatever amount restores both. A replacement counts only
if it runs at least six months and is on terms “not materially worse, taken as
a whole” than the contract it replaces. For uncontracted periods the projected
ratio is the borrower’s good-faith determination on assumptions “reasonably
consistent with the Base Case Model”, a model delivered to the agent and lenders at closing and not filed. Renewal risk is thus settled in cash against a forward
rental rate that no market quotes and only the parties see.
The agreement handles the facility’s other price exposures differently. The
borrower must hold interest-rate hedges on at least 95% of projected principal
within forty-five days of the end of the drawing period, and it may hedge “the price of energy or capacity” with its lenders or
other suitably rated counterparties, secured on the same collateral. No
provision addresses the rental rate expressly, although that permission does
not exclude one. The agreement defines a “Weighted Average Hourly GPU Rate”
but redacts the definition, and the term appears nowhere else in the filed text. It
also redacts the “Total Projected Contract Value” on which the 2.40 test
rests, and the counterparties to all five initial customer contracts. IREN’s
filing shows the same pattern, with some $1.5 billion of pay-fixed
interest-rate swaps to October 2031 designated as cash-flow hedges and no
instrument on the rental rate ( IREN Limited, 2026 ) . The legs a market exists to hedge are hedged; the one
without a market is handed back to the borrower as a prepayment obligation.
The issuer adds one datum in passing: shorter customer contracts “often
command higher prices”, which agrees in sign with the Nebius term structure
above without settling which side pays for it.
8.9 What becomes observable once contracts trade
One measurement arrives on its own. Positions in a listed futures contract are
reported to the regulator above a threshold, and aggregated weekly into a public
report splitting open interest between commercial hedgers and other categories.
The default reportable level for a commodity without a market-specific level is
25 contracts ( United States Commodity Futures Trading
Commission, 2026a ) , and the report is published weekly on the third
business day after the Tuesday it describes ( United States Commodity Futures Trading
Commission, 2026b ) .
That is a direct observation of exactly what this section has had to infer from
filings: who is hedging, on which side, in what size. It will be thin at first
and will not qualify for publication until enough reportable traders exist. It is nonetheless the most valuable series the market will produce, and it
should be captured from the first week of trading, because early weeks cannot
be recovered later.
9 A note that sells protection on the rental rate
Section 7 showed that a large exposure to the rental rate sits in
credit agreements, held by operators who cannot lay it off, and
Section 8.8 showed one such agreement settling that exposure by cash
prepayment rather than by a hedge. Section 4 showed that,
once the filed contracts trade, the listed market will offer a linear hedge on
two accelerator models and no option. This section sets out an instrument
through which an operator could buy the protection it lacks, and what it would
cost.
9.1 The instrument
A reverse convertible note pays an enhanced coupon and returns principal in
full unless the reference price finishes below a strike, in which case the
holder absorbs the shortfall. It is a bond plus a plain vanilla put sold by
the holder, not an exotic option ( de Weert, 2008 , ch. 15) .
Write r r for the continuously compounded risk-free rate, T T for the term of
the note in years, and F 0 ​ ( T ) F_{0}(T) for the forward rental rate for settlement at
T T . Principal N N , coupon rate c c and strike K K are as defined in
Section 2 . Throughout this section a single accelerator model
is understood, so we write R T R_{T} for R T ( g ) R^{(g)}_{T} and F 0 ​ ( T ) F_{0}(T) for
F 0 ( g ) ​ ( T ) F^{(g)}_{0}(T) . The holder’s redemption amount is
N ​ min ⁡ ( 1 , R T K ) = N − N K ​ max ⁡ ( K − R T , 0 ) . N\min\!\left(1,\frac{R_{T}}{K}\right)\;=\;N\;-\;\frac{N}{K}\,\max\!\left(K-R_{T},\,0\right).
(4)
The right-hand side is the identity that matters: the note is a zero-coupon
bond of face N N , less N / K N/K European puts struck at K K , plus the coupon. The
put notional is the principal divided by the strike, so that exercise exactly
offsets the bond ( de Weert, 2008 , sec. 15.1) . The holder is short the puts
and the issuer is long them. We let R T R_{T} be, like the settlement of the listed
futures, the average of the daily index over the note’s final month, so that
those futures hedge it without a difference in fixing. Averaging over the last
month of a one-year term lowers the effective volatility by about three per
cent of itself, which we ignore, so the valuation below slightly overstates the
put.
Let p ⁡ ( K , T ) p(K,T) be the value today of one such put. Issuing the note at
par , 100 per cent of its principal, requires
N = N ​ e − r ​ T + c ​ N ​ A ​ ( T ) − N K ​ p ​ ( K , T ) , N\;=\;Ne^{-rT}\;+\;c\,N\,A(T)\;-\;\frac{N}{K}\,p(K,T),
(5)
where A ⁡ ( T ) A(T) discounts the coupon stream and equals e − r ​ T e^{-rT} for a single
terminal coupon. Solving for c c separates the coupon into two parts:
c = 1 − e − r ​ T A ⁡ ( T ) ⏟ time value of money + p ⁡ ( K , T ) K ​ A ​ ( T ) ⏟ put premium earned . c\;=\;\underbrace{\frac{1-e^{-rT}}{A(T)}}_{\text{time value of money}}\;+\;\underbrace{\frac{p(K,T)}{K\,A(T)}}_{\text{put premium earned}}.
(6)
The coupon above the risk-free rate is not a reward for holding the note; it is
the price the issuer pays for the protection the holder has sold. It rises with
the rate of interest and with the put premium, and so with volatility and with
a strike closer to spot ( de Weert, 2008 , sec. 15.3) . No configuration makes
the enhancement free.
9.2 A worked example
Take N = $ 1,000,000 N=\$1{,}000{,}000 , a one-year term, spot and one-year forward rental
rates both at a round $3.20 per accelerator-hour, close to $3.22, the
median of the per-provider H100-family medians in our collection, a strike at
80% of spot so that K = $ 2.56 K=\$2.56 , a risk-free rate of 4%, and a volatility of
60% a year. We value the put with Black’s model for an option on a
forward ( Hull, 2015 , sec. 18.8) , which assumes the rate is lognormal at
expiry. The volatility it takes is the one-year figure, the annualised standard
deviation of the log rate a year ahead, which under the mean reversion of
Section 6 is lower than a daily volatility scaled up.
The put is worth $0.388156 per accelerator-hour. The note sells
N / K = 390,625 N/K=390{,}625 accelerator-hours of put notional , the quantity the
option is written over, so the option leg is worth $151,623. The fair coupon
is 19.86% a year, of which 4.08 points are the time value of money and
15.78 points the put premium. As volatility approaches zero the put
becomes worthless and the coupon falls to 4.081%, the one-year simple-interest
equivalent of a 4% continuously compounded rate. Put–call parity on the
forward holds to rounding, and a Monte Carlo evaluation of
Equation ( 4 ) reproduces the decomposition within its sampling
error.
A coupon near 20% is the fair price of selling a one-year put twenty per cent
out of the money on an underlying with 60% volatility. Below the strike the
holder loses $390,625 for every dollar the rate falls further, or 3.9% of
principal for each ten cents.
The volatility is assumed, and it is the largest judgement in the example.
Section 6 measured the two rental indices. At the
posted-price index’s 7.6% a year the note pays
4.1%, of which 0.0038 points are put premium: a
strike twenty per cent below spot is several standard deviations away, and the
enhancement all but vanishes. At the transaction index’s
33% a year over 20-day changes the coupon is
9.6%, with 5.53 points of premium, and
at its daily 89% it is 31.5%, with
27.44 points. The measured range spans the product’s economics from
end to end. Two further considerations bear on where the right figure lies,
though neither says how far: an option is priced on implied volatility, which
in developed commodity markets stands above realised volatility, and the note
pays on the rate a year out, a horizon longer than either series.
Figure 5: The worked example, moved off its base case. All four panels use the
same forward rate, term and risk-free rate as the text, so the base case,
strike at 80% of spot and volatility 60%, appears in each. Panel (a): the fair
coupon of Equation ( 6 ) against the strike, for three
volatilities. Panel (b): the same coupon against volatility, for three strikes;
as volatility vanishes the coupon falls to its time-value term, the horizontal
line. Panel (c): the redemption of Equation ( 4 ) plus the
coupon, against owning the exposure outright; upside stops at par plus the
coupon and downside does not stop. Panel (d): futures a dealer that has issued
the notes must buy to offset the rate exposure of a $1 million issue, against
the forward rate.
Figure 5 moves each input separately. The coupon is close to
linear in the strike over the range a counterparty would ask for, so a
negotiation over the protection level is close to a negotiation over price. It
is not linear in volatility: the curve is flat near zero and then steepens, so
a modest error in the volatility assumption is a large error in the coupon.
9.3 Who takes each side
The issuer is long the put, which is what the operators of
Section 7 need. An operator with fixed debt service against
floating rental income becomes insolvent at some rental level; a put struck
near that level converts that exposure into a known premium. The natural
issuers are therefore the leveraged operators and the vehicles financing them,
a narrower and weaker population than “sellers of compute” suggests. The
frontier laboratories are net buyers of compute and sit on the holders’ side.
The holder is short the put and earns the coupon. This class of product has a
long record of being mis-described to buyers ( Financial Industry Regulatory Authority, 2010 ) , so the risk
must be stated exactly: at R T = 0 R_{T}=0 the holder receives nothing, so the
maximum loss is the whole principal, while the gain is capped at par plus the
coupon. What the note offers against owning the exposure outright is that the
first twenty per cent of decline costs nothing and that the compensation is
contractual.
9.4 Collateral
A reverse convertible is ordinarily an unsecured claim on its issuer, and that
will not do here, though not because of wrong-way risk. Under
Equation ( 4 ) the issuer’s obligation falls as the
rental rate falls; it owes par only when its own business is healthy. What
remains is ordinary credit risk on a leveraged counterparty, and it is large:
the holder has N ⁡ ( 1 + c ) N(1+c) at risk, about $1.199 million on $1 million in the
worked example. Collateral covering only the shortfall below the strike would
not address it, because that is the amount the issuer does not owe. The
note therefore needs collateral covering par plus coupon, held in an asset
uncorrelated with the rental rate, in a vehicle bankruptcy-remote from the
operator, for the life of the note. That cuts against the client base: an
operator whose capital is committed to hardware and debt service may have none
to post. Whether a third party can supply the collateral, and at what cost, is
open.
9.5 What can be hedged on an exchange
An operator may issue the note itself, or a dealer may stand between the two
sides: the dealer issues notes to holders, which leaves it long the puts, and
sells the same protection to operators, which leaves it short. What it has not
matched it must hedge. A dealer that has issued the worked example’s notes and
not yet sold the protection on is long 390,625 accelerator-hours of put
notional.
The put’s delta , the change in its value for a one-dollar change in the
forward rate, is − 0.2410 -0.2410 , so the dealer’s position is short 94,136
accelerator-hours of forward: it loses as the rate rises, and it flattens by
buying futures. At 730 accelerator-hours per CME contract that is 129
contracts, against 535 for the full notional. Panel (d) of
Figure 5 shows the hedge growing as the rate falls towards the
strike.
Tenor is the first mismatch. The largest contracted books run take-or-pay for
up to fifteen years (Section 8.7 ); if their prices are fixed,
the residual exposure sits at renewal. CME’s specification runs monthly out to thirty-six
months. CoreWeave’s DDTL 5.5 finances about two years beyond contracts
averaging three (Section 8.8 ), so its renewal tail begins about where
the listed curve ends; Applied Digital’s fifteen-year terms place its renewals
a decade beyond it. The note can be written to either horizon; the futures
curve cannot.
The rest cannot be hedged on an exchange. No option on any compute index is
listed, so the gamma and vega of the puts, their sensitivities to
moves in the rate and in volatility, must be carried or crossed against other
underlyings. A jump through the strike between rebalancing dates cannot be
replicated by any delta hedge in a monthly-settled future, and for whoever is
short the puts, the holder or a dealer that has sold protection to an
operator, it is the dominant risk. Accelerator models other than H100 and B200
are hedged only by proxy.
9.6 Credit as the other hedge
Whoever is short the puts, the holder or a dealer that has sold protection to
an operator, loses when the rental rate falls. The operators whose solvency the
rental rate governs are the issuers that credit default swaps reference, so a
fall large enough to take the note through its strike should widen their
spreads, and protection on them is a candidate hedge. Let H H denote a candidate hedge
instrument, Δ ​ R \Delta R and Δ ​ H \Delta H the changes in the rental rate and in H H
over the same interval, and ρ \rho their correlation. The variance-minimising
hedge ratio is
h ∗ = Cov ⁡ ( Δ ​ R , Δ ​ H ) Var ⁡ ( Δ ​ H ) , h^{*}\;=\;\frac{\operatorname{Cov}(\Delta R,\Delta H)}{\operatorname{Var}(\Delta H)},
(7)
and the variance that survives it is
Σ = Var ⁡ ( Δ ​ R ) ​ ( 1 − ρ 2 ) \Sigma\;=\;\operatorname{Var}(\Delta R)\,\bigl(1-\rho^{2}\bigr)
(8)
( Hull, 2015 , sec. 3.4) . Equation ( 7 ) has never been
evaluated with a credit instrument as H H , because nobody has measured the
relationship (Section 7 ). Until somebody does, a credit hedge is
a position on a believed relationship and should be sized as one. The ordering
by revenue dependence on the artificial intelligence ecosystem in
Section 3 is a prior over which names to test, not an
estimate of h ∗ h^{*} .
Three features of the available instruments are already clear. The liquidity
sits in the wrong name: Oracle has the only deep single-name market, and
protection on Oracle hedges the financing cycle rather than the rental rate.
The most exposed names, Nebius and Applied Digital, have no single-name
contract that we could establish. And a concentrated exposure is a small share
of a broad credit index, so Equation ( 7 ) returns a small
ratio against the index and Equation ( 8 ) leaves nearly all the
variance.
One instrument is relevant without any correlation assumption. Being short
puts is being short volatility, and the convertible notes these issuers have sold carry
traded volatility on their equity, hedged by dealers who say so in the offering
documents. It is a different underlying with every basis problem described
above, but it is the only place in this market where an option position can be
put on at size.
9.7 What we cannot yet price
No series yet measures the volatility the note needs. The posted-price index
spans accelerator families, and the transaction index for a single accelerator
runs 143 days, enough to show that its daily moves largely reverse but
not to measure variance over a year. A volatility would not be enough in any
case: with the scheduled jumps of Equation ( 2 ) the market is
incomplete ( Tsay, 2010 , sec. 6.9.1) , and the premium for jump risk cannot be
derived from the underlying. It is ordinarily recovered from listed option
prices, and there are none. Until options list, any price struck on this note
embeds a judgement about jump risk that can be stated but not calibrated. The
residual variance of Equation ( 8 ), by contrast, is measurable
as soon as a rental series of sufficient length exists, and it bounds how much
of the note a dealer can carry before any option model is chosen.
10 Conclusion
Compute and inference are priced separately, and the evidence assembled here
says they must be hedged separately. Every cash-settled contract filed,
announced or listed settles on a rental rate, while an inference buyer’s
exposure runs through a token price that moves with throughput, margin and the
mix of models as well as with that rate; at the measured capability of GPT-5
it fell by a factor of 17 in a year. The rental rate the contracts
settle on is itself the visible residual of a market whose economics sit in
undisclosed multi-year contracts.
On the supply side, the exposure that needs hedging already sits in credit
agreements, in the years by which operators’ debt outlives their contracted
revenue. Disclosures do not allow that quantity to be measured, and the one
financing that prices it settles the risk by prepayment against a private model
rather than by a hedge. A reverse convertible note would let the operators
holding that exposure buy protection, at a coupon set by a volatility no public
series yet measures.
Four measurements would change what can be said, and each becomes possible as
the market matures. The variance of the rental rate over a year, on a
single-accelerator index and under the settlement convention of a listed
contract, sets the price of every option in Section 9 . The
price mechanism inside operators’ committed contracts decides whether their
residual exposure sits within the contract or at renewal. The relationship
between rental rates and the credit spreads of the operators borrowing against
them is computable from published series and has not been measured. And the
number of tokens a task consumes, which no public source reports, decides
whether a falling price per token is a falling cost of work. Once a listed
contract reaches reportable size, the regulator’s weekly positioning report
will add the first direct observation of who hedges, and on which side.
References
[1]
AITokenFutures.
AI token futures market: Commoditization of compute and derivatives
contract design.
https://arxiv.org/abs/2603.21690 , 2026.
arXiv preprint.
Alphabet Inc. [2026]
Alphabet Inc.
Quarterly Report on Form 10-Q for the quarter ended 30 June 2026,
2026.
URL
https://www.sec.gov/Archives/edgar/data/1652044/000165204426000071/goog-20260630.htm .
Filed with the US Securities and Exchange Commission, 23 July 2026.
Applied Digital Corporation [2026a]
Applied Digital Corporation.
Current Report on Form 8-K: $1.59 Billion 7.000% Senior Secured
Notes due 2031 issued by APLD ComputeCo 3 LLC, 2026a.
URL
https://www.sec.gov/Archives/edgar/data/1144879/000149315226028899/form8-k.htm .
Filed with the US Securities and Exchange Commission, 16 June 2026.
Applied Digital Corporation [2026b]
Applied Digital Corporation.
Annual Report on Form 10-K for the fiscal year ended 31 May 2026,
2026b.
URL
https://www.sec.gov/Archives/edgar/data/1144879/000114487926000048/apld-20260531.htm .
Filed with the US Securities and Exchange Commission.
Architect Financial
Technologies [2026a]
Architect Financial Technologies.
AX perpetual futures exchange.
https://architect.co/ax/ , 2026a.
Product page, accessed 13 November 2026.
Architect Financial
Technologies [2026b]
Architect Financial Technologies.
Architect financial technologies to launch u.s. futures exchange for
compute and ai commodities following dcm acquisition.
https://www.prnewswire.com/news-releases/architect-financial-technologies-to-launch-us-futures-exchange-for-compute-and-ai-commodities-following-dcm-acquisition-302784564.html ,
May 2026b.
Accessed 18 September 2026.
Assody [2026]
Amine Assody.
Pricing compute futures: Forward curve and volatility for a
non-storable, depreciating commodity.
SSRN working paper 6926798, June 2026.
https://papers.ssrn.com/sol3/papers.cfm?abstract_id=6926798 .
Axe Compute Inc. [2026]
Axe Compute Inc.
Quarterly Report on Form 10-Q for the quarter ended 30 June 2026,
2026.
URL
https://www.sec.gov/Archives/edgar/data/1446159/000117184326005556/agpu20260630_10q.htm .
Filed with the US Securities and Exchange Commission, 14 August 2026.
Bandi and Su [2026]
Federico M. Bandi and Yinan Su.
(Early) AI Compute Asset Pricing, 2026.
URL https://arxiv.org/abs/2607.12156 .
arXiv preprint arXiv:2607.12156, first version 13 July 2026.
Cho [2026]
Yang-joon Cho.
U.S. regulator slows Wall Street push for GPU futures.
https://en.sedaily.com/world/2026/11/11/us-regulator-slows-wall-street-push-for-gpu-futures ,
2026.
Seoul Economic Daily, 11 November 2026, reporting the Financial
Times.
Clarus Financial Technology [2026]
Clarus Financial Technology.
Volumes and Most Active Names in Credit Derivatives, March 2026,
2026.
URL
https://www.clarusft.com/volumes-and-most-active-names-in-credit-derivatives-march-2026/ .
Compiled from security-based swap data repository reporting to the US
Securities and Exchange Commission.
CME Group [2026]
CME Group.
Compute futures: Contract specifications.
https://www.cmegroup.com/markets/energy/power/compute-futures.html ,
2026.
Accessed 18 September 2026.
Commodity Futures Trading Commission [2026]
Commodity Futures Trading Commission.
Request for comment on the listing of compute derivatives contracts.
https://www.federalregister.gov/documents/2026/08/21/2026-17163/request-for-comment-on-the-listing-of-compute-derivatives-contracts ,
2026.
91 FR, 21 August 2026.
Commodity Futures Trading Commission, Division of Market
Oversight [2026]
Commodity Futures Trading Commission, Division of Market Oversight.
Extension of initial review period of NYMEX submission no. 26-370
and submission no. 26-370s for an additional 45-days.
https://www.cftc.gov/filings/documents/2026/orgdcmnymexcompcontr260921.pdf ,
2026.
Letter to CME Group, 21 September 2026.
Compute Exchange [2026a]
Compute Exchange.
One platform. every GPU market.
https://compute.exchange/ , 2026a.
Accessed 13 November 2026.
Compute Exchange [2026b]
Compute Exchange.
Token forwards.
https://compute.exchange/gpu-token-forwards ,
2026b.
Product page, accessed 13 November 2026.
Core Scientific, Inc. [2026]
Core Scientific, Inc.
Quarterly Report on Form 10-Q for the quarter ended 30 June 2026,
2026.
URL
https://www.sec.gov/Archives/edgar/data/1839341/000183934126000014/core-20260630.htm .
Filed with the US Securities and Exchange Commission, 28 July 2026.
CoreWeave, Inc. [2024]
CoreWeave, Inc.
CoreWeave Secures $7.5 Billion Debt Financing Facility led by
Blackstone and Magnetar, 2024.
URL
https://investors.coreweave.com/news/news-details/2024/CoreWeave-Secures-7-5-Billion-Debt-Financing-Facility-led-by-Blackstone-and-Magnetar/default.aspx .
Issuer investor-relations announcement, 17 May 2024.
CoreWeave, Inc. [2025a]
CoreWeave, Inc.
Coreweave closes $2.6 billion secured debt financing facility.
https://investors.coreweave.com/news/news-details/2025/CoreWeave-Closes-2-6-Billion-Secured-Debt-Financing-Facility-Strengthening-Market-Position-as-AI-Cloud-Leader/default.aspx ,
July 2025a.
CoreWeave, Inc. [2025b]
CoreWeave, Inc.
Current Report on Form 8-K and Exhibit 10.1, Fifth Amendment to
Credit Agreement dated 16 May 2024, 2025b.
URL
https://www.sec.gov/Archives/edgar/data/1769628/000119312525227562/d910811d8k.htm .
Filed with the US Securities and Exchange Commission, 2 October 2025.
CoreWeave, Inc. [2025c]
CoreWeave, Inc.
CoreWeave Announces Upsize and Pricing of $2,000 Million of Senior
Notes due 2030, 2025c.
URL
https://investors.coreweave.com/news/news-details/2025/CoreWeave-Announces-Upsize-and-Pricing-of-2000-million-of-Senior-Notes/default.aspx .
Issuer investor-relations announcement, 21 May 2025.
CoreWeave, Inc. [2026a]
CoreWeave, Inc.
Coreweave closes landmark $8.5 billion financing facility.
https://investors.coreweave.com/news/news-details/2026/CoreWeave-Closes-Landmark-8-5-Billion-Financing-Facility-Achieving-First-Investment-Grade-Rated-GPU-backed-Financing/default.aspx ,
2026a.
Accessed 18 September 2026.
CoreWeave, Inc. [2026b]
CoreWeave, Inc.
CoreWeave Prices Upsized $3.7 Billion Convertible Senior Notes
Offering due 2033, 2026b.
URL
https://investors.coreweave.com/news/news-details/2026/CoreWeave-Prices-Upsized-3-7-Billion-Convertible-Senior-Notes-Offering/default.aspx .
Issuer investor-relations announcement, 18 September 2026.
CoreWeave, Inc. [2026c]
CoreWeave, Inc.
Current Report on Form 8-K, with Exhibit 10.1 (Credit Agreement
dated 7 August 2026) and Exhibit 99.1, 2026c.
URL
https://www.sec.gov/Archives/edgar/data/1769628/000176962826000357/ .
Filed with the US Securities and Exchange Commission, 10 August 2026.
CoreWeave, Inc. [2026d]
CoreWeave, Inc.
Quarterly Report on Form 10-Q for the quarter ended 30 June 2026,
2026d.
URL
https://www.sec.gov/Archives/edgar/data/1769628/000176962826000366/crwv-20260630.htm .
Filed with the US Securities and Exchange Commission, 12 August 2026.
CRE Finance Council [2026]
CRE Finance Council.
Data Center e-Primer, 2026.
URL
https://www.crefc.org/common/Uploaded%20files/Learn/DataCenters-eprimer-2026.02.25.pdf .
Industry association primer, February 2026.
de Weert [2008]
Frans de Weert.
Exotic Options Trading .
Wiley, Chichester, 2008.
Epoch AI [2026a]
Epoch AI.
Updating the ECI methodology to use a Bayesian model.
https://epoch.ai/publications/eci-bayesian-methodology ,
2026a.
Accessed 10 November 2026.
Epoch AI [2026b]
Epoch AI.
Epoch capabilities index.
https://epoch.ai/benchmarks/eci , 2026b.
Scores from https://epoch.ai/data/eci_scores.csv , licensed CC
BY 4.0, captured 10 November 2026.
FalconX [2026]
FalconX.
FalconX executes first OTC compute forward trade.
https://www.falconx.io/newsroom/falconx-executes-first-otc-compute-forward-trade ,
May 2026.
Financial Industry Regulatory Authority [2010]
Financial Industry Regulatory Authority.
Regulatory notice 10-09: Reverse convertibles.
https://www.finra.org/rules-guidance/notices/10-09 , 2010.
GPU Rental Prices [2026]
GPU Rental Prices.
GPU rental price index.
https://gpurentalprices.com/data , 2026.
Accessed 9 November 2026; methodology and revisions at
https://gpurentalprices.com/methodology . Index levels and daily
snapshot licensed CC BY 4.0; the full historical ledger is licensed
separately.
Hull [2015]
John C. Hull.
Options, Futures, and Other Derivatives .
Pearson, Boston, ninth edition, 2015.
ICE Futures U.S. [2026]
ICE Futures U.S.
New compute index reference data to be made available on monday,
october 5, 2026.
https://www.ice.com/publicdocs/futures_us/exchange_notices/ICE_Futures_US_Exchange_Notice_ORNN_Compute_4Q2026_20260929.pdf ,
2026.
Exchange notice, 29 September 2026, with contract specifications.
Intercontinental Exchange [2026]
Intercontinental Exchange.
Markit CDX North American Investment Grade Index, 2026.
URL https://www.ice.com/products/28555645/Markit-CDXNAIG .
Index product documentation.
International Financing Review [2025]
International Financing Review.
Financing Package: Blue Owl Capital/Beignet Investor’s US$27.3bn
23.6-year bond, 2025.
URL
https://www.ifre.com/ifr-awards/2327933/financing-package-blue-owl-capitalbeignet-investors-us27.3bn-23.6-year-bond .
Trade publication report. Priced 16 October 2025 at Treasuries plus
225 basis points.
International Financing Review [2026]
International Financing Review.
Taking a position: AI debt frenzy gives birth to new CDS markets,
2026.
URL
https://www.ifre.com/people-and-markets/2351500/taking-a-position-ai-debt-frenzy-gives-birth-to-new-cds-markets .
Trade publication report.
International Organization of Securities
Commissions [2025]
International Organization of Securities Commissions.
Report on Liquidity in Credit Default Swap Markets, 2025.
URL https://www.iosco.org/library/pubdocs/pdf/IOSCOPD806.pdf .
IOSCO report FR/16/25, November 2025.
IREN Limited [2026]
IREN Limited.
Annual Report on Form 10-K for the fiscal year ended 30 June 2026,
2026.
URL
https://www.sec.gov/Archives/edgar/data/1878848/000187884826000052/iren-20260630.htm .
Filed with the US Securities and Exchange Commission.
Kroll Bond Rating Agency [2025]
Kroll Bond Rating Agency.
Ratings Assigned to Centersquare Series 2025-1 and 2025-2, 2025.
URL https://www.kbra.com/publications/rnrKqqXt .
Kroll Bond Rating Agency [2026a]
Kroll Bond Rating Agency.
Preliminary Ratings Assigned to DataBank Series 2026-1,
2026a.
URL
https://www.kbra.com/publications/tGrWrdbr/kbra-assigns-preliminary-ratings-to-databank-series-2026-1 .
Kroll Bond Rating Agency [2026b]
Kroll Bond Rating Agency.
Preliminary Ratings Assigned to Flexential Issuer, Series 2026-1 to
2026-4, 2026b.
URL https://www.kbra.com/publications/WDpQNshZ .
Kroll Bond Rating Agency [2026c]
Kroll Bond Rating Agency.
Preliminary Ratings Assigned to Lohrasp Enterprise II LLC, Series
2026-1, 2026c.
URL
https://www.kbra.com/publications/ZSCHQRWC/kbra-assigns-preliminary-ratings-to-lohrasp-enterprise-ii-llc-series-2026-1 .
Lo and MacKinlay [1988]
Andrew W. Lo and A. Craig MacKinlay.
Stock market prices do not follow random walks: evidence from a
simple specification test.
The Review of Financial Studies , 1(1):41–66, 1988.
McKinsey & Company [2026]
McKinsey & Company.
The future of AI workloads.
https://www.mckinsey.com/featured-insights/week-in-charts/the-future-of-ai-workloads ,
2026.
Meta Platforms, Inc. [2025a]
Meta Platforms, Inc.
Meta announces joint venture with funds managed by blue owl capital
to develop hyperion data center.
https://investor.atmeta.com/investor-news/press-release-details/2025/Meta-Announces-Joint-Venture-with-Funds-Managed-by-Blue-Owl-Capital-to-Develop-Hyperion-Data-Center/default.aspx ,
2025a.
Meta Platforms, Inc. [2025b]
Meta Platforms, Inc.
Quarterly Report on Form 10-Q for the quarter ended 30 September
2025, 2025b.
URL
https://www.sec.gov/Archives/edgar/data/1326801/000162828025047240/meta-20250930.htm .
Filed with the US Securities and Exchange Commission, 30 October
2025. Subseq
