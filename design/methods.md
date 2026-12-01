# Methods: what each estimate can carry

Written 2026-09-08 alongside the first real results. Companion to design/analysis-plan.md, which states the
specifications; this file states what they mean and where they break.

## 0. The question, and why it is answered sideways

The question was payment hierarchy: which debt does a person pay first, and does a bigger line change that.
Answering it needs one person observed across two products with both balances, both limits, and both outcomes.
No public dataset has that. Regulation AB II exempted credit card ABS from loan-level disclosure, the credit
panels (CFPB CCIP, NY Fed CCP) are confidential, and Y-14M is supervisory. So the page never claims a hierarchy
estimate. It answers the two questions public data can carry:

- **Autos, loan level.** At the same credit score, does the lender matter, and does loan size or payment burden
  matter? This is the same shape of question as "Amex versus Capital One at the same FICO and line", in the one
  consumer product where loan-level data is public.
- **Cards, pool level.** Does a trust charge off more than its own score mix predicts?

## 1. The survival clock (Track B)

**Age is months since origination, not months since the file first shows the loan.** Auto ABS pools are seasoned
at formation: the median loan in these ten deals is 3 to 13 months old when its deal's first ABS-EE lands, and
the 90th percentile runs to 65 months. Counting from first appearance would line up a 2-month-old Santander loan
with a 5-year-old AmeriCredit loan at "age 1" and compare them.

**Delayed entry (left truncation).** A loan is in the risk set only at ages it was actually observed:
`entry_age <= t <= exit_age`. Ignoring this inflates early hazards, because loans that had already defaulted
before the pool formed are not in the file at all.

**Pool cutoff lag.** A deal's first file often carries exits dated the month before its own period end: the loan
left between the pool cutoff and the first report. When that happens, every loan in the first file is taken to
have entered one month earlier. Without it those exits look like events before entry.

**Exit dating.** The event month is the sponsor's own zero-balance effective date when given, else the first
period carrying a zero-balance code. For sponsors that keep closed loans in the file forever (CarMax, Capital
One, Exeter), the first period carrying a code is the first file, not the event; the zero-balance date fixes that
for 220 to 10,920 loans per deal.

**Competing risks.** A loan that pays off cannot later charge off. Aalen-Johansen cumulative incidence treats
prepayment, repurchase and disappearance as competing exits; the Kaplan-Meier curve treats them as censoring and
is always higher. Both are published. The gap between them is the prepayment effect, and it is large for the
captives, whose borrowers refinance and trade in faster.

**Pool window (added 2026-11-10, REVIEW.md R2-1; risk-set floor and first-age blanking added 2026-11-22, abs-A-4 and abs-A-7).** A loan has to be current to be sold into a trust, so in its first
months there it can hardly charge off: the hazard model (section 2) puts months 0-2 in the pool at 0.12 times a
seasoned loan's charge-off odds and months 3-5 at 0.66. Delayed entry at the first month in the trust therefore
counted months in which a loan cannot fail, and for lenders whose loans enter old (median age at entry 10 at Honda,
13 at Toyota and Capital One, against 3 at Exeter and Santander) most of the first year in the data is such months.
Every b1 table now counts a loan from its fourth month in the trust (`survival.POOL_OFFSET` = 3); a loan that leaves
earlier never enters a risk set. Months 3-5 still run at about two thirds of the seasoned hazard, so this is a lower
bound on the correction; from the seventh month the headline median moves from 16 to 11, from the first it is 13.
To prevent a single early event in a tiny risk set from jumping an Aalen-Johansen curve (such as one default among 29
five-month-old loans in AmeriCredit's 480 bucket or one among 25 at age 24 in Exeter's 480 bucket), `_curves` and
`group_life_tables` suppress hazard estimates at any age where fewer than `survival.MIN_RISK_SET` = 50 loans are under
observation. And because seasoned deals are not observed in the early months after origination even after the pool
offset (median first observed age with at least 50 loans at risk: Capital One 11, Toyota 9, Honda 7, against 3 to 5 at
Exeter, CarMax, Santander and AmeriCredit), any cell whose first observed age exceeds `survival.MAX_FIRST_AGE` = 6
months has its cumulative rates blanked on the autos page (`lender_gap.blank_late_entry_cells`) rather than printed
beside full 12- or 24-month curves.

