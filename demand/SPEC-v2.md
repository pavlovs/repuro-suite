# Demand tool v2: spec (01.12.2026)

For Wednesday 02.12: the Strada investor meeting and the co-founder workshop. Roman clicks through it live. The audience leaves knowing three things:
1. How big hospital tender demand is per MTI block, and where it sits.
2. Which combination of blocks the thesis should hold (the v22 thesis: device service plus medical IT, managed IT as second pool).
3. Who won these tenders since 2022.

Replaces the 27.11 build (pool A or B switch, call list, dossier, target fit). Roman's verdict 30.11: "looks cool but unusable".

## Screens
Three tabs in the top bar: Demand, Competition, Method. Nothing else in the bar.

### Demand (default)
- Left: the thesis builder. MTI blocks grouped by the v22 sectors, each a checkbox with its demand a year as a bar. Sector rows switch their blocks at once. Presets on top: v22 core, v22 core plus managed IT, MTI as presented in Antwerp, All.
- Top of the map: one line with the selection's demand a year, hospitals with demand, firms that won it, top-10 share.
- Map: one circle per hospital, size = demand a year in the selection. Colour switch: by sector, or by the next dated tender (12 months, 1 to 2 years, 2 to 4 years, none). Labels on the 8 largest.
- Click a hospital: a card with its demand per block, the next dated tenders to 2030 (date, block, last winner, value, TED link) and the firms that won its lots. Closes with Esc or the close button.
- Legend under the map, once: colours, size key, solid = published award values, pale = estimated values.

### Competition
- For the selected blocks: firms that won hospital lots since 2022, ranked by value won.
- Top line: firms, top-10 share, value won by firm type.
- Table: firm, type, owner, hospitals, states, value won a year (bar, solid or pale as on the map), share. Register data (staff, EBITDA, owner class) where the 30.11 register pull matched the firm.
- Click a firm: its blocks and its 10 largest hospitals.
- Export: CSV letter list of the firms shown.

### Method
One page, under 250 words of prose plus two tables: block definitions (rule and source) and assumptions (re-tender term, replacement cycles, value estimates). No names, no internal notes, no dates of internal meetings.

## Blocks (from thesis v22, slides 8, 9 and 19)
| Sector | Block | Rule | v22 core |
|---|---|---|---|
| Service and safety checks | Device service and safety checks | medical service and maintenance notices (CPV 504, service titles) | yes |
| Point-of-care systems | Medical PCs and displays | pool rule A1 | yes |
| | IT carts and mounting | A2 | yes |
| | Electrical isolation | A3 | yes |
| | Point-of-care device systems | A4 (ultrasound, endoscopy towers, anaesthesia workstations) | no |
| Clinic infrastructure and fit-out | Ceiling supply units and lights | title keywords (Deckenversorgung, Medienversorgung, OP-Leuchte) | no |
| | Beds, OR tables and furniture | device class | no |
| Medical devices | Imaging and radiotherapy, Surgery and endoscopy, Anaesthesia and ICU, Diagnostics and monitoring, Dialysis and infusion, Sterilisation, Other devices | device classes | no |
| Hospital IT | Managed IT and operations, Security and compliance, Network and data centre, Workplace hardware, Clinical software, Other software and licences, IT consulting | pool rules B1 to B7 | second pool: managed IT, security, network, hardware |

Out: consumables and implants (v22: per-patient supplies are out). Nurse call is not in the TED pulls (other CPV codes); Method says so.

## Numbers
- One measure: demand a year = hospital awards 2022 to the data cut, per year, held flat to 2030. The thesis memo cites this measure.
- One unit: M€, one decimal, stated once per screen in the header or column title; values under 0.05 show as <0.1.
- Published vs estimated: shown only as solid vs pale in bars and explained once in the legend. No "est." tags, no per-row caveats.

## Method fixes
1. Duplicate awards: an award without a published value is dropped when the same hospital published an award with the same title and lots in the same block within 365 days; same for published awards with the same value. 909 estimate duplicates and 105 value duplicates in the data (UK Jena "Medizinische Bildschirmarbeitsplätze" is one).
2. Re-tender date of a framework: published end date (BT-537), else published duration (BT-36), else the term on the linked tender notice of the same procedure (25 of 187 cases), else the median published term of the same block (2 to 4 years; 3 for most), no longer the 4-year legal maximum. Published terms: median 3 years, only 34% are 4 years.
3. Winner values: a lot's value split evenly across its named winners (TED does not tie lot values to winners). Said once in Method.

## Text budget
Demand under 60 words of prose, Competition under 50, Method under 250. No sentence repeats a label. No internal names, codenames or meeting dates on any screen.

## Done when
- The four presets and every block toggle change map, header line and Competition consistently.
- Colour switch works; the 8 largest hospitals are labelled; the card opens and closes.
- Competition ranks firms for the selection, with register data where matched, and exports CSV.
- Tests pass (including JS and Python parity); screenshots of each tab viewed at 1440x900.
- Committed on CLAUDE_REPURO dev. Not deployed.

## Out of scope for Wednesday
New TED pulls (nurse call), lot-level winner values, deploy.
