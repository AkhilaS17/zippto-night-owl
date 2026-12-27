# Zippto Night Owl: Are Late-Night Orders Making Money?

[Live dashboard](https://zippto-night-owl-8gg2v65mskynprvuabssyw.streamlit.app/) · [GitHub repository](https://github.com/AkhilaS17/zippto-night-owl) · [Report PDF](https://github.com/AkhilaS17/zippto-night-owl/blob/main/reports/report.pdf)

## CFO Decision Memo

**Recommendation:** End free night delivery. Keep nights only as a time-limited paid trial in Mumbai and Bengaluru; fix or pause Hyderabad and Gurugram. This is a conditional trial, not a claim that the two selected cities are already profitable.

## Three pieces of evidence

1. **Free delivery lowers total margin.** Margin per assigned user (day + night) was ₹311.97 free vs ₹326.13 control; difference −₹14.16, 95% CI [−₹20.12, −₹8.30], permutation p=0.0004998. After refunds, difference was −₹15.47 (95% CI [−₹21.72, −₹9.38]).

2. **More night orders did not mean more profit.** Free delivery raised night orders per assigned user by 0.0966 (14.85%; p=0.0004998), while night conversion changed by 0.35 percentage points (p=0.3758). Night margin was −₹21.52 per order before refunds and −₹34.44 after refunds, after store cost.

3. **Paid-night city economics are still weak overall.** The control-behavior scenario estimates −₹368,028.92 total night margin before refunds and −₹722,540.01 after refunds across the observed post-launch window. Bengaluru is positive in the main estimate but negative after refunds; therefore the data do not support claiming every city is loss-making before refunds or claiming Bengaluru is profitable after refunds.

### City scenario and break-even (all figures are estimates)

| City | Stores | Estimated margin: main / refunds | Estimated orders/store-night | Break-even orders/store-night: main / refunds | City orders/night: main / refunds |
| --- | --- | --- | --- | --- | --- |
| Bengaluru | 4 | ₹75,430.20 / −₹55,432.54 | 42.64 | 38 / 48 | 152 / 192 |
| Gurugram | 4 | −₹226,502.28 / −₹291,420.55 | 21.10 | 38 / 49 | 152 / 196 |
| Hyderabad | 4 | −₹210,871.10 / −₹258,489.78 | 21.47 | 37 / 44 | 148 / 176 |
| Mumbai | 4 | −₹6,085.75 / −₹117,197.14 | 36.70 | 38 / 48 | 152 / 192 |

Each city has its full fixed cost included in the projection; the four-city total is ₹2,060,800.00. Break-even is calculated from paid-control contribution per night order and cost-sheet fixed cost. Estimated orders/store-night project paid-control demand to all assigned users. The first number is before refunds; the second includes linked refunds. The scenario projects observed control behavior to all assigned users; it is not a forecast guarantee.

**Novelty and risk:** Weekly night-order lift fell from 36.57% to -0.03%; slope -4.26 percentage points/week (95% CI [-5.50, -3.05]). Signup timing was imbalanced; the post-launch evidence spans only the observed weeks; and group-level allocation of fixed costs affects accounting attribution. Conversion did not show a clear lift.

**Conditions:** Set a fixed trial end date before restarting. At that date, continue a city only if its realized night contribution after linked refunds, including the full fixed store cost, is at least zero and its observed orders/store-night meet or exceed the refund-sensitive break-even in the city table. Otherwise pause that city. Do not restart free delivery as part of the trial.