**Uncertainty.** 95 percent percentile bootstrap over loans, 200 resamples. It is not clustered, so it understates
uncertainty where a cell is one deal (which is most cells at the extremes of score). The lender ratios on the page
(`lender_gap.py`, `b1_gap.csv`) carry their own interval: 500 resamples of loans within each lender, with the usable
cells and the cells allowed to divide fixed on the data. A cell needs ten charge-offs by the horizon before it can be
the lower end of a ratio. Until 2026-11-10 every one of the seven headline ratios divided by a cell with one to three
charge-offs, and the lowest of several noisy small cells is biased low; the page printed 50 times. With the rule and
the pool window the median is 16 times (95% interval 10 to 19) over five buckets from 660 to 759, CarMax is the
lower end in all five, and Honda, Toyota and Capital One sit lower still in some buckets on fewer than ten
charge-offs. None of these intervals carries deal-to-deal luck.

**Survivor selection.** A seasoned loan is in a pool because it survived to the cutoff, and lenders differ in how
they select loans into deals. The fresh-entrant cut (first seen within six months of origination) is published
next to the full table for that reason. Where they agree, seasoning is not driving the comparison.

**Vintage (added 2026-11-09).** Each lender's public pools hold one or two origination years, and vintages differ
across the industry, so a pooled lender gap could be a vintage gap. The test compares the same two lenders in the
same 20-point bucket inside one origination year against their pooled ratio (`lender_gap.pair_ratios`, page section
2). If vintage drove the gap, the within-year ratio would sit nearer one. Result since 2026-11-10, with the pool
window and the lower lender needing ten charge-offs both inside the year and pooled: a median 0.93 of the pooled
ratio (95% interval 0.90 to 1.02) over 29 pairs. Before the rule it was 1.00 over 67 pairs, most of which divided by
a handful of charge-offs.

**Score scale and shelf selection (updated 2026-11-22, REVIEW.md abs-A-5 and abs-B-3).** Exeter's "Consumer Credit Bureau" score is VantageScore for 98.9% of its pool (its 424B5,
design/scout-autos.md section 8; in Exeter's prospectus for the same pool the weighted average is 582 on VantageScore
and 562 on FICO, with 14% below 540 on VantageScore against 32% on FICO); every other lender reports a bureau score
that is FICO where it says which. At CarMax, a joint loan's score is "calculated as the average of each obligor's FICO
score" at application (about 30% of CarMax co-obligor records carry a half-point score, which `autos/parse.py`
truncates to an integer). Both ends of the 660-759 comparison are also curated shelves filtered in opposite directions:
CarMax's public CAOT pools are selected from CarMax Business Services' core portfolio with a FICO score at origination
of 650 or above, while contracts outside the core portfolio ("a substantial portion of which are obligations of lower
credit obligors") go to the separate CarMax Select trusts (not in this dataset); Exeter's public EART pools since
2025-2 exclude obligors with a Credit Bureau Score of 640 or above and a proprietary score of 240 or above (those go
to Exeter Select), so the 660-and-above loans remaining in Exeter 2025-5 are the ones Exeter's own model rated poorly.
A 700
there and a 700 at Honda are close but not the same number. The headline same-bucket ratio is therefore also
reported without Exeter: a median 13 times on the default definition (9 times on charge-offs alone) across five buckets, against 16 with it, because Exeter is the highest lender in the 660, 680 and 700 buckets. Part of the headline
gap is a comparison across score scales and curated shelves, and the page says so. Exeter is not the only scale issue (REVIEW.md R1-8):
Toyota, Honda, CarMax, Capital One and Santander report scores above 850 (12.7%, 11.6%, 7.3%, 2.5% and 0.6% of
loans), which only the 250-900 auto-industry FICO scale allows, while AmeriCredit tops out at 854 and Exeter at 845.
Restricted to those five, the median is again 13 times (9 times on charge-offs alone) over the same buckets: the one lender off that scale besides
Exeter is never the highest or the lowest lender with enough charge-offs in them. Against the score gradient inside
one lender (about 9 times in monthly odds, 500-599 against 760-839) the lender gap is therefore about as large, not
larger, and the page's heading says "about as much as" from those intervals (`autos_page.gap_verb`).

## 2. The hazard ladder (Track B)

Discrete-time competing risks: one row per loan-month, two binomial logits (charge-off, prepay) on aggregated
cells. Every specification holds loan age and **months in pool** fixed: a loan must be current to be sold into a
trust, so its first months in the pool have charge-off odds about an eighth of a seasoned loan's (odds ratio 0.13
for months 0-2), and a young deal is mostly such months. Before 2026-11-09 this was missing, which made young deals
look safer and two deals of one lender look further apart than they are. Score buckets and origination quarters
with too few loans at either end are merged into their neighbours (under 500 loans; they once printed odds ratios
near 1e-10 with p near 1e-200), and a level that still has no events is left blank. Four specifications, each adding
one layer:

| spec | adds | answers |
|---|---|---|
| raw | loan age | the gap as it appears, composition included |
| score | bureau score bucket | same score, different lender |
| terms | origination quarter, amount, payment-to-income, loan-to-value | same score, same loan structure |
| price | the lender's own APR quintile | same score, same structure, same price |

**`terms` is the main result; `price` is a decomposition, not a better control.** The lender sets APR from its
private read of the borrower, so APR is a mediator of lender differences, not a confounder. Conditioning on a
mediator answers a narrower question and can create collider bias. It is reported because what it does is itself
a finding: adding APR flattens the bureau score's own gradient (scores 500-599 against 760-839) from about 6.8
times to about 4.0 times in monthly charge-off odds, removing roughly a quarter of it in log odds. The lender's price
carries part of the score's predictive content and more; the score keeps most of its own.

**What the lender coefficient is not.** It is not a causal effect of switching lender. Lenders differ in the
borrowers they attract, in what they know beyond the bureau score, in servicing and collections, and in which
loans they put into a public deal. The coefficient carries all of that.

**Inference with ten deals.** The unit of independent variation is closer to a deal than a loan, so intervals
are clustered by deal, with t critical values on nine degrees of freedom. That is not enough for the lender
coefficients (REVIEW.md R1-6): AmeriCredit, Capital One, Honda and Toyota each own one deal, so the lender dummy
coincides with one cluster and the sandwich carries no between-deal variance for it. In a simulation with deal
shocks (`tests/test_autos_inference.py`) such an interval covered the truth about half the time. Lender intervals
on the page therefore add the deal-to-deal spread, measured where it can be seen, between the two deals of each
lender that has two (CarMax, Exeter, Santander: three degrees of freedom), with t critical values
(`hazard.deal_spread_intervals`, `b2_lender_intervals.csv`). In the simulation those cover about 93% of the time. On
the data the spread is about 0.33 in log odds in the terms specification; with it, Honda (0.15 [0.04, 0.61]), Toyota
(0.19 [0.05, 0.77]) and CarMax (0.23 [0.06, 0.89]) stay distinguishable from Santander, and Capital One (0.36),
AmeriCredit (0.75) and Exeter (1.10) do not. The assumption doing the work is that deal shocks are alike across
lenders; with one deal, nothing else can say how lucky a lender's deal was.

## 3. Regression discontinuity (Track B)

The only design here that can carry a causal sentence, and only where it passes three screens:

1. **First stage.** APR or loan amount jumps at the score, holding the trend on each side. A cutoff with no jump
   in terms is not a pricing cutoff.
2. **Density.** The running variable must not bunch at the line (rddensity, jackknife when scores have mass
   points, which they always do). A pile-up on the good side means the pool was selected there: an approval or
   securitization threshold, not a pricing step. Those are reported and excluded.
3. **Stability.** The jump keeps its sign and significance at 0.6 and 1.4 times the bandwidth. A wiggle in a noisy
   variable flips; a pricing step does not.

Known non-cutoffs, excluded by name: CarMax's 650 floor, Toyota's 620 floor, and the 640 cliffs at Exeter and
AmeriCredit, which are securitization eligibility, documented in the prospectuses.

Outcomes are restricted to loans first observed within six months of origination, so that survival-to-entry does
not select the two sides of the line differently.

**Expected outcome, stated in advance: mostly nulls.** These pools have tens of thousands of loans, not millions,
and 24-month charge-off differences of a percentage point need more. A null RD with a clean first stage is
reported as a null, not dropped.

**Result, 2026-11-09.** Sixteen candidate cutoffs; eight fail the density test; seven pass it and have a first stage
in APR or loan amount. Each of the seven was refitted at 0.5, 0.75, 1, 1.5 and 2 times its MSE-optimal bandwidth
(`rd.rd_bandwidth_sensitivity`, `data/results/autos/b3_rd_bandwidths.csv`). None of the fourteen cutoff-and-horizon
estimates clears zero with a bias-corrected robust interval at the optimal bandwidth, and none keeps one clear of
zero at every bandwidth; across the 56 off-optimal refits, four clear zero (Honda 605 at 12 and 24 months and Honda
700 at 24 months at twice the bandwidth, Santander 725 at 12 months at half), about the three chance would give. The
closest, Honda at 700 over 24
months, is +2.0 to +2.6 points at every bandwidth but clears zero only at twice the bandwidth (robust p 0.07 at the
optimal one). The design answers with a null, as expected in advance.

## 4. Shape times level (Track A)

No public source gives card charge-off by score tier. The CFPB says why in its own footnotes: tiering by current
score is endogenous to delinquency, so it withholds the cross-tab. The prediction is therefore built as a shape
(relative loss by tier, from a published source) times a level (calibrated so the CFPB's own tier mix reproduces
the CFPB's own aggregate rate that year). Since 2026-11-22 (REVIEW.md R2-2), `data/ccmr_level.csv` carries both
the CFPB general-purpose and private-label series, and each trust's level is blended by its prospectus
`private_label_share` (24.3% for Synchrony from its Program Partner table, 0% for the five general-purpose
trusts). `data/results/cards/a1_product.csv` keeps all three calibrations (0%, prospectus blend, 100% private
label) side by side for mixed trusts.

Four shapes are carried, and they disagree by a factor of five:

- Consumer-level bad rates (FICO odds via Experian; Fed 2007 Table 2, Fair Isaac): deep subprime is 5 to 6 times
  prime.
- Card-level charge-off among accounts already issued (ACMS 2018 Table IV, OCC Credit Card Metrics): deep
  subprime is about 1.2 times prime.

That gap is not an error to resolve. It is what card lenders do: they issue small lines at high prices to low
scores, so realised loss per dollar compresses even though the people default far more often. Every trust result
is published under each shape, and if the ranking of trusts changes with the shape, that is the finding.

## 5. What the card residual cannot say

The residual mixes underwriting, product, customer mix within a score band, pool selection, servicing, and
borrower behaviour. It can say "this trust loses more than its score mix predicts, by this much, consistently."
It cannot say why, and it cannot be turned into a payment-hierarchy statement. Trust pools are also selected,
seasoned accounts, not the issuer's book. The mix is one prospectus snapshot per trust, dated 2025-03 to 2026-07,
applied to every month back to December 2018: 92% of trust-months are predicted from a snapshot dated after them,
and a new prospectus rewrites every earlier month for that trust (REVIEW.md R1-7; keeping each prospectus's
snapshot and stepping the mix forward from its date is the fix, not yet built). Months in 2025-26 use the 2024 CFPB
level, the last year published. How much a residual depends on the straddle rule is bounded in a1_straddle.csv:
up to 1.47 points under the steep consumer-level shapes.

## 6. Comparability caveats carried in the data

- Score types differ by lender: FICO at Capital One, FICO Score 8 Auto at Toyota, unnamed bureau scores elsewhere,
  VantageScore at Exeter. They are not the same scale, so "the same score" across lenders is an approximation and
  the score type is printed next to every lender.
- Payment-to-income is a fraction at every sponsor except Capital One, which reports percent; normalised on load,
  with the rule recorded per file. Capital One also reports `recoveredAmount` as negative dollars; `autos/parse.py`
  negates it on parse and `run_autos.load_loans` normalises legacy parquets on load (REVIEW.md abs-B-6). Every
  published auto rate is a count-based share of loans rather than principal dollars or net of recoveries, except the
  dollar figures of section 8.
- Card charge-off bases differ by trust (beginning, average, ending, invested amount) and annualisation differs
  (times twelve, times 365 over days, actual over 365). Kept as reported, never mixed.
- Citi publishes one charge-off rate and no dollar charge-off row. The rate is net of recoveries (it equals the
  prospectus's monthly net-loss table in 63 of 63 months); until 2026-11-21 this project labelled it gross. All six
  trusts are therefore compared on the net rate, the only one they all print. The CFPB industry level is gross, so
  statements about the sign of a residual are read on the gross rate for the five trusts that print it and on
  bounds for Citi (cards page, section 4).
- Synchrony's prospectus score is VantageScore, Chase's FICO table is a 5 percent sample, and Amex's buckets do
  not align to the six tiers. All three are flagged in the crosswalk.

## 7. Selection or protection: the entry and roll split

The question the project exists for is whether a lender's lower losses at the same score mean it picked better
borrowers or that borrowers protect that account. Charge-off levels cannot separate those: both stories predict
the same lower number. Where they differ is which stage of default the advantage sits in.

    charge-off  =  P(reach 30 days past due)  x  P(charge off | reached 30 days past due)
                        entry                              roll

- **Selection** means the borrower is less likely to get into trouble at all. It moves `entry` and leaves `roll`
  alone: once behind, the account should resolve like anyone else's.
- **Protection**, whether from the borrower ranking that debt first, from harder collections, or from collateral
  the borrower cannot lose, moves `roll`. The borrower gets into trouble at the normal rate and the account
  survives it.

Taking logs makes the split additive, so each lender's gap against the baseline divides into an entry share and
a roll share that sum to one. The product approximates the charge-off rate rather than equalling it (REVIEW.md
R1-13): a charge-off never recorded 30 days late, a bankruptcy-type event coded straight to charge-off, is a
competing exit in the entry stage and sits in neither factor. That is 75% of Capital One's charge-offs and at most 6.5%
at every other lender, so `b6_*.csv` carry the share (`co_without_30_share`) and mark Capital One's split as not
holding.

**The roll comparison is the trustworthy half.** It conditions on an observed behaviour, being 30 days late,
rather than on a reported score. These lenders use different score models on different scales (FICO Score 8 Auto
at Toyota, an unnamed bureau score at Santander, VantageScore at Exeter), so an entry comparison "at the same
score" is partly a comparison of score scales. Conditioning on delinquency removes that.

**What it can and cannot conclude.** A lender whose gap is all entry and whose roll ratio is one has no
protection effect to speak of. None of the prime lenders here is quite that case: Honda's roll ratio is below one
in every score bucket and Toyota's in most (REVIEW.md abs-A-6), so the page says "mostly entry" and reports the
roll gap. A lender whose gap is in the roll has something happening after trouble starts, but the design cannot
say whether that is the borrower's ranking of debts, the servicer's collections, or the collateral. Separating
those needs one person observed across two lenders, which no public data provides.

**The default event.** A default is a charge-off, or a buy-back of a loan that had been 90 or more days late
(`survival.as_defaults`, since 2026-11-21). Santander buys such loans back in their fourth to sixth month in the
pool, the trust records no loss on them, and counting them as harmless exits understated Santander's one-year
figures by 22% to 33% (REVIEW.md abs-A-1). The charge-off-only figures are kept beside the default ones.

**Applied to cards.** The same split runs on trust-level delinquency buckets: the flow into 30 days late against
the flow from 30 days to charge-off. It is dollar-weighted and coarser than the loan-level version, and bucket
edges differ by trust, so only the 30-plus and 90-plus cuts are comparable. On the trust data the identity has three
factors, entry (30+ share) x progression (90+ / 30+) x conversion (monthly charge-off / 90+), and the trust averages
are geometric means so that the averages multiply back exactly and the three shares of a gap sum to one.

**Conversion is not the fate of late accounts** (REVIEW.md abs-A-2, abs-B-2). Its numerator is every charge-off in
the month, and the prospectuses say accounts are written off at about 180 days late or sooner on bankruptcy or
death. `cards_roll.ceiling` measures the consequence: Chase charges off about 1.2 times the dollars that sat in
its last delinquency bucket a month earlier, which ageing alone could never do. So a conversion ratio above one
is not evidence that late accounts fare worse and one below one is not evidence of rescue. On cards the split
shows how much of a gap is fewer late balances and nothing about what happens afterwards; the pages said
otherwise until 2026-11-21.

The stress interaction is the second test: if borrowers really rank debts, a trust whose accounts are ranked first
should see its conversion ratio fall when households are squeezed. "Squeezed" has to come from the data, not from a
calendar label: until November 2026 the test compared "pre-covid 2019" with a "squeeze 2023H2 on" in which every
trust's 30+ share was lower (REVIEW.md R1-4). It now splits months by a delinquency index (each trust's 30+ share over
its own average, averaged across trusts; above the median is tight) and also reports the one step between named
periods that raised every trust's 30+ share. The result is printed on the cards page from the current data.
Conversion is a flow over a stock that builds ahead of the charge-offs, so it falls whenever delinquency is
rising, whoever is paid first, and it moves with the share of charge-offs that never aged through delinquency. So
this test is weak evidence in either direction and settles nothing on its own.

## 8. Severity and price (TASKS R2-1)

Expected loss is probability of default x exposure at default x loss given default. Sections 1-7 measure the first.
This section adds the other two and sets the result against price. Code: `estimate/severity.py` (autos, stage b7,
`b7_*.csv`), `estimate/cards_price.py` (cards, `a3_yield_and_payment.csv`, `a3_payment_regression.csv`). Every
figure is descriptive.

**Severity sample.** Loans the trust charged off (`exit_type_trust == 'chargeoff'`) with a positive
`chargeoff_amount`, which is the exposure at default. Zero, negative and missing amounts are dropped and counted per
deal (`b7_severity_dropped.csv`, 42 of 36,403 on the committed data); no balance is substituted. Gross severity = 1 -
recovered / charged off. A late buy-back (section 7, "The default event") is a default in the incidence, but the trust
records no write-off on it, so it takes its cell's exposure ratio and its lender's loss given default.

**Recovery development, cross-sectional.** The loans table holds each charge-off's recoveries summed to its last month
in the file, not their timing, and every deal ends in July 2026. So the development is read across charge-off
cohorts: with m = months from the charge-off month to the loan's last month in the file, the dollar-weighted
recovery rate R(m) of charge-offs that are m months old today stands in for what a younger charge-off will have
recovered m months on. A saturating curve R(m) = U - (U - R0) exp(-k m) is fitted per lender by least squares weighted
by charged-off dollars, on month cells with at least 20 charge-offs and m <= 24. The **ultimate recovery** is the fitted
curve at m = 24, not the asymptote U (recoveries later than two years are not counted, and the asymptote of a slow
curve is an extrapolation: Exeter's U is 0.65 against 0.57 observed at 15 months). R(24) / R(m) is the chain-ladder
development factor to ultimate, read off the fitted curve, and R(m+1) / R(m) the age-to-age factor
(`b7_recovery_curves.csv`). Intervals resample charge-offs within lender (200 draws) and refit.

Assumptions, stated: (1) **stationarity**: every cohort of charge-offs recovers along the same curve, so early and late
charge-offs are alike. Early-payment defaults, a changing used-car market and deal-to-deal differences in a lender's
pooled curve all break it. (2) A loan's recoveries are observed until its last month in the file. At every lender
except AmeriCredit that is the deal's last month. **AmeriCredit drops most charge-offs from its file within a few
months**, so its old charge-offs still in the file are a selected group, and its curve is weakly identified.

**Held-out check** (`b7_recovery_holdout.csv`). Per deal with at least 200 charge-offs 12 or more months old: fit on
cells m <= 6 only, predict the dollar-weighted recovery of the m >= 12 charge-offs (the fitted curve at each one's m),
and compare with what they recovered. The naive prediction is recovery to date of the m <= 6 charge-offs, which is what a
severity with no development would use. On the committed data the developed estimate is closer at Exeter 2025-1
(-11.4 points against -15.0) and Santander 2025-1 (-4.0 against -12.2), and further off at AmeriCredit 2024-1 (+16.1
against +9.4; see assumption 2). That is two of three. Both miss Exeter low: its late recoveries do not show in the
young cells. The published ultimates use all cells, old ones included.

**Severity drivers** (`b7_severity_drivers.csv`). Charge-offs at least 9 months old; severity (recovery rate clipped to
[0, 1], count reported) on lender alone, then with LTV bucket (`lender_gap.STRUCTURE_BINS`), new/used, age at
charge-off, original term and months since charge-off held fixed; WLS on charged-off dollars, HC1 errors; lenders with
fewer than 50 matured charge-offs are left out (Capital One). It asks whether a captive's lower severity is its
collateral as recorded. It is not: Honda's and Toyota's gaps to Santander do not shrink at constant structure. What
remains (brand resale values, remarketing practice, unrecorded vehicle features) this design cannot separate.

**Dollar expected loss** (`b7_dollar_loss.csv`). Per lender x 20-point bucket at 12 months of loan age:

    net loss per originated dollar = CIF_$(12) x (charged-off principal / original amount, among the cell's
                                     trust charge-offs; the lender's ratio below 20 charge-offs) x (1 - ultimate)

CIF_$ is the Aalen-Johansen default incidence of section 1 with loans weighted by original amount. The risk-set floor
still counts loans (50 at risk), so dollar weights never let a thin month in. The usable cells, the 10-default rule for
the lower end of a ratio, and late-entry blanking (first observed age past 6) are b1's, so the dollar ratio
(`b7_dollar_gap.csv`) compares the same cells as the count ratio. Its count median reproduces the published one
exactly (tested). Intervals resample loans within lender and refit the incidence, the exposure ratio and the recovery
curve on each draw. Late-entry blanking removes the captives and Capital One from the 12-month dollar comparison, so it
covers fewer buckets than the count one; `median_same_buckets` gives the count ratio over those buckets.

**Spread over loss, autos** (`b7_spread_over_loss.csv`). Median APR of the cell's loans minus annualised net loss, with
annualised = 12-month net loss x 12 / exposure months, and exposure months = the ages 1..12 with at least 50 loans at
risk. It is **not a profit**: no funding cost, servicing cost, dealer participation, prepayment or fee income. The loss
is first-year loss, which for auto loans is below the lifetime annual average, and it is per originated dollar while
APR accrues on an amortising balance. Both make the spread look wider than it is.

**Cards against price.** Per trust over 2019-01 to 2026-10, each printed annual rate is converted back to the period by
the trust's own annualisation (x12: r / 12; x365_over_days and actual_365: r x days / 365, days since the previous
report), averaged geometrically, and re-annualised as 12 x (geometric mean - 1). Yields are taken to share the
charge-off rows' annualisation (no certificate prints a yield formula). Every yield column is gross, but Synchrony,
Bank of America and Amex count recoveries inside it, so their loss subtracted is the gross charge-off rate (recoveries
counted once). Chase and Citi subtract the net rate from a yield without recoveries. COMET's label does not say, so it
is on the net rate and flagged `unverified`. `spread_naive` (yield minus net for all) is kept beside it.

**Payment rate and the card residual.** Net charge-off on the a1 score-mix prediction and the monthly payment rate,
pooled over trust-months, month fixed effects, Driscoll-Kraay errors, per loss curve; and again with trust fixed
effects. With six trusts the cross-trust payment-rate slope rests on six trust averages. Its interval is not a usable
measure of uncertainty, so the result is reported as an accounting of the Synchrony-minus-Amex gap (`gap_share`).
With trust effects the slope measures months of higher payment rate within a trust. It is near zero and of the other
sign, so the cross-trust association is a difference between portfolios (transactors against revolvers), not a lever.


## 9. Does the score rank risk? Held-out discrimination and lender transfer (TASKS R2-2)

### 9.1 Protocol (frozen before any test set was scored)

Written and committed before `estimate/rank_order.py` scored a single test loan. Changes after that commit are listed
in 9.3 with the reason, and the frozen version stays in git history.

**Event and window.** Default = `survival.as_defaults` (a charge-off, or a buy-back after 90 days late). The clock is
`survival.ages` with `pool_offset = POOL_OFFSET` (3): a loan is at risk from its fourth month in the trust. The window
is 12 months of exposure from there (pool months 3 to 14). Every other exit censors (cause-specific hazard). Loans
that leave before pool month 3 never enter. Commercial loans are already dropped by `run_autos.load_loans`.

**Model.** A discrete-time logit for default in a loan-month, fitted on the training loans' loan-months in the
window: time terms (`hazard.AGE_BINS` dummies for months since origination, and pool-month dummies 3-5 / 6-8 / 9+)
plus the model's covariates. Continuous covariates enter as linear splines with knots at the training quartiles,
clipped to the training 1st-99th percentiles; a missing value takes the training median plus a missing indicator.
Covariates: score; APR (`orig_apr`); log amount; PTI; LTV; term; used (new_used == 2). A loan-month likelihood with
a constant hazard inside each (loan, age bin, pool bin) segment is fitted as a binomial with n = months, which is
the same likelihood. A ridge of 1e-6 on standardised columns, for numerical stability only.

Five models: (a) score; (b) APR; (c) score + APR; (d) score + structure (amount, PTI, LTV, term, used);
(e) (d) + APR. APR is the lender's own price: here it measures what the lender knew beyond the bureau score and the
contract terms. It is a mediator in the hazard ladder (section 2) and is not used as a causal control.

**Ranking and metric.** Each model ranks a loan by its covariate index (the linear predictor without the time terms),
so a model is judged on what it knows about the borrower and the loan, not on the clock. Concordance C: for every
deal and calendar month, each loan that defaults that month is compared with each loan at risk that month in the same
deal that does not; C is the share of such pairs ranked the right way (ties count one half), pooled over months by
the number of pairs. It is Heagerty and Zheng's incident/dynamic AUC integrated over the window; it uses only loans
under observation, so censoring and late entry need no weights. Gini = 2C - 1. KS = the largest gap between the
distribution of the index among defaults (at their default month) and among non-default loan-months in the window.
Intervals: 200 bootstrap draws of test loans (with replacement, within deal), percentile 95%; they are conditional
on the fitted model (training noise is not in them).

**Splits.**
- Out-of-time (lenders with two deals): fit on the older deal, score the newer one: CarMax 2025-1 -> 2026-2,
  Exeter 2025-1 -> 2025-5, Santander 2025-1 -> 2026-1. The newer deals have short histories (4, 8 and 6 months to
  July 2026), so their test windows are pool months 3 to 3, 7 and 5. CarMax 2026-2 has about 30 defaults in that
  window; its intervals will be wide, and it is reported, not dropped.
- 70/30 split for every lender: a loan is in the test set when the first eight hex digits of
  SHA-256("r2-held-out|" + deal + "|" + asset_id), read as an integer and divided by 16^8, are below 0.30. This is the
  primary split for the four one-deal lenders (AmeriCredit, Capital One, Honda, Toyota) and a check for the other
  three, where it uses all of the lender's deals.

**Lender transfer.** Model (d) with time terms is fitted on all loans of six lenders and applied to the seventh.
Expected defaults E = the sum of predicted hazards over the left-out lender's at-risk loan-months in the window;
observed O = its defaults there. O/E overall and by the lender's own score decile, with 200-draw loan-bootstrap
intervals. Per decile also the 12-month (or as far as the lender's data reach) cumulative default, observed
(1 - prod(1 - O_t / N_t) over pool months) and predicted (the same with the mean predicted hazard), both
cause-specific, ignoring competing exits. The score enters as if one scale fitted every lender: that is the premise
of "same score, different lender" and is what the O/E tests. O/E is set beside b2's terms-specification lender odds
ratio; the two use different references (the other six pooled, against Santander) and b2 also holds origination
quarter fixed, so they are compared by direction and rank, not by size.

**Exeter against the captives.** Model (a) Gini at Exeter (out-of-time, and the 70/30 split of its two deals) against
Honda and Toyota (70/30), with a bootstrap interval on each difference (independent draws). Because Gini falls
when the score range is narrower and Exeter's pools since 2025-2 exclude bureau scores of 640 and up, the same
comparison is repeated on loans scored 560 to 679 in every lender's test set (a common band chosen now, before
scoring, as the band where all three have loans).

**Acceptance.** Out-of-time Gini with intervals for three lenders x five models; transfer for all seven lenders;
the Exeter-captive comparison with intervals; the suite passes. All metrics are held-out; none is in-sample.

### 9.2 Results (seen on the data; b8_*.csv, 200 draws)

Held-out score-only Gini (primary split; 95% interval): Honda 0.64 (0.58-0.71), CarMax 0.56 out of time (0.41-0.70;
31 test defaults), Toyota 0.56 (0.47-0.62), Capital One 0.21 (0.08-0.35; 57 defaults), AmeriCredit 0.13 (0.10-0.16),
Santander 0.06 out of time (0.03-0.08), Exeter 0.01 out of time (-0.01 to 0.03). APR alone: Santander 0.45, Exeter 0.29,
AmeriCredit 0.29, CarMax 0.72, Honda 0.55, Toyota 0.43, Capital One 0.46. Structure adds to the score at every lender
(interval clear of zero at all seven). APR adds to score + structure, clear of zero, at Santander (+0.18), Exeter
(+0.09) and AmeriCredit (+0.05). It adds nothing measurable at the four prime lenders. Exeter minus captive, score
only: -0.63 against Honda and -0.55 against Toyota over the whole range. On the 560-679 band it is -0.36 (-0.50 to
-0.23) and -0.19 (-0.36 to -0.02), on 52 and 37 captive test defaults. Leave-one-lender-out O/E: Honda 0.36, CarMax
0.37, Toyota 0.49, AmeriCredit 0.86, Santander 1.21, Capital One 1.25, Exeter 1.29. Rank correlation with b2's terms
odds ratios: 0.86 (seven lenders). Capital One is the outlier. Its O/E rises from about 0.9 in the bottom deciles to 3 in
the top decile, on 177 defaults in a 7-month window. The top score decile at Santander and Exeter defaults 4.2 and 2.7
times what the pooled model predicts (AmeriCredit 1.3). So the pooled score slope is too steep for them and too flat
for Honda, whose O/E falls from 0.39 to 0 (no defaults) across its deciles.

Reading. These are descriptive, predictive statements about the first twelve months in the pool, not causal ones.
Inside the subprime shelves the bureau score hardly orders who defaults, and the lender's price does. Inside the prime
shelves the score orders well. So a same-bucket lender ratio compares borrowers who are alike on the score but, at the
subprime lenders, not alike on what drives default. Range restriction explains part of Exeter's low Gini, but not
all: the gap to the captives survives the common band. A different score (VantageScore at Exeter) is not separable
from a different population here.

### 9.3 Changes after the freeze

- Added `b8_model_gains.csv`: paired Gini differences between models on the same bootstrap draws. It is an extra
  table on the frozen models and splits. Nothing in 9.1 changed.
- The page calls a lender's ranking "weak" when its score-only Gini point estimate is below 0.15
  (`report/rank_section.WEAK_GINI`). That wording rule was chosen after scoring, and the numbers are printed beside it.
- The branch is `claude/r2-held-out-ranking` (the dispatch's name), not the work order's `claude/r2-rank-order`.
