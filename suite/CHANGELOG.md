# Repuro Suite — Changelog

Format: one entry per prod deploy. Group changes by module, then by feature. Bump `suite/VERSION` on each entry.

---

## v2.1.59 — 2026-12-30

ALLEX dashboard v2.1.74, on top of v2.1.58. Built and tested 30.12.2026, not deployed yet (set the date on the deploy day). For a deal firm (v2.1.58) a Phase 2 login gets the dates of its contacts, never a meeting, an enquiry or an answer by name. Roman 30.12: "Why is MedCare Visions only in history with 2025 Phase 1, Batch 9? I asked you like a trillion times if you are sure id did not contact anyone and you said yes?" Cause: the History block wrote a fixed "2025" and the batch tag for every firm without a letter date (276 firms on the live copy of 30.12) and never read the approach record, which held a dated contact for 69 of them. `approach.contacts()` now makes one row per contact out of all proofs; History, its summary line and the badge read that list; a Phase 2 login gets that and when, no source, note, answer or deal. The approach master of this release is a new build (1,267 firms): with the NDA and broker proofs of 15.12, which never reached Fly, and with Granola calls as a source. Morning view, approved 30.12 from "where is actually stuff that requires attention? Lets not add but maybe try to subtract": first look of the day, CRM counts what is due, no codes on Actionable; opening on your own firms only is not built, it waits for Roman. New files for the volume: approach_master.csv and approach_master.meta.json (remove the old ones first).

### ALLEX — Firm panel
- History shows every letter, mail and call on record, with its date.
- A firm that only stood on a letter list says so: no record of a send.

### ALLEX — Funnel
- The first look of each day opens on CRM if something is due for you, else on Actionable, else on Enriched. Once you have clicked or typed that day, the page stays where you are.
- The red number at CRM counts the firms whose next step is due today or earlier.
- Rows on Actionable show the firm, call or mail, and RD or CS. The codes are on the panel.

## v2.1.58 — 2026-12-30

ALLEX dashboard v2.1.73, on top of v2.1.57. Built and tested 29.12.2026, deployed 30.12.2026 (Fly v163). Roman 29.12: one database for every firm, deal, decision and next step ("Build it", "Prepare it"), 30.12: "Go live". No bullet under an ALLEX heading here: those show in the What's new popup of every login.

### Suite (deal records)
- New table `entries` in pipeline.db: status, stage, next step, terms, decision, file and note per firm or topic, each with date, person and source; a new entry moves the old one into the history. `src/pipeline/records.py` reads and writes it and answers one JSON request on stdin (`python3 /app/allex/src/pipeline/records.py`), which is what the Repuro MCP calls over `flyctl ssh console`. No web address, no key.
- Phase 2 logins get only public facts of a deal firm (one that belongs to a group in the entries, or is or ever was at an offer, LOI or deal; an offer Chris logged himself does not count): stage, status, notes, next step, figures, talking points, contact-log text and a codename in the name stay on the server, in the page data and in the Excel export. They can't change these firms.
- The Excel master import no longer overwrites the stage of a firm whose stage is kept in the entries.

## v2.1.57 — 2026-12-27

ALLEX dashboard v2.1.72, on top of v2.1.55; holds v2.1.56 (23.12.2026), which was never deployed. Roman 24.12: "Think about everything that you said look and think about how Chris and I will use the tool from every stage. Also the "Market" - why is this not combined with the funnel analysis? - which stage does it show - how can we uitlitze this for the best analysis? We should be able to filter it and regarding the ai-isms i feel like you corrected the ones I mentioned but did not look at the "style of the mistake" so similar things around the whole tool. Review, spec and then implement the next version". Roman 23.12: "bei CRM in der Dropdown liste in the result so many options? does this even make sense? It all seems very pressed in the bottom", "One line of room for the Note as well?", "Why does the market and the funnel show different numbers?". Spec: CLAUDE_COWORK/_drafts/261225_Repuro_ALLEX next version_review and spec.md. Every count recounted in SQL on the live copy of 25.12 (four batch choices, RD / CS / not set, ten columns: 0 differences; 259 bars against the Funnel's own filters: 0 differences; Activity against both: 0 differences). New file on the volume: talking_points.json (127 firms, written by review.write_talking_points from research.db); without it the panel shows no talking points. The log and undo answers of /api/contact-log now carry next_step_at, so a date somebody else set meanwhile stays; Undo takes back only what this save changed. CRM results: Call has No answer, Call back, Reached, Meeting arranged, Not interested; Mail has Mail sent, Replied, Meeting arranged, Not interested, Bounced; the deal steps show once a meeting is arranged or held. Status rule on the server: db.status_after (page mirror p2StatusAfter). Roman 27.12: "NOW we need to be able to build custom batches out of it to add so that we can look at ONLY those", "Why is there no filter to look for personal mails", "How do I know which companies got enriched with LUSHA?", "talking points should be below financials", "if something is out it should not count as actionable".

### ALLEX — Funnel analysis
- Market is part of this page now. Click a number in the table to see those firms.
- Save the firms you picked as your own batch. Untick the ones you do not want. RD and CS both find it in the batch list on every page.
- Funnel, Funnel analysis and Activity show the same numbers, for the batch you pick on any of them.
- A decision taken back with Undo no longer counts on Activity.
- Out and Lost firms no longer count as Enriched, Actionable or CRM.

### ALLEX — CRM
- The list starts with what is overdue. Every row shows RD or CS.
- Logging a call or mail clears the old date. Undo brings both back.
- Shorter result lists for calls and mails.

### ALLEX — Filters
- Phone: personal, unverified, switchboard or none. Mail: personal, unverified, general or none.
- Contact search shows the firms looked up in Lusha, OpenRegister the ones looked up there.

### ALLEX — Firm panel
- Talking points for 127 firms, under Financials.
- Every phone and mail says what it is: personal, unverified, switchboard or general.
- Person names whoever the mail or number belongs to. For 17 firms that was somebody else before.

## v2.1.55 — 2026-12-22

ALLEX dashboard v2.1.70, deployed 22.12.2026 as Fly v161; shipped files hash-checked on the box, data gate identical before and after. On top of v2.1.54. Roman 17.12: "something like a DASHBOARD that allows us to build and show the "market" (chosen elemetns of the matrix on the left with the amount of firms) and on the right a bar graph e. g. showing how many firms are between x and y EBITDA, x and y staff, owner age brackets etc.", "rest is super good", "BUild it"; 18.12: "Full role and segment only shows once you hover over - shading of the main thesis is good", "numbers of the firms should fit together all together", "EBITDA tie sould fit based on everything - maybe rather assume total revenue of the market?", "A Priority targets tile is good". The approved mockup (_drafts/261217_Repuro_ALLEX market view_mockup.html) copied into ALLEX, data from the live page. Checked against a Python recount on the live copy of 17.12 about 15:00: 122 firms, the thesis fit 4 market 56 (40 family), Priority targets 2, revenue about 285 M€, every chart adding up to the market; with EBITDA 1 to 3 M€ and Family 5 firms, about 94 M€.

### ALLEX — Market
- A new page on the rail after Funnel analysis: every firm that reached Actionable (CRM included), by role and segment on the left and by EBITDA, staff, owner age and ownership on the right.
- Pick the cells of the market in the matrix (thesis fit 4 cells to start, a row or column header picks the whole line); click bars to filter. Every number counts the firms in the market, so the charts add up to it.
- On top: firms in the market, Priority targets (thesis fit 4, EBITDA 0.5 M€ or more, family-owned, owner 60 or older, not yet in CRM), the market's revenue and owners aged 60 or older. Hover shows the names.
- "List the firms" lists them; a click on a row opens the firm.

Stage filters, Roman 18.12: "I am missing some helpful filtering features across teh stages - e. g. by owner age etc.", then "Build all three". Every option recounted against SQL on the live copy of 20.12 (four stages, 0 mismatches). Contact block, Roman 18.12 on schumacher-med.de: "why is there 2 emails?!"; on the live copy of 20.12, 10 firms showed a contradicting Best route, 4 a false direct line, 27 "#N/A" as the phone.

### ALLEX — Filters
- Owner age on every stage, in the Market page's brackets; on Long list and Enriched under More filters (Long list only when ages are known there).
- Actionable and CRM: Last result (what the last call or mail logged) and Next try (overdue, today, this week, later, no date).
- On Actionable and CRM the first row is RD / CS, Last result, Next try, Owner age; Thesis fit, Staff and Ownership move under More filters.

### ALLEX — Contact
- A known personal mail is the route: Best route no longer says "Switchboard only" next to it and shows no guessed second address.
- "Direct line" only for the number the contact search found as one; an older mark shows as unconfirmed.
- "#N/A" from the import is no phone number; the next known number shows instead.

## v2.1.54 — 2026-12-17

ALLEX dashboard v2.1.69, deployed 17.12.2026 as Fly v159; shipped files hash-checked on the box, data gate identical before and after. On top of v2.1.53. Roman 17.12: "Before you start the direct-contact search - I would like to integrate the free version or low cost version of LUSHA incl. its Claude MCP/API tool then go!" Lusha's API (read 17.12): POST https://api.lusha.com/v3/contacts/search-and-enrich, header api_key; 1 credit for the search, 1 per revealed mail, 5 per revealed phone; Free 40 credits a month (API with strict rate limits), Starter 400 ($49.90 a month), Pro 600 ($69.90). Off until the Fly secret LUSHA_API_KEY is set; the month's budget is LUSHA_MONTHLY_CREDITS (default 40), counted in table lusha_calls. A dry run never calls Lusha. The Lusha MCP for Claude (https://mcp.lusha.com, OAuth) is a connector each user adds in Claude, not part of ALLEX.

### ALLEX — Lusha in the direct-contact search
- After the firm's own site and the mail server check, the search asks Lusha for what is still missing: the owner's or managing director's own mail, own line, or both. A number Lusha marks do-not-call is skipped.
- The panel names the source: "from Lusha" next to a mail or a direct line found there.
- Lusha stops for the month when its credit budget is used; the rest of the search runs as before.

## v2.1.53 — 2026-12-17

ALLEX dashboard v2.1.68, deployed 17.12.2026 as Fly v158 on Roman's "go deploy"; shipped files hash-checked on the box, data gate identical before and after. On top of v2.1.52. Roman 17.12: "No, when a call was made it should move to CRM" (reverses his 16.12 rule "it stays inactionable until we fucking reach it"); on the Activity funnel: "numers cahnge when you take another day or week or overview but the displayed funnel graphic does not change", then "Please change the funnel again as discussed"; "include the popup with the changelog again". No data change: stages are computed on the page. The popup reads the newest entry of this file with an ALLEX section (the image now carries suite/CHANGELOG.md); every line under an ALLEX heading is shown to the users, so they are written for them.

### ALLEX — CRM holds every firm we contacted
- A firm moves to CRM as soon as a call or mail is logged, whatever came back, No answer and Call back included. Actionable holds the firms set to Call or Mail with nothing logged yet.
- On today's data: CRM 26 firms (24 to do: 12 call-backs, 8 mails sent, 3 reached, 1 no answer), Actionable 96 to do.

### ALLEX — Activity follows the period
- The funnel shows the firms someone worked on in the chosen day or week (a decision, a call or a mail) and how far each of them has come by now; the numbers on top are the funnel's own.
- All time shows every firm in the funnel, where it stands now.
- With Roman or Chris selected: the firms that person worked on (All time: the firms they are responsible for).
- The sprint goals under Contacted and Reached keep counting the whole sprint.

### ALLEX — What's new
- This note opens once after each release and says what changed.

## v2.1.52 — 2026-12-17

ALLEX dashboard v2.1.67, deployed 17.12.2026 as Fly v157 (Roman 17.12: "go deploy once the funnel is fixed and ready to go"). Shipped files hash-checked on the box; data gate on a live copy identical before and after (3 data findings, as on v2.1.50). (v2.1.66 stays free for v2.1.51, broker matching and Phase 1 status), on top of v2.1.50. No new column: the page data gains the funnel decisions of the last 70 days from activity_log (`funnel_events`, read only); `outreach_status` takes three new values (`meetingset`, `nda`, `loi`) written by the CRM results.

### ALLEX — One panel for all four stages (Roman 16.12, mockup v4, "fold codes is fine")
- **One head**: the name and Undo (Show site next to it when the site is hidden), the city, the badges, then Priority and Responsible on one line.
- **Badges on top** (Roman 16.12 18:55: "on top it should showcase the badges that allow with 1 quick view discern if this fits the thesis or not"): thesis fit, research fit, staff with platform or add-on size, ownership, approach, contact. Green fits the thesis (thesis or research fit 3 or 4, 5 to 150 staff, family-owned or independent); red only for a real red flag, an Out rule (under 5 or over 150 staff, part of a group, PE-owned, approached and not cleared for recontact); grey for unknown or neither. The rule or source on hover. A sale date has no field in the data (no register events on live, a sale only in free research text), so there is no "sold" badge.
- **More space between the blocks** (padding 6 to 11 px); the research points have grey bullets, not red (Roman: "why are the bullet points in red in the research part").
- **Facts first, research last**: History, Contact, Company, Financials, Codes, Research on every stage. Company and Financials always open; Long list and Enriched open Research, Actionable History, Contact and Research, CRM History and Contact; a click on a block opens or folds it on that stage. Codes folded everywhere. A qualifier is a tag (switchboard, function inbox, managing director), a source a hover (where a number comes from, the filed years and estimate behind revenue and EBITDA, the full owner list). One size (13 px, the name 17 px), two weights, grey only for field labels.
- **One bottom**: the stage's work, then Back, Dig deeper and Out in the same three places. Dig deeper on Enriched only when the register data is not enough, as before.
- **Long list suggestion**: "Suggested: Enrich, research fit 3 of 4, thesis fit 4 of 4": Enrich at research fit 3 or 4, or thesis fit 4 unless the research says fit 1; Out without a role in the thesis, or research fit 1 outside thesis fit 4 and outside makers (OEM, CDM); else Long list. Against Roman's 211 own Long list decisions (08. to 16.12, one by one) it matches 120 (57%), Enrich or not 159 (75%); no tighter rule from the same facts does better, so both buttons stay white. Enriched's suggested button is outlined, never solid: solid means decided.
- **Log form on Actionable and CRM**: Call / Mail, the result from a list (never preselected; on CRM the empty choice names the next step), a note, the next date (dd.mm.yyyy), Log (Enter). A result that needs a date starts on an empty date field and takes today or later. Actionable: Reached, No answer, Call back, Not interested; Mail sent, Replied, Bounced. CRM: each result is the next step of the funnel and sets its status: Follow-up (keeps the status, needs the date), Reached, Meeting arranged (new), Meeting held, NDA signed (new), Financials received, Offer sent, LOI signed (new), Hold (needs the date), Lost (needs the reason). Call back needs its date. The funnel steps are logged without a channel, so the Today view counts calls and mails as before; Replied counts as reached there. Back on CRM takes the newest result back.
- **Funnel stages of the statuses** (review.py, the master writeback and the Funnel table): Meeting arranged = Contact made (8), Meeting held and NDA = Initial meeting done (9), LOI = 12; Offer sent (11) and Deal (13) now map in the writeback too, as they already did in the Funnel table.
- **Filters**: RD / CS, Thesis fit, Staff, Ownership in one row; the other ten and the sort behind More filters. Every count counts the current selection: the tabs count the filtered firms, each filter's options count under every other filter.
- **Keys** hidden until "Show shortcut keys" at the foot of the list; one letter, one meaning on every stage: Bounced x (b is Call back, k moves up), Impressum p (i is Not interested), Evidence v, Replied y; Enter logs only when no button has the focus. Dig deeper's key works only where the button is offered.

### ALLEX — Actionable until someone is reached (Roman 16.12: "it stays inactionable until we fucking reach it")
- CRM holds only firms where a person was reached: a call answered, a reply, a meeting, also a no (Lost). No answer, Call back, Mail sent and Bounced stay on Actionable with their next try, the broker enquiries included. On the live copy of 16.12 18:03, 21 of the 26 CRM firms move back to Actionable (12 Call back, 8 Mail sent, 1 No answer); 5 stay (3 Reached, 2 Not interested). The Today view keeps its own counts (reached out = contacted).

### ALLEX — function inboxes are no mail (Roman 16.12: "info@ this is shit! This is not a mail. you can ignore info@"; was branch fix/contact-personal-mail, 63147cf)
- **Mail shows a personal address or "No personal mail"** in the panel's Contact block, its summary line and Draft mail on every stage: info@, kontakt@, technik@, shop@, the firm's own name (x@x.de) and broken addresses are never shown as the mail.
- **The contact job's own address wins over an imported inbox** (bug): the Mail row read the imported address first, so a personal address the job had found stayed hidden behind info@.
- **Suggestion and Contact flag**: a firm with only an inbox counts as no mail (suggestion Call, "no contact yet"; Contact flag None); the filter value "General inbox only" is gone.
- **Contact job on Enriched, Actionable and CRM** (Roman 16.12: "Run it on Actionable, Enriched and CRM"): "Find a direct contact" shows until the job ran for the firm, also where an old check left a switchboard number (it hid the button on 107 of 119 Actionable firms); CRM gets the button and the Best route row; key A on all three.
- **A search that ends without a route ends the request** (review finding): a failed search showed "Contact search running" for good and re-queued the firm every 10 minutes; now the button comes back.
- **A click on an editable field without typing writes nothing** (review finding): click and leave on Mail had overwritten the stored address with the shown one.
- A Contact filter kept from before ("General inbox only") becomes None.

### ALLEX — Activity log
- **Activity log** on the rail under Funnel (named Today in the review; Roman 16.12: "'Today' is dumb this is more like Activity"), titled Activity: one click from Actionable and CRM. Period: Today, Yesterday, This week, Last week or a date; person: All, Roman, Chris. Days and times in Berlin time (both logs store UTC).
- **The funnel with its fall-out** (Roman 17.12 on the mockup: "Perfect, well done, go!"; "all the different reasons why it falls out should only appear on a hover"): the page title is Activity, with no line under it (Roman: "what the fuck is Wednesday 16.12.2026, all batches, data from 18:56"); a calendar button picks a day and shows it. Six stage columns, Long list, Actionable, Contacted, Reached, Meeting, Offer or LOI: large the firms in the stage now (the team's), small in teal the period's change (Long list: decided; else +n, by the person filter); Meeting and Offer or LOI grey while 0. The sprint goals sit under Contacted (100) and Reached (8 owner talks) until 18.12. Under them one Sankey: a teal node per stage (height by the cube root of its firms, so 3 shows next to 1,710), still open in light teal with one line ("617 to decide", "96 to contact", "21 still trying", "3 to follow up"), moved on as a teal flow with its rate in a pill, the broker listings straight into Contacted, fell out as one grey ribbon with its total ("933 out", "2 said no"). Grey means out only: Phase 1 firms are not in the funnel, so they are no longer a grey part. Reasons, splits and names are in a hover card next to the cursor: the out reasons (and how many the classifier set out without a review), calls and mails of the period, call-backs without a date in red, the firms that said no with their note, the reached firms. Every number and part opens its firms. The old step chart, its legend and the per-stage lines are gone. Stock, changes, labels, rates, the out card and the calls and mails match SQL on the live copy of 16.12 in all 12 views (All, Roman, Chris; Today, Yesterday, This week, Last week).
- **Call-again firms are back in the funnel** (Roman 14.12, built in v2.1.42, never shipped): a Phase 1 firm without an answer that is set back to Enrich sits in its stage again, its letter under Approach on the panel. 30 firms on 16.12 (all with Roman's recontact mark), MedCare Visions among them; before, they were in no tab.
- The period's **log** below, newest first, one line per contact (full firm name and note on hover); a row opens the firm.
- The CRM Reached button logs no channel: such a row counts as a call.

## v2.1.50 — 2026-12-15

ALLEX dashboard v2.1.65, deployed 15.12.2026 as Fly v156: v2.1.49 plus Roman's fixes of 15.12 evening. Shipped files hash-checked on the box; data gate on a live copy identical before and after.

### ALLEX — Who to reach and editing on Actionable and CRM
- **No block-wide link on hover**: the fold wrapper of Approach, Segment and role and Who to reach used the class of the small Fold button, so the whole block turned small, grey and underlined on hover and the edit underline of a field disappeared. The wrapper is now its own class; the button rule is scoped to buttons.
- **Editable as on Enriched**: owner and share, owner age, staff, revenue (Actionable), phone and mail open an input on click; ownership follows the typed owner (a person = Family, a company = Holding or Group).

### ALLEX — Actionable
- **Out** next to Dig deeper (key o), with the out reason; Out again or Undo brings the firm back with its Call or Mail.
- **EBITDA filter** next to Staff on every stage: under 0.5, 0.5 to 1, 1 to 3, 3 to 5, over 5 M€, unknown; the band the Size block shows.
- **Hover on Revenue and EBITDA** (Actionable and Enriched): the register's filed years (up to 3: staff, revenue, EBITDA, equity, balance sheet), its estimate, or the calculation of an assumed EBITDA ("18 staff × 225 k€ = 4.0 M€ revenue; × 8% margin = 0.32 M€").
- **Thesis fit** first on the Segment and role line on Enriched, Actionable and CRM (on Enriched it sat at the bottom, on Actionable it was missing).

## v2.1.49 — 2026-12-15

ALLEX dashboard v2.1.64, deployed 15.12.2026 as Fly v155: v2.1.48 (contact job on Fly; its web search stays off until a search key is set on Fly) plus the screen fixes below. Same day on live: smtonline.de, kroener-medical.de and sani-rd.de set Out as already approached, reason in Notes, backup taken first. Roman 15.12: "look at the priority button ... SHOW THE APPROACH PROOF".

### ALLEX — Priority buttons
- **No wrap, no clip**: the buttons never break inside; with the site hidden the Priority row spans the record width (it was about 190 px for 220 px of buttons, and the fixed 22 px height clipped "1 Platform").

### ALLEX — the approach proof on every record
- **Approach section** at the top of Long list, Enriched, Actionable and CRM: one row per event (date, what, sources after a middot); the same letter from ALLEX, longlist v3 and tracker v6 is one row; a linked firm gets a lead row ("mts (mts-ffm.de), same address") with its proof below; undated flags fold into one Status row, tags into one No proof row; oldest first, as the Log; 4 rows, then Show all.
- **Header chip** in the label + value form of its neighbours: "Approached Phase 1, blocked", "Approached Linked firm, blocked", "Approached Phase 1, recontact allowed", "Approached Phase 2", "Approach To check"; red only when it blocks.
- **Phase 2 logins** get the safe lines only (that and when a contact happened), also when there is none.

### ALLEX — record and list (Roman 15.12, before the deploy)
- **Segment and role on every stage**: Enriched, Actionable and CRM carry the Long list editor (category, segment, role, role 2, customer), folded to one line ("MIT · SER + DST · Hospital, Practice") with Change / Fold; a change saves through the same rules as on the Long list.
- **Fold Approach, Segment and role, Who to reach** (Roman 15.12): each folds to one line ("6 lines, 10.06.2025 to 15.12.2026", "Linked firm: mts (mts-ffm.de), same address", "Malte Schneider, Managing director · +49 ..."); the choice holds for every firm and after a reload. CRM's contact block now has the Who to reach heading.
- **Owner age** on Actionable and CRM (editable, as on Enriched).
- **EBITDA assumed**: "About 0.14 M€, assumed"; the basis (staff × 225 k€ × 8% margin) is the hover.
- **Filters**: Staff in brackets (up to 5, 6 to 19, 20 to 50, 51 to 100, 101 to 200, over 200, unknown) replaces the size filter (Platform 20 to 150 was too wide); Call or mail on Enriched, Actionable and CRM. The Size chip on the record is unchanged.

### ALLEX — town names
- German towns of more than one word are no longer cut: "09356 St. Egidien" (was "St"), "Bad Homburg", "Frankfurt am Main", "Mülheim an der Ruhr", "Halle (Saale)". On the live copy 25 of 3,145 impressum texts parse differently, 24 now right.

## v2.1.48 — 2026-12-15

ALLEX dashboard v2.1.63 (no screen change; built on v2.1.46). Roman 15.12: "personal mail: do 1 to 3".

### ALLEX — the contact job runs on Fly
- **Runner on Fly**: supervisord program `contact-job` (`contact_job.py --serve`): every 10 minutes, panel requests ("Find a direct contact") become jobs and at most 10 queued firms are researched; one runner at a time (lock file next to the DB); mail server checks stay under 30 an hour so the Fly IP stays off block lists.
- **Queue a whole stage**: `python -m src.pipeline.contact_job --db /data/pipeline.db --queue-stage enrich` queues every Enriched firm with a person and no best route yet (wrong websites and firms without a person are left out).
- **Address format from a web search**: when the site shows no personal address, one search for "@domain" reads other people's addresses at the firm (a name beside the address decides the format, else its shape: m.weber = f.last); the mail server check then tries that format first. Needs SERPER_API_KEY in the Fly secrets, like the profile search.

## v2.1.46 — 2026-12-15

ALLEX dashboard v2.1.62, deployed 15.12.2026 as Fly v154 with `/data/approach_master.csv` (build of 14:03, 1,510 firms). Roman 15.12: "ONE MASTER FILE for duplication / already approached check ... I will not accept one single more mistake of already approached."

### ALLEX — approach master
- **One master file** `data/approach_master.csv` (Fly: `/data/approach_master.csv`), built by `tools/approach_master_build.py` from every proof source of Phase 1 and Phase 2: the letter sheets Sent_BA1-7 and Sent_BA8, Flo's tracker (Serienbriefe: dates, CRM status, the March and September 2026 mail waves, register number, owner), the BA9/BA10 mail list, the mailbox scan, HubSpot engagements, the vMaster Targets, the ALLEX outreach fields and contact log, the dealroom deals, deals.md and the 3_Targets deal folders, every mail in Roman's two mailboxes since 01.01.2025 (Microsoft Graph, read live at each build: 9,305 messages on 15.12) and Roman's recontact marks (`data/approach_manual.csv`). Build of 15.12: 1,505 firms, 894 with proof, 611 tag only.
- **One check** `tools/approach_check.py` (domains, names, a list file or sheet, or `--sweep` of every firm in active work) and `src/pipeline/approach.py` behind it: matches on domain, company name, register number, address and owners; a one-word name or owner company needs a second key (postcode region or the word in both domains). A batch tag alone is "check", never proof (rule of 11.12). A missing or unreadable master never stops ALLEX: the live fields still decide and a toast says the master is missing.
- **Every panel shows the verdict** (Long list, Enriched, Actionable, CRM): Already approached / Linked firm approached / Approach to check, the first proof on the chip, every proof on hover; a Phase 2 login sees only that and when a contact happened (no stage, deal, LOI, NDA or comment wording).
- **Guard**: Enrich, Call, Mail, Dig deeper and contact research are refused (409, with the proof) for firms approached before Phase 2 and for linked firms, unless Roman marked them for recontact; the batch edit refuses the whole batch. A firm contacted in Phase 2 (contact log, Phase 2 status) shows as approached and stays workable in the funnel.
- **Funnel**: a firm the master proves approached in Phase 1 counts as "Approached in Phase 1" (out of the funnel) like one with an ALLEX send date: 24 review-set firms on 15.12 (e.g. zimeda.de = zimeda.eu, letter 17.06.2025; drwmuellergmbh.de = med-geraete.de).

## v2.1.45 — 2026-12-15

ALLEX dashboard v2.1.61. Roman 14.12: "Checking the website should be just the beginning." Contact workflow rebuilt (`contact_job.py`); v2.1.43 is on dev (stage tabs), v2.1.44 stays free for the call-again branch.

### ALLEX — owner contact research
- **Whole site, not eight paths**: sitemaps (robots.txt, sitemap.xml, sitemap_index.xml, page-sitemap.xml, wp-sitemap.xml, nested), the home page's links, imprint, contact, team, about and management pages first, then jobs, press, news, downloads, partners and PDFs (price lists, brochures, certificates, read with `pypdf`). At most 45 pages a firm, half a second apart.
- **Mail links decoded**: `mailto:`, HTML entities, Cloudflare-protected addresses, "(at)", "[at]", "at ... dot".
- **Second route**: other managing directors and owners (ALLEX and the imprint) are searched too; a firm without a person in ALLEX is searched under the people its imprint names.
- **Direct dial** (bug: 41 of 48 live "direct" numbers were wrong): a number counts as the person's own line only if it is a valid number of the firm's country, follows the person's full name with a phone cue, has nobody else named in between, sits above the firm's address, and is not the switchboard, a fax, a date, a tax, customs or register id, or a foreign sister firm's number. Two numbers run together are split. A mobile in the firm's contact block is shown as the firm mobile; an assistant with a number is kept.
- **Mail server check**: why it never found anything: nothing on Fly ran the job (panel requests never became jobs), the batch of 12.12 ran from a PC where port 25 is refused, and Microsoft 365's "unknown recipient" answer was read as a block. All three fixed in code; from Fly the check tells real from invented addresses at 9 of 14 call-list mail servers (4 accept anything, 1 timed out). An address it cannot confirm is never shown as found: "Guess, not tested" or "Guess, not verifiable (catch-all)".
- **Public profiles**: exact-phrase search for LinkedIn, XING and other public pages behind a provider switch (Brave or Serper), OFF until Roman sets a key. A hit needs the full name and the firm in the snippet; it is labelled "LinkedIn profile, from search snippet, not opened".
- **Best route per firm** (`contact_route`): Own line and email, Own email, Own line, Firm mobile, Second MD's email, Profile only, Switchboard only, No route found. A "Best route" row on the Enriched and Actionable panels with what backs it; the Mail row shows the job's own address and "Who to reach" the person it found when ALLEX had none.
- **Every phone and mail says what it is** (Roman 15.12: "we absolutely cannot have mistakes; if unconfirmed we should add that"): Enriched, Actionable and CRM panels tag each number (switchboard / personal line beside the name on the firm's site / entered by Roman or Chris / unconfirmed: imported / unconfirmed: marked direct by the old check) and each address (function inbox / broken, do not use / personal with its source: found on the firm's site, confirmed by the mail server, entered by a person, from the imprint, or unconfirmed: imported). The source of a typed value comes from the change log (`contact_prov`). On the 123 firms set to Call or Mail on 15.12: 22 numbers read "direct" (re-read on their pages: 1 right, 19 wrong, 1 not reachable), now all tagged unconfirmed until the relabel runs; 88 addresses are function inboxes, 1 is broken (nospam), 6 are personal (1 entered by Roman, 5 imported, unconfirmed).
- **Real data, 15.12** (read-only copy of live): the 48 "direct" numbers re-run: 7 right kept (2 of them two numbers joined, now split), 2 right own lines found instead of a colleague's, 36 wrong dropped, 3 unclear left as switchboard, none wrong. The 45 call-list firms: all 11 own addresses the hand research found on the sites, tbs.de's own line, no wrong direct number; new: Josef Helm's mobile at novomed.at.
- **Relabel the 48 live rows**: `scripts/relabel_contact_phones.py` lists the change per row (dry run); it writes only on Roman's go, with a backup. It never overwrites a value the register rematch of 14.12 wrote last (20 of the 48: kept, listed to check by hand; 15 of them are wrong on their pages and stay tagged "unconfirmed" in the panel). Dry run on the live copy of 15.12 01:44: 24 rows to change, 3 kept direct, 1 page unreadable.
- **Wrong website**: a firm flagged "Wrong website" (maerz.de is the fashion firm MAERZ Muenchen KG) is never researched, queued or written.
- Dry run on any list of firms: `python -m src.pipeline.contact_job --db PATH --dry-run --domains ...` (read-only, no mail server check, no paid search).

## v2.1.43 — 2026-12-15

ALLEX dashboard v2.1.59.

### ALLEX — stage tabs (Roman 15.12)
- **Tabs read "to do / reached the stage"**: Long list 568 / 1,700 (every funnel firm starts there), Enriched 7 / 129, Actionable 122 / 122 on all batches. Before, the second number was "decided there" and matched nothing on screen.
- **Dig deeper counts as to do at Enriched**: it is not done until Call, Mail or Out. The box reads "Not decided or Dig deeper".
- **No "151 approached in Phase 1" line under the tabs**; the list "Approached in Phase 1 (n)" under the Long list stays.
- **Dig deeper question**: the field is empty with a prompt when nobody typed a question; the placeholder "What to find out before the call" or a suggestion's reason is no longer stored as the question.

## v2.1.42 — 2026-12-14

ALLEX dashboard v2.1.58.

### ALLEX — priority and flags (Roman 14.12)
- **Priority can be changed at Enriched and Actionable**: a row 1 Platform / 2 Add-on / 3 Review on the panel writes `prio_v2` by hand (logged, undo with u). Both lists are grouped by it; a firm just changed keeps its place until the next firm is opened. Sort by research fit or name drops the groups.
- **Filter by the flags under the firm's name**: Size (too small, add-on, platform, too large, unknown), Ownership and Contact in the Filter menu, each with its count. The old "Flags" filter holds the classifier's notes and is called "Site flags" now.
- A priority never reopens a firm someone set Out (the server refuses it), never claims the segment and role codes, and its undo touches nothing else.
- The filter menu follows the stage (it kept the counts of the stage it was opened on); RD / CS are no longer cut off on Long list.

### ALLEX — owner type
- **Foreign owners are companies, not family** (bug): A/S, S.A.S, B.V., Limited, LLC, S.R.L., GbR, Stiftung (also Familienstiftung, Privatstiftung) and the long form of GmbH are read as company names (`p2IsCompany`); surnames like Sas or Böse stay people. Six firms on Long list, Out or undecided had shown "Family" (for example Wassenburg Medical B.V.); no Enriched firm was affected.
- **Data** (no code): 567 firm names from the Impressum replace page titles and domains on the rest of the list, 938 Impressum links, missing managing directors, phone, mail, address and register numbers.

## v2.1.41 — 2026-12-14

ALLEX dashboard v2.1.57. Roman's review of 14.12: the panel has to answer three things at Enriched: which company is it, who owns it, how large is it. Data fixes and panel in one release.

### ALLEX — company, owner, size
- **Firm names** (bug): web discovery had stored the last piece of the page title as the firm ("bundesweit" for system-helden Systemhaus GmbH), the register was searched for that word and the firm stood as "not found" for good. New `src/pipeline/imprint.py` reads every firm's Impressum (name, address, register number, managing director, phone, mail). The title is the registered company, also behind a brand ("Distler" is KESSEL medintim GmbH); a typed name stays.
- **Register match** (bug): matching by register number, name and place, with the exact evidence needed per case (`register_job.match_company`); wrong matches are taken back (`audit_matches`), an unanswered call is no longer stored as "not found", a firm is searched again when a better name is known.
- **Owners** (bug): the person behind a holding is looked up by the owner's register id, not by a similar name (Demant A/S had become "Christian Demant"); in a KG the owner is who holds the capital, never the general partner; all shareholders are kept with share and age.
- **Figures**: the company record (staff, revenue, the register's revenue and EBITDA estimate with range and confidence) is pulled for every matched firm in the funnel that was never asked; answers paid for earlier are stored without a new call.
- **Enriched panel** in four sections, each saying what is missing: Company (Impressum, register entry, address), Owner (type, shareholders two levels up, age, managing directors), Size (staff, revenue, EBITDA with their source, filed years), Contact. Every fact is editable; Actionable and CRM carry address and register entry too.
- **Owner list folds** to the main owner (open when it is short or the owner is still unknown).
- **Look up** next to a company in the owner list asks OpenRegister who owns it (`POST /api/owner-lookup`, about 10 credits, answers kept in `/data/openregister_cache.db`, at most 200 credits a day). A person with at least half of the firm becomes the owner; a typed owner and a firm marked group-owned stay. Needs the Fly secret `OPENREGISTER_API_KEY`; without it only answers paid for earlier come. Logged as `owner_lookup`.
- **Group-owned** firms (register look-through of 14.12, stop list) name the group and are suggested as Out, so are firms above 150 staff.
- **Copying out of the website pane** works (Ctrl+C); key `i` or a click on the Impressum name opens the Impressum in the pane with the company name marked.
- **EBITDA band** saves again (three of five choices were refused) and can be undone.

### ALLEX — Funnel analysis
- The stages are the tabs (Long list, Enriched, Actionable, CRM), then Reached, Meeting held, Offer sent, Hold, Lost; one table per Responsible with Out and Phase 1 beside it; the master import stays as one line. A test holds that every firm's analysis stage is its tab.

### Release
- `lead-pipeline/tools/data_gate.py`: share of firms with a hole or a wrong fact per check, run on a copy of the live database before and after a release.

## v2.1.40 — 2026-12-12

ALLEX dashboard v2.1.56. Roman's three follow-ups after v2.1.39 (Impressum click, Phase 1 link, panel polish), the panel strings through the writing review and three screenshots through the aesthetic review and the design critic.

### ALLEX — Phase 2 funnel
- **Site copy links follow the page's scheme** (bug): Fly ends TLS before Caddy, so the proxied copy's links were rewritten to `http://` on an https page and the browser blocked the Impressum click as mixed content. The prefix now takes `Fly-Forwarded-Proto` or `X-Forwarded-Proto` and always spells the scheme out (the copy carries the firm's `<base href>`, so a scheme-relative link would take the firm site's scheme). Test: rewritten anchors never start with `http://` on an https page, also for an http firm site.
- **Line under the stage tabs** is the Phase 1 link only ("139 approached in Phase 1" opens the Phase 1 list under the Long list); the firm total is gone.
- **Panel reads as a CRM record**: facts capitalised (Unknown, None, No match), no owner-age chip (the age is a row), the staff flag only when the register has no staff, the contact search block and the Direct contact row drop out once a phone or mail is found, phone grouped ("+49 941 788 6215"), suggestion reasons as prose ("owner aged 59, family-owned, phone known"), "Long list" everywhere, toasts and placeholders reworded ("Note on this call"). One accent: a good fact is bold, not green; ownership chips carry no fill.
- **CRM panel** gets the head with city and flag row, then a facts grid (Contact, Responsible, Phone, Mail when known, Owner, Staff, Thesis fit) above Log and Notes; the contact's number is no longer repeated in the Contact row.
- **Site hidden**: the facts sit in two label and value columns, the decide block keeps a reading width (640 px), the record has room at the bottom.

## v2.1.39 — 2026-12-12

ALLEX dashboard v2.1.55. Polish round after Roman's first look at v2.1.38 (comments C1 to C7 and his four annotations of 12.12; review and spec in `.active/allex-phase2-design/POLISH-REVIEW-20261212.md` and `SPEC-20261212.md`). First deploy of the 11.12 review fixes from the shared tree as well (idempotent contact log, guarded undo, PATCH in one write transaction, site proxy stays on the firm's domain).

### ALLEX — Phase 2 funnel
- **One type scale** (C1, C2): stage tabs show open and done in one size and weight with thousands separators ("479 / 1,232", hover: "479 open, 1,232 done"); the panel uses 17 px for the name, 13 px for every fact, verdict, flag and suggestion, 12 px for labels and the footer; no 15 px or 12 px body text.
- **Back a stage** (C3): every panel footer is one row of buttons, first the way back: Enriched "Back to Longlist" (the decision opens again), Actionable "Back to Enriched" (the channel is cleared), CRM "Back to Actionable" (the one logged result is undone); key Backspace. Undo, Hide site, Evidence, Funnel, Dig deeper and Draft mail follow.
- **Result buttons of one width** (C4): Mail sent and Bounced share the row equally, so do Long list / Enrich / Out and the CRM steps.
- **Responsible** (C5, C7): a facts row RD / CS under Revenue on every panel (column `target_owner`), the floating "Target owner" select and the "By Roman Chris" footer switch are gone; the Actionable log's "by" follows the row. A "Responsible" filter (RD / CS / Not set) in the filter row.
- **Rail** (C6): Funnel, Fit rules, Funnel analysis (its own item, opens the matrix directly), Phase 1 (one item holding the 2025 pages: Lead list, Batch overview, Letter review, Export, Follow-up, Drop-off, Change log, Batch funnel, Cohorts, Classes, Bottlenecks, Map, English labels). Phase 2 logins see the first three.
- **Batches** (C7): picker labels carry the owner ("vMaster (Roman)", "vMaster-CALIB (Roman, calibration)", "vMaster-CS (Chris)"); the 14 "Master import" rows of 11.12 join vMaster (data update on Fly after a backup; `import_master` creates into vMaster from now on).
- **Funnel analysis reads the funnel's stages** (ALLEX decisions through the same rules as the tabs: Long list = in the funnel and not Out, Reviewed = Enrich, Enriched = Enrich with the register pulled, Actionable = Call or Mail, later stages = Phase 2 contacts); the master import of 11.12 stays visible as one line ("Master 11.12: 1,755 / 772 / 139 / 136 / 15"). Out = ALLEX Out.
- **Stage count lines**: Longlist with the box unticked shows "n Long list, m Enrich, k Out"; Enriched shows "Waiting for the register: n".
- **No-match firm**: the Enriched facts grid shows Staff, Revenue, EBITDA band, Responsible and Address only; Register history appears with the first event; the Direct contact row only when a person is known.
- **Copy**: suggestions read "Suggested: Dig deeper (no owner in the register)" in two lines, never cut; no "No phone or mail" suggestion (the contact job's problem); "Find a direct contact"; "Holding (owner unknown)"; "Out reason"; "Next step"; "Approached in Phase 1 (139)" without a dot; the panel name never carries a page-title tail and stops at 60 characters.
- **Phone kind**: column `owner_phone_kind` (direct / switchboard) written by the contact job and shown after the number.

---

## v2.1.38 — 2026-12-11

ALLEX dashboard v2.1.54. Roman's funnel fixes of 11.12 (evening). Code only; the master import ran on Fly earlier the same day (backup `/data/pipeline-backup-2026-12-11-premaster.db`).

### ALLEX — Phase 2 funnel
- **All batches**: the batch dropdown offers "All batches" (every review set together) above the single sets.
- **Each firm sits in exactly one stage**: Longlist holds every firm that did not go to Enrich (open, Long list, Out); Enriched the Enrich firms not yet decided Call / Mail; Actionable the Call / Mail firms without a Phase 2 contact; CRM the firms contacted in Phase 2.
- **Stage tabs read "<open> open · <done> done"** per batch: open = waiting for a decision at the stage, done = decided there (Longlist: Long list, Enrich or Out; Enriched: Call, Mail or Dig deeper; Actionable: a logged result; CRM: Lost or Deal). The "x of y reviewed" line and the "No firm in this stage." texts are gone.
- **"Not yet reviewed (n)" box** on Longlist (Enriched: "Not yet decided (n)"), ticked while open firms exist: unticked shows every firm of the stage with its decision word, clickable, decision changeable. The review list's filter controls are back behind Filter: segment, role, thesis fit, research fit, flags, outcome, source as multi-selects with counts, plus the sort (thesis then research fit, research fit, name) and Clear filters.
- **Phase 1 approached firms are out of the funnel** (no stage, no count): proof only, a sent letter date, a Phase 1 outreach status or the master's Approached = "Phase 1"; a batch tag alone (BA3, BA11) is not approached. **CRM = Phase 2 contacts only** (a logged call or mail, or a Phase 2 result status); vMaster-CALIB CRM reads 0. The Longlist head flags "Approached in Phase 1" only with proof, a bare tag reads "Phase 1 batch n, no sent record".
- **No register match**: a firm whose register pull found nothing shows that as one state (list word, a red flag first on the Enriched head) and keeps Call / Mail / Dig deeper / Out; never a column of Unknowns without a reason. Address reads "Unknown" when nothing is stored.
- **Funnel analysis is the first page of Review** (no rail item of its own; Review opens on it). Phase 2 logins: Review holds only the analysis and opens directly. Later stages (Letter sent, Contact made, Meeting held, Offer sent) show "% of previous" like the first five; "Target 5" is gone; narrow windows scroll instead of clipping.
- **Notes**: `manual_note` is authoritative once set, also when emptied (deleted text stays deleted after a reload); the stored review comment only seeds an unset note. Server keeps an emptied note as '' (not NULL).
- **Roman's points of the evening**: the batch picker takes one or more review sets (or all); the Longlist filters sit behind Filter as four dropdowns (thesis fit, research fit, outcome, register state) with "More filters" for segment, role, flags, source and sort; the four stage tabs have equal width; the firms approached in Phase 1 list on request under the Longlist ("Approached in Phase 1 (n) · show"); Enriched marks the firms that need manual work in the list ("No register match", "Holding, owner unknown") with a Register filter for them; **red flags are editable** per firm (Edit, one per line, column `red_flags`; the research list until edited); the website research's ownership verdict (subsidiary, group, listed, PE) counts for the suggestion ("Out: group-owned per the website") and the ownership flag; revenue reads "Not in the register", the EBITDA estimate shows one line only with register figures, no source subline, "Research verdict" instead of "Why it fits"; the fit rules page is bullets, the caps are named as master Prio rules, the Out reasons are the six current ones. **Actionable to CRM**: the channel is a Call / Mail switch on the panel, Dig deeper sends the firm back to Enriched with the question, the contact search sits under the person; after a result the CRM offers Reached / Meeting agreed / Meeting held / Financials received / Offer sent as the next step (the letter chain only for 2025 letters), Hold and Lost; a batch tag without a send date shows "Phase 1 batch n, no send record" instead of a sent letter.
- **Helper sentences removed**: the proxy banner, "Type what you know about this firm", "It is pulled automatically", the research-agent and register-pull narration, "Granola notes land here later", "Not recorded before this tool", "No firm is decided Call or Mail yet". Flags: "Ownership unknown" always on the row; "Same family as owner" matches any name token (Muster Anna = Anna Muster).

---

## v2.1.37 — 2026-12-11

ALLEX dashboard v2.1.53. First deploy of the v2.1.35 and v2.1.36 entries below as well. Code only: no data import, no write-back to the master; new columns are added empty on start.

### ALLEX — Funnel analysis (mock R5, Roman 11.12.2026)
- New rail item **Funnel analysis** (after the fit rules, Phase 2 logins too): stage strip All firms / Long list / Reviewed / Enriched / Actionable, then Letter sent / Contact made / Meeting held / Offer sent (Target 5); one role x segment matrix for the selected stage, each cell the count and "x% of n" of the previous stage, thesis fit 3/4 shading from the taxonomy matrix; owner switch All / Roman / Chris; Out, Hold, Lost, Approached in Phase 1 and the ALLEX firms outside the master as plain figures. Fixed 1040 px block, identical table size on every stage. A cell click opens those firms in the funnel.
- `db.import_master`: Phase 2 target master (copy) -> mirror columns `in_master`, `master_*` and `target_owner`; master rows ALLEX lacked become records (source `master import`). On the demo copy: 1,755 master rows = 1,741 matched + 13 created + 1 duplicate master row (werth-systems.com twice); 95 review-set firms are not in the master. Counts equal the master's KPI summary (1,755 / 772 / 139 / 23 / 15; Out 873, Hold 4, Lost 18, Phase 1 88).

### ALLEX — Phase 2 funnel screen (the approved mock R2 on live data, Roman 11.12.2026)
- **Funnel is the landing page** (rail: Funnel, (i) fit rules, Analyze, Map, then Phase I Review). Replaces the rejected four-step Taxonomy build (step tabs, sub-tabs, key legend, "Export to vMaster / all" are gone). Left: batch (review set) dropdown, Longlist / Enriched / Actionable / CRM with the firms waiting in each, firm list (name, codes, decision word). Middle: the website. Right: the stage's panel, decision at the bottom. Phase 2 logins (Chris) see the same funnel and the fit rules.
- **Longlist**: Category, Segment, Role, Role 2, Customer as one-line code buttons (no key hints), one Notes field, flag row (size, ownership from the website research), thesis and research fit with red flags; Long list / Enrich / Out with the Out reason.
- **Enriched**: city, region, source, Target owner (Roman / Chris, `target_owner`), flag row (size, ownership, owner age with succession at 60+, contact), staff, revenue, EBITDA band (estimate from revenue or staff x 225 k€ at an assumed 8 % margin, a pick is stored as `ebitda_band`), owner with an Ownership tree (owners and shares, people behind a holding, the part not listed), owner age and Family in strong green, managing director tagged "Is the owner" / "Same family as owner", phone, mail, "Find <name>'s own mail and phone" (stores `contact_research_at` / `_by` for the contact job), address, register, register history (empty until the register pull fills `register_events`), Notes, fit. Suggestion (extract2 rules: known group or PE Out, under 5 staff Out, research fit 1 Out, no owner or a holding Dig deeper, no contact Dig deeper, phone Call, else Mail) outlined, never a decision; Call / Mail (to Actionable), Dig deeper only when the data is not enough, Out with "Group or PE-owned" preselected for a known group or PE owner.
- **Actionable**: who to reach (managing director, else the owner), phone or mail first, notes; a result (Reached, No answer, Call back, Not interested; Mail sent, Bounced) writes a `contact_log` row and the outreach status and moves the firm to CRM; By Roman / Chris; Undo deletes the row and restores the status.
- **CRM**: per batch, grouped by status; the log (2025 letters, follow-ups, comment, every logged call or mail), Log a call or mail, next step and date (`next_step`, `next_step_at`), next-step-of-the-chain / Hold / Lost buttons (log row + status).
- **Roman's review 11.12 (15:4x)**: Longlist head has one fixed height (picks always start at the same y), no Phase I / MTI line, the 2025 letter only as an "Approached" flag. Enriched facts edit inline like a CRM (Staff, Revenue in M€ and year, Owner and share, Owner age, Managing director, Phone, Mail, Address; click, Enter or blur saves, Escape cancels; validated: numbers, age 18 to 100, share 0 to 100); a fact set by hand is marked "by hand" and recorded in `field_edits` (who, when) so the register pull keeps it; new column `revenue_year`. Register addresses display in title case with umlauts (Marienhuette -> Marienhütte, KOENIGS WUSTERHAUSEN -> Königs Wusterhausen; Neue, Feuerweg, Michael stay); stored values unchanged.
- **Website pane works like a browser**: every site loads through the server proxy (also sites that refuse framing), links within the site load in the pane, a back arrow and the current path sit in the site bar, Open follows the page, other sites and forms open in a new tab; no page picker.
- **Storage**: table `contact_log` (id, domain, at, by, channel, result, note), POST `/api/contact-log`, DELETE `/api/contact-log/<id>` (undo of the newest row); columns `next_step`, `next_step_at`, `contact_research_at`, `contact_research_by`, `target_owner`, `target_owner_src`, `ebitda_band`; `manual_note` is the one Notes field (prefilled with the master Notes); `outreach_status` validated (2025 chain plus noanswer, callback, mailsent, bounced). Phase 2 logins may write these funnel fields and the log, not the Phase I letter fields.
- **Master link**: `db.import_target_owners` (master Who RD / CS into `target_owner`, idempotent, never over an ALLEX pick); `db.master_writeback` (read-only diff of Funnel stage, Who, Notes for the Office-server write into the master).

## v2.1.35 — 2026-12-11 (shipped with v2.1.37)

### ALLEX — Out reasons and site pages in the Taxonomy view (ALLEX dashboard v2.1.51)
- **Out reasons: 6 instead of 20** (Roman 11.12.2026): Too small (under 5 staff), Group or PE-owned, Wrong business (not medtech, pharma, lab), Wrong customer (B2C, dental, vet), Abroad, No website or duplicate. Segment, role and customer already say what a firm does; the reason only says why it is out. The 20 older reasons stay stored as they are (no data change) and count as their group in the dropdown, the review and vMaster exports and the hard-reason prio rule; a pick or a PATCH with an older reason stores the group. Hard reasons (4 Out from the reason alone, for imported rows without an Out decision): the older hard values plus Group or PE-owned, Wrong customer and Abroad; "Operator" now falls under Wrong business, which is not hard (a pick in the view always sets Out, so nothing changes there).
- **Pages of a site**: the website bar gets "Pages (n)", the site's own pages from its homepage (Impressum, contact, about / team, services first; files, other sites, shop and account links left out). About a third of the sites block embedding and show as a static copy without scripts, where hamburger and dropdown menus never open, so subpages were out of reach; a pick loads the page in the frame (static copy or live site) and "Neu öffnen" follows it. Links a browser would read differently from the server (backslash, user info such as `evil.com\@firm.de`) are refused in the list and in the static copy's own links.

---

## v2.1.36 — 2026-12-11 (shipped with v2.1.37)

### ALLEX — Actionable step in the Taxonomy view (ALLEX dashboard v2.1.52)
- **One funnel, one screen** (Roman 11.12.2026): a funnel bar over the website shows every stage of the master with the firms at that stage (Long list, Reviewed, Actionable, Letter, follow-ups, Contact, Meeting, Financials, Offer, LOI, Deal; then Out, Hold, Lost). Long list opens the Review step, Reviewed opens the new Actionable step (`a` switches); contact data and outreach will open from their stages. The left list keeps its width in every step.
- **Actionable step**: the firms kept with Enrich and not yet approached (firms with a 2025 letter wait in the bar for the outreach step). List: Firm, Staff, Owner age, Next (your decision, or the suggestion dashed); click a header to sort; own filters (segment, thesis fit, research fit, staff size, owner age, owner type, suggestion, step). Right panel: a suggested next step with its reasons (Out for PE, group, under 5 staff or research fit 1; Dig deeper for an unknown owner, a company owner, or research fit 2 / 3+ red flags; Call for an owner 60+ with a phone; else Mail), then Staff, Revenue, Owner, Owner age (green at 60+) and type (Family green, Holding, PE), Contact (GF, phone from the register or the website, mail), Fit (thesis, research, red flags). One decision per firm: Call `c`, Mail `m` (both = stage Actionable plus the channel), Dig deeper `d` (stays Reviewed; type what to find, Enter; no paid lookup), Out `o` (Prio 4 Out with a reason). `r` opens the website research with red flags and quotes, all owners, people behind a holding, annual accounts and register purpose. Chris sees and uses it too.
- **Register sidecar**: `/data/review_register.json` from the enrichment session is read like `review_research.json`; financials show only for firms whose owner check is `interesting`.
- **Stage Reviewed**: the funnel follows the master's 13 stages; any review outcome means Reviewed; Actionable is set by hand only (no longer derived from Prio 1/2 + owner + 5 staff).
- **vMaster export**: an Out firm exports as stage Reviewed with Prio 4 Out (the master's convention; its KPI rows drop Prio 4 Out); new columns Staff, Revenue (M EUR), Owner, Channel, Next step (appended).
- `merge_fly_db.py` carries the Actionable step when Fly's `act_set_at` is newer.

---

## v2.1.34 — 2026-12-10

### ALLEX — Phase 2-only logins (ALLEX dashboard v2.1.50)
- **Chris sees the Taxonomy view only** (Roman 10.12.2026): every login not in `ALLEX_PHASE1_USERS` (`suite/fly.toml`, `roman,team`) gets Review > Taxonomy and nothing else: no Lead-Liste, Batch-Übersicht, Review queue, Export, Follow-Up, Drop-Off, Änderungslog, Auswertung, Karte or suite links. Local runs without a login keep the full dashboard.
- **Enforced on the server, not only hidden**: the page and `/api/data` carry only firms in a review set (1,334 of 3,561 on 10.12), with the fields the Taxonomy view reads plus GF contact data and the scraped-text excerpt; letter drafts, the Serienbrief template, HubSpot ids, notes and the Phase 1 aggregates stay on the server. Change log, lead list and Briefmarken exports, batch editing and every POST action answer 403; PATCH accepts only taxonomy fields of review-set firms. `GET /api/me` returns the scope.
- **Page embedding fix (older bug)**: record values are escaped (`<` as `\u003c`) before they go into the page's inline script, and the data goes in last, so a review comment like `</script>...` can no longer run script in another user's page.

---

## v2.1.33 — 2026-12-10

### ALLEX — the suite login is the actor (ALLEX dashboard v2.1.49)
- **Actor from the login**: record PATCH and batch-send take the actor from `X-Remote-User` (Caddy basic auth) instead of the browser's stored choice, which defaulted to `roman`; local runs without Caddy keep the client value. `GET /api/me` returns the login; the sidebar avatar shows it (CS for Chris) and the Roman/Flo toggle only works locally.
- **Taxonomy set-by**: a person's v2 decision stores their login in `taxo2_set_by` (`chris`, `roman`, `team`) instead of always `roman`, so the vMaster export "Set by" names who decided. Every person's decision stays protected from the v2 CSV and vMaster ingests (`is_human_set`, `SQL_NOT_HUMAN_SET`); `merge_fly_db.py` counts all of them. Undo may restore another person's set-by.
- **Activity log**: names from a label map (Chris, Team, ...) instead of everything non-Flo shown as Roman; "Nur manuell" now covers every person, not only `roman`.

### Suite
- `AUTH_FLORIAN_HASH` secret removed (no deployable branch references it any more).

---

## v2.1.32 — 2026-12-10

### ALLEX — taxonomy review: Category MTI / Hygiene / Other
- **Category pills on the Segment line** of the taxonomy review card: outline = derived from the segment (OTH = Other, rest = MTI), filled = picked by hand. Key `h` sets Hygiene, a second `h` clears back to derived; undo covers it. No new row on the card.
- **Backend**: new column `category` (NULL = derived), PATCH validates against `taxonomy_v2.json` `categories` and stamps `taxo_set_by=manual`; batch PATCH refuses it; v2 axes, prio and `taxo2_set_by` untouched.
- **Exports and merge**: vMaster export gets `Category` as last column (effective value), review export uses the stored value first; `merge_fly_db.py` carries `category` in REVIEW_FIELDS.
- ALLEX dashboard v2.1.48.

---

## v2.1.31 — 2026-12-10

### Suite — logins: Chris on ALLEX only, Flo revoked
- **`chris` login** (Christoph): Caddy basic-auth user (`AUTH_CHRIS_HASH`), cockpit user `cs` in new team `allex` (allex:rw). Caddy redirects every path outside `/allex/*`, `/shared.css`, `/favicon.ico` to `/allex/`; `/deals/` stays gated by cockpit authz.
- **`florian` revoked**: Caddy user removed (the unused `AUTH_FLORIAN_HASH` secret stayed until v2.1.33, so a deploy from an older branch could not crash Caddy); `_CADDY_USER_MAP` fallback gone; `ff` and `fc-agent` Bearer tokens revoked; `ff` removed from `md`.
- **Cockpit**: `PATCH /api/admin/user/{uid}` takes `revoke_token: true`; an offboarded (revoked) user never gets the legacy owner fail-open; `ff` no longer a hard-coded legacy owner, `ff`/`fc-agent` out of the `cockpit.py token` principals; boardroom drops the `florian` map entry and the `ff` bootstrap row. 5 new access tests.
- **ALLEX site proxy (SSRF)**: page fetches, redirect hops and the headless browser accept web ports 80/443 only, so a DNS-rebinding domain can no longer reach the suite modules on 8080-8085 from an ALLEX login; the final URL after Chromium redirects is checked too (page.route never sees redirect hops).
- **Boardroom**: on Fly, `GET /` and dated week pages refuse a request without X-Remote-User (403) instead of serving the admin draft.

---

## v2.1.30 — 2026-12-09

### ALLEX — Phase 2 on Fly: M39 to M42 in the image, Phase 2 master round trip
- **M39 MTI profile** (`profiles/mti_germany.json`, `classify --profile mti`): A / B / C / E / D letters plus sectors on `klass_mti`, `mti_sector`, `klass_mti_reason`, `mti_keyword_hit`; dashboard BA-Prep MTI section and Lead-Liste MTI columns. Spec `lead-pipeline/ai/PLAN-M39.md`.
- **M40 research fact layer** (`src/research/`, own `data/research.db`): `crawl`, `extract`, `avenues` (`profiles/mti_avenues_v2.json`), thesis fit (`tools/fit_score.py`); joined read-only into the review view. Spec `ai/PLAN-M40.md`.
- **M41 Taxonomy review view** (Review > Taxonomy, `#taxonomy`): review sets on `company_records` (`review_set`, `klass_taxo`, `prio_taxo`, `review_decision`, `out_reason`, `review_comment`), `ingest-discovery`, one-firm card with the website beside it, keys, undo, server-side outcome rules, site proxy for sites that refuse framing, `export-review`. Was a live code patch on the Fly machine since 09.12 morning; now in the image. Spec `ai/PLAN-M41.md`.
- **Phase 2 master round trip**: `ingest-vmaster --csv` tags the vMaster rows as set vMaster; `export-vmaster --set --out <xlsx|csv> [--all]` and `GET /api/export-vmaster?set=` ("Export to vMaster" in the Taxonomy queue head) write Roman's decisions in the Phase 2 master's columns (Domain, Name, Segment, Role, Role 2, Customer, Prio, Funnel stage, Review decision, Out reason, Comment, Set by, Set at).
- **Fly merge**: `scripts/merge_fly_db.py --fly <pulled db> [--apply]` merges Fly's live review DB into the local Phase 1 master (Fly-newer review and v2 edits win, Fly-only activity_log rows copied; report first). Procedure in `lead-pipeline/OPERATOR_RUNBOOK.md` sections 3, 4, 4b.

### ALLEX — M42: taxonomy v2 in the Taxonomy review view
- Two axes per firm: Segment (POC, MIT, FIT, DEV, OTH) x Role (OEM, ASM, CDM, DST, SER), optional Role 2, Customer chips; prio_v2 from the Role x Segment matrix (20-staff platform rule, soft flags cap at 3 Review), recomputed on every human change unless set by hand. Config `lead-pipeline/profiles/taxonomy_v2.json`.
- `pipeline.py ingest-taxo-v2 --csv <csv> [--set NAME] [--dry-run]`: M40 v2 CSV, v1 code mapping as fallback, rows set by Roman never overwritten.
- Review view: keys 1-5 segment, 6-0 role, Shift+6-0 Role 2, Shift+1-4 prio; quotes, flags, cell and prio on the card; queue sorted by prio then fit; filters segment, role, prio, flag.
- `export-review`: second sheet "Taxonomy v2" (Domain, Name, Segment, Role, Role 2, Customer, Prio, Review, Review comment, Set by).

---

## v2.1.29 — 2026-07-22

### Cockpit — calendar module goes live + two pre-deploy fixes
- **Calendar module deployed** — week-grid view, Me/Team scope, connect flow.
  Azure app (`COCKPIT_GRAPH_*`) was already live + admin-consented; this ships
  the cockpit UI/endpoints that use it. Migration 14 (`users.calendar_upn`,
  idempotent) runs on startup.
- **Fix (found pre-deploy, real Graph):** all-day events were parsed from a
  `start.date` field the live API never sends (it sends `dateTime` even for
  all-day), so every OOO/holiday/multi-day block silently vanished. Now falls
  back to `dateTime`.
- **Fix (permissions, found by Roman): standalone-task leak.** Tasks with no
  workstream had no team assignment to gate them and bypassed the visibility
  filter — a non-admin saw ALL founders' loose fundraising/investor tasks
  (Strada, escrow, FDD). Now a non-admin sees a standalone task only if they
  created it or own it. Applied to `/api/state` + `/api/export`.
- Follow-up deploy 23.07 (Fly v119): quick-add and the task drawer hide done or past-deadline deliverables (c953ee2).

### Not live: Cockpit WS4a, per-task model tier (on dev only)
Committed on dev under this version number on 22.07. Migration 16 reached the live DB (`tasks.model` exists on Fly, checked 10.12.2026), but the code is not in the live image: live is built from the prod branch, which never had it.
- **`model` field on tasks** (sonnet/haiku/opus/fable, DEFAULT sonnet): the
  runner reads `task.model` and spawns the executing subagent on that tier.
  `sonnet` = default/mechanical; `haiku` = bulk fan-out; `opus`/`fable` =
  deal-judgment (analysis/negotiation/legal/investor-grade).
- Server validates on enqueue (422 on unknown tier); queue endpoint returns
  `model` field per task; migration 16 (additive ALTER TABLE ADD COLUMN).
- Plugin: `cockpit_client.py add --model <tier>` argument; loop.md + run.md
  updated with model-aware execution routing (plugin v0.7.0 — distribution
  pending per convention).
- SPEC-agentic-workflow.md §3a updated; cockpit CLAUDE.md schema docs updated.

---

## v2.1.28 — 2026-07-15

### Cockpit — multi-user personal cockpit (Anton onboarding)
- **Identity = login**: sidebar shows the logged-in principal; non-admins are
  always themselves — the Roman/Flo person flip is gone for team members.
  Person switch (view-as lens) is now admin-only.
- **People directory**: `/api/state` carries `users` + `lanes`; every owner
  picker, person column and meeting column renders from it (me-first).
  Onboarding a member = data rows, no code change.
- **Agent privacy, server-enforced**: non-admin humans receive only the agent
  workflows they created + their own lane's learnings. Admins keep the full
  picture; Agents-view lane bar is admin-only and data-driven.
- **Meeting view multi-user**: N person columns from the viewer's team-visible
  scope (daily standup surface for Roman/Flo/Anton).
- Admin API: `POST /api/admin/user` accepts `role=agent` + `represents`
  (new runner lanes); `PATCH /api/admin/user/{uid}` supports name/initials.
- Data (post-deploy): `team` user → Anton (AN); team perms +`week` +`agents`;
  agent user `ac-agent` (represents `team`) for Anton's runner lane.
- Deployed from `prod/team-login-2026-07-15` (a4c4e1d) — dev's un-signed-off
  calendar module stays out of prod.

---

## v2.1.27 + team-login — 2026-07-15 (config-only cherry-pick deploy)

Deployed from `prod/team-login-2026-07-15` (= v109 commit 36b19cc + cherry-pick
b8d1a4f) — NOT a dev merge; all post-07-08 dev work (calendar module, dealroom
v2, boardroom ACT1) remains unshipped pending sign-off.

### Suite (Caddy)
- **`team` basic-auth user** (`AUTH_TEAM_HASH` Fly secret) — third suite login
  for team@repuro.de. Cockpit principal `team` via teams layer: workstreams rw
  (M&A + Standalone only; Holding workstreams assigned to `md` = hidden),
  overview/timeline ro, allex rw, dealroom ro. New space `s-3 Standalone`.
- **Security**: `/allex/` + `/deals/` reverse_proxy now overwrite
  `X-Remote-User` (client-set header could impersonate an owner once a backend
  trusts it — dealroom v2 owner-gating). `team` is 403'd from `/investor/` at
  the proxy (boardroom serves the admin draft view to any non-investor
  identity — needs a proper fix before a 4th login).
- Incident note: first attempt deployed from master (v2.1.24) and transiently
  rolled back the investor-room week lifecycle for ~25 min (00:30 CET);
  repaired by the cherry-pick deploy above. Root cause: prod had been deployed
  from dev on 07-08 (v107–v109) without merging master — master is stale.

---

## v2.1.27 — 2026-07-08

### Investor Room — week lifecycle v2 (Roman's model: static dated weeks + dynamic draft)
- **Dated snapshot URLs**: published weeks live at `/investor/<YYMMDD>`
  (`/investor/260702`); `GET /{ref_date}` route, legacy `?week=` still works.
- **Universal week switcher** — SAME control for investor and admin on all
  published/archived/holding views (server-rendered, English date labels,
  `(live)` marker); investors self-serve navigate the archive. Holding page
  now carries the switcher instead of dead-ending.
- **Week-scoped inline edits**: publish freezes edits into the snapshot and
  CLEARS the live table — next week's draft starts clean from templates
  (kills the 02/07-edits-override-07/07 bug class).
- **Draft toolbar**: shows "Investors see: <week|NOTHING (holding page)>";
  switcher options server-rendered; navigation made RELATIVE (`./260702`) —
  the old `location='/?week='` landed on the suite landing page behind the
  `/investor` Caddy prefix.
- Tests: +8 lifecycle tests (40 green in test_investor_view.py).
- Prod data: cleared the 4 stale 02-Jul inline edits from the live draft
  (preserved inside the 2026-07-02 publication).

## v2.1.26 — 2026-07-08

### Investor Room — draft/publish workflow + 07-Jul weekly content (aef2c61)
- Auth-aware `GET /`: admin sees the live draft with a toolbar
  (publish/unpublish/week selector); the investor user sees the published
  snapshot or a holding page. Publish snapshots templates + inline edits
  into a publication row (denylist scan, auto-archive of the previous week);
  frozen edits injected as `__FROZEN_EDITS` — published pages make no live
  API calls. Schema v3 migration; 33 new tests.
- Weekly content 07 Jul 2026 (Fox/Mantis DD status, Mouse LOI, decisions).
- Volume check before this deploy: investor.db live with data
  (WAL-persisted inline edits), served by prod, litestream-replicated since
  v2.1.22 — investor mode needed no infra change, code ships with the image.

### Suite — Research module (static)
- `/research/` static route (Caddy `file_server`, no-cache) serving
  `suite/static/research/` — first artifact: Com2Med ownership map.
  Behind suite basic auth; investor user remains confined to `/investor/*`.
- Landing page card added.

## v2.1.25 — 2026-07-08

### Cockpit — meeting/overview content rules + interaction bug fixes (suite-fix batch)
- **Meeting/Week views exclude agent tasks** (`execution === "agent"`): agent
  work lives in the Agents view; Meeting daily/weekly and My Week person lists
  show human tasks only.
- **Agent Queue respec** → "Agents — waiting on you": shows only agent tasks
  in review or blocked with a question (up to 5), instead of suggested queue
  candidates. Blocked = amber "Waiting on your answer", in review = red
  "Needs review".
- **Date-ascending sort** in Meeting + My Week lists (decisions, waiting,
  due-today, per-deliverable and standalone tasks): earlier dates on top,
  undated last.
- **+1d silent failure fixed — two root causes**: (1) `addDays()` formatted
  via `toISOString()` (UTC): east of UTC the +1 day collapsed back to the
  same date — a deterministic no-op in Berlin; now formats local
  (`localISO`, also applied to the last-Monday cutoff in Meeting).
  (2) Stale-version 409 after reorders (reorder bumps every task's version
  server-side) reverted the bump silently; quick actions (due bump,
  checkmark, waiting chips) now retry once with the server's current version
  read from the 409 body (`detail.current.version` — wire shape verified
  live). Rich editor saves deliberately do NOT auto-retry: that would
  silently clobber a concurrent edit (Flo/agent) — they keep the conflict
  toast + reload.
- **Task reorder sticks**: optimistic `sortOrder` stamping + immediate
  rerender (no snap-back), rollback to server truth if the reorder PATCH
  fails, and Table view + deliverable drawer sort all task lists by
  `sortOrder`. New pytest: reorder persists through `/api/state`.
- **Agents badge** counts blocked ("waiting on you") agent tasks, not just
  in_review — matches the new AgentQueue card.
- **Agent exclusion completed across Meeting/Week internals**: deal deadline
  bars, "completed since Monday", due-today/next-10-days deliverable pickers
  no longer count agent-only work (Codex sweep findings).
- **Done/old deliverables no longer linger**: Timeline hides done/dropped
  (and all-tasks-done) deliverables; Table view greys them out but keeps them
  findable for archiving (fixes "DD Kick-off looks weird" class).

### Dealroom — Next (Cockpit) sidebar section
- New "Next (Cockpit)" section under Process Artifacts surfacing upcoming
  cockpit deliverables per deal (`sections/next-deliverables.js`); degrades
  to a quiet note when no same-origin Cockpit API exists (static export).

## v2.1.24 — 2026-07-07

### Cockpit — Admin tab fix + frontend contract tests
- Admin nav click bounced back to Cockpit: hash validator rejected tabs not
  in NAV; `_isValidTab()` now accepts `admin` for admins. Missing `settings`
  icon glyph → `ops` gear; breadcrumb fixed.
- New `tests/test_frontend_contracts.py` (runs in pytest): routable-tab vs
  validator consistency (fails on the pre-fix code), tab/hash map symmetry,
  Icon-glyph existence, bundle registration order, full Babel bundle compile.

## v2.1.23 — 2026-07-07

### Cockpit + Suite — Teams with per-module read/write permissions (SPEC-teams v2)
- **Teams carry permissions** (supersedes v2.1.22 profiles as the carrier):
  per-module rw/ro map per team, strongest membership wins; MD = admin team
  with implicit full rights on all modules; user can be in many teams.
- **Suite-wide enforcement**: Caddy `forward_auth` gates `/allex/` and
  `/deals/` against cockpit team permissions, method-aware (read-only teams
  can GET, not POST). `/investor/` deliberately excluded (Strada shared cred
  stays Caddy-confined).
- **Workstream-team assignment**: workstream visible only to its assigned
  teams' members (unassigned = visible to all — opt-in scoping);
  `all_teams` god-view override (RD).
- **Admin view** (new, admin-only): manage users (create → token shown once),
  teams (module permission matrix), memberships, workstream assignments.
- Fail-closed hardening: teamless non-legacy users get nothing; state payload
  bounded by module perms (no workstreams perm = no task tree).
- Migration v13 (behavior-preserving: rd/ff seeded into MD, no workstream
  assignments). 143 pytest green (35 access tests), JSX bundle compile-checked.

---

## v2.1.22 — 2026-07-07

### Cockpit — Multi-user access control (t-403)
- **Role profiles** (`owner` / `advisor` / `viewer`): module-level nav gating +
  read-only mode, per SPEC-multi-user-access. rd/ff backfilled as `owner` —
  behavior unchanged; agents untouched.
- **Per-workstream access whitelists** (Option A, private-by-default): non-owner
  humans see only explicitly shared workstreams; deliverables/tasks cascade.
- Server-side enforcement: `read_only_guard` 403s all mutation endpoints; new
  owner-only `POST /api/admin/user` (token shown once) and
  `PATCH /api/workstream/{wid}/access`.
- UI: nav filtered by profile, disallowed-hash redirect, view-only banner,
  quick-add/task-drawer/add-buttons in read-only mode.
- DB migration v11→v12 (additive). 129 pytest green (21 new in test_access.py),
  JSX bundle compile-checked.

### Cockpit — contract-audit hardening (2026-07-06 review)
- SSE broadcast snapshot iteration; rollback-on-error handlers (no half-written
  transactions leaking into the next request's commit); preview path traversal
  containment; reorder version bump; tolerant task JSON fields; atomic init_db.
- SSE client in boot.js: live cross-user/agent refresh without reload.
- dealroom_sync never drops cockpit-owned mirror rows; prod deps pinned (~=).

### Suite — backup hardening
- litestream replicates the investor DB; entrypoint restores missing DBs from S3
  before replication starts (fresh volume can no longer overwrite backups
  with empty DBs).

---

## v2.1.20 — 2026-07-06

### Cockpit — Agents view v2 (three views)
- **Inbox / Queue / Playbook sub-navigation** replaces the single scroll
  (SPEC-agents-view-v2, Opus-reviewed): Inbox = reviews → agent questions →
  subordinate lessons strip; Queue = running (lease-staleness chip) + compact
  single-line rows + "+ new agent task" + recently-completed tail; Playbook =
  rules only. Setup FAQ moved to a "?" header overlay.
- Sticky tabs (land on Inbox only when something blocks; never auto-switch);
  all badges follow the lane filter (incl. learnings); redo review cards show
  the Round-N badge AND the sent-back feedback text.
- Verified per spec §7b: 108 pytest, bundle compile, seeded e2e 0 pageerrors,
  two context-free verifier agents (code + visual) PASS on all 10 ACs after
  2 fix rounds (lane-filtered learnings, feedback render).

---

## v2.1.19 — 2026-07-06

### Investor Room — codex-gate fixes on the v16 port (/suite-fix run)
- 4 individual deal scorecards: total row now "Total Score (out of 40)" with a
  plain number (29/34/31/27), matching the overview comparison table
- ACT 1 Decision 2 cost bullet: "Notary, structuring = 23 K€" → 15 K€
  (reconciles with the dd-costs detail table: notary 11 + structuring 4)
- Codex commercial review on the assembled page: revise → ship
  (`boardroom/ai/codex-reviews/2026-07-06-investor-v16-*`, untracked)

---

## v2.1.18 — 2026-07-06

### Login-loop incident — ACTUAL root causes (supersedes the v2.1.17 analysis)
Two independent bugs, both shipped/exposed by the 05.07 deploy:

1. **Cockpit principal rejected all browser traffic through Caddy**
   (`cockpit/src/api.py`): the agentic-v2 rewrite nuked `X-Remote-User` on ANY
   `Authorization` header — but browsers behind Caddy necessarily send
   `Authorization: Basic ...` (the Caddy login itself) and Caddy forwards it
   upstream alongside the `X-Remote-User` it sets. Every `/api/state` via the
   proxy → 401 → the UI fell back to its token prompt (a dead end on prod) and
   trapped the user. Fix: only a **Bearer** Authorization marks a direct
   caller. Regression tests added (Basic+header → 200, Bearer+header → 401).
2. **UI fetch() calls relied on Chrome replaying basic-auth credentials**,
   which current Chrome no longer does for background fetches (navigations
   still carry them). Fix: `window.fetch` wrapper forcing
   `credentials:'include'` in cockpit boot.js, investor shell-bottom.html,
   allex dashboard.html (dealroom has no fetch sites). Cockpit boot.js also
   now re-tries the basic-auth path every login-loop round and clears stale
   tokens — a bad token can never permanently trap a user again.

The v2.1.17 "Caddy 2.11.4 placeholder regression" analysis was **wrong** — an
artifact of testing with a debug user that existed only in Caddy, so backends
correctly rejected it as unknown. Verified via echo-backend probe: Caddy header
injection works on both 2.10 and 2.11. The `caddy:2.10-alpine` pin stays
(pinning > floating tag), but it fixed nothing.

## v2.1.17 — 2026-07-06

### Suite — Caddy version pin (analysis superseded by v2.1.18)
- Pin `caddy:2.10-alpine` instead of floating `caddy:2-alpine`. Shipped under a
  wrong root-cause theory for the login loop — see v2.1.18. Pin kept for
  build reproducibility.

### Investor Room — v16 content + model-corrected Lion/Wolf
- Ships the v16 template port (done 05.07 evening session: Cat/Mouse reorder,
  scorecard re-source, S&U layout, provider fixes — see ISSUES.md Resolved).
- Portfolio table Lion EV/multiple 4.8/5.9x → **3.7/5.6x** (Golmed model v15),
  Wolf 5.2/5.1x → **4.3/5.4x** (KVG model v5) — aligned with dealroom.db
  overrides synced from the 05.07 model sweep.

### Investor Room — v16 content + model-corrected Lion/Wolf
- Ships the v16 template port (done 05.07 evening session: Cat/Mouse reorder,
  scorecard re-source, S&U layout, provider fixes — see ISSUES.md Resolved).
- Portfolio table Lion EV/multiple 4.8/5.9x → **3.7/5.6x** (Golmed model v15),
  Wolf 5.2/5.1x → **4.3/5.4x** (KVG model v5) — aligned with dealroom.db
  overrides synced from the 05.07 model sweep.

---

## v2.1.16 — 2026-07-05

### Cockpit — Artifact previews + curated agent playbook
- **Inline artifact review**: agents upload the produced artifact as a preview
  (`POST /api/agent/upload-preview/{id}`, live-claimant-gated); the review card
  renders `.md` inline, `.pdf` embedded, images directly — the reviewer sees the
  actual output, never just a file path. Office artifacts are exported to PDF
  before upload (runner rule). `previewUrl` now respects the `/cockpit` mount
  (was silently broken on prod).
- **Curated playbook (learning loop)**: runners submit one-line candidate lessons
  (`POST /api/agent/learning`, deduped, ≤300 chars); humans adopt/edit/dismiss in
  the Agents view ("Proposed lessons" / "Playbook"); active rules (hard cap 40)
  ride with every `/api/agent/queue` fetch. Nothing enters the playbook without
  a human click.
- **Security hardening (Codex, 4 rounds → PASS)**: human preview door human-only;
  agent door requires live claim; `.html` previews removed (stored-XSS), legacy
  served as download; markdown renderer escapes quotes (href breakout);
  `X-Remote-User` trust opt-in via `COCKPIT_TRUSTED_PROXY` on both `principal()`
  and the SSE endpoint; promote re-runs dedupe on final text.
- 107 pytest; plugin v0.4.0 (`preview` + `lesson` commands, playbook-aware loop).

---

## v2.1.15 — 2026-07-05

### Cockpit — Agentic workflow v2 (closed review loop, SPEC-agentic-workflow)
- **Review→rework loop closed end-to-end**: agent queue returns `review_round`/`review_feedback`/`evidence` + prereq readiness (send-backs arrive WITH the feedback); SSE broadcast on claim/result/block so cards move live in the browser
- **New agent endpoints**: `POST /api/agent/task` (enqueue from any Claude session, AC enforced), `POST /api/agent/block/{id}` (park on a question for the human)
- **New human endpoint**: `POST /api/task/{id}/answer` — inline answer re-opens a blocked task for the next runner pass
- **Reject is loop-safe**: flips `execution → me` so an unattended runner never re-executes a rejected task
- **Claim enforces readiness** server-side (409 on unmet hard prereqs); readiness resolver mirrors canonical state exactly (dropped deliverables + children-done deliverables count as cleared)
- **UI**: "Waiting on you" section with inline answer box; Round-N badge + feedback line on send-back queue cards; FAQ updated to `/repuro:loop` flow
- **DDL fix**: fresh DBs were created without migration-10 columns (`preview_url`, `review_feedback`, `review_round`)
- 102 pytest passing; Codex review PASS (r3) after 2 fix rounds
- Plugin v0.3.0 (`pavlovs/repuro-cockpit-skills`): `/repuro:loop`, `/repuro:add`, block support, feedback-aware `/repuro:run`

### Cockpit — earlier this cycle
- CSS unification (design-system variables, button consolidation); `+1d` fast path; cache-bust vendor scripts + no-cache middleware (blank-page fix)

### Boardroom — Investor view v15
- English number convention throughout; S&U rebuilt; funnel/timeline updates; scorecard horizontal rows; monolith split into `templates/` (per-deal + per-act, assembled in api.py)

### Infrastructure
- Caddy no-cache headers + `/diag`; fly.toml: `auto_stop_machines=suspend`, `min_machines_running=1` (always-on — prevents blank-page on cold start); `DEALROOM_REQUIRE_DB=1`

---

## v2.1.11 — 2026-06-17

### Infrastructure — Deploy consolidation
- **Per-module Dockerfiles/fly.tomls removed** — per-module Dockerfiles and fly.tomls (cockpit, lead-pipeline) deleted; `suite/` is now the single deploy artefact
- **MODULES.md** — module registry added to `suite/` documenting ports, routes, DB paths, and adding-a-module convention
- **Suite landing page** — `suite/static/index.html` replaced with `Repuro Suite.html` (renamed)
- **lead-pipeline/ai/CHANGELOG.md removed** — changelog consolidated into `suite/CHANGELOG.md`

### Cockpit — UI fixes
- Static index.html, app.jsx, boot.js, quick-add.jsx, task-drawer.jsx, view-week.jsx updated (follow-on fixes from v2.1.9 space architecture)

---

## v2.1.10 — 2026-06-17

### Cockpit — Prod crash fixes
- **FileResponse import restored** — missing import caused 500 on first load after v2.1.9 deploy
- **Relative paths + cache-bust on boot.js** — absolute `/static/` paths broke under `/cockpit/` prefix; cache-bust param added to force reload

---

## v2.1.9 — 2026-06-17

### Cockpit — Space architecture + UX polish
- **Spaces entity** — new `spaces` table with two seeded spaces (Repuro, M&A). Workstreams grouped under spaces with `space_id` FK. Schema v3→v4 migration with deal-linked projects auto-assigned to M&A
- **Visual hierarchy** — teal space banners as top-level separators, elevated workstream bands (card-style, colored left border), toned-down deliverable cards (indented, no shadow). Consistent across Table, Timeline, Board views
- **Deal filtering** — dead/on_hold deals hidden by default, "+N inactive" toggle to reveal. Pre-LOI deals collapsed, LOI+ expanded. Computed visibility from deal_mirror stage
- **Deal stage editing** — clickable stage chips on M&A workstreams open modal to change deal stage. `PATCH /api/deal/{codename}` endpoint
- **Deliverable drawer** — side panel (like task drawer) with inline editing for name, target, status, workstream, task list, delete button. Replaces modal popup
- **Deal name normalization** — dealroom_sync strips legacy suffixes (e.g., "Fox — DD" → "Fox"), auto-aligns workstream names with codenames
- **Delete deliverable** — `DELETE /api/deliverable/{did}` endpoint; tasks become standalone

---

## v2.1.8 — 2026-06-16

### Cockpit — suite-fix session (30+ issues)
- **Cockpit/My Week merge** — Cockpit landing shows hero + WeekView (Due Today, Tomorrow, Deliverables Due 10 Days, Agent Queue); KPI cards removed. "My Week" renamed to "Weekly Meeting" and renders MeetingView (agenda-structured meeting prep)
- **Activity log** — ActivityPanel slide-out with grouped-by-date entries, TaskHistory in task drawer, /api/activity endpoint
- **UX overhaul** — hash-based URL routing, HTML5 drag-and-drop on WeekView + Workstreams, shared FilterBar component, collapsible filters, blocked task nesting, Agent view redesign with larger cards
- **Input Required From** — input_from/input_question columns, quick-add toggle, task-drawer editing, overview Blockers section
- **Cleanup** — dead meetingMode toggle removed, Relations view unloaded, stale suite files deleted

### Dealroom
- Removed LIVE badge, CLI references, DEALRoom casing fixed, fetch() interceptor replaced with relative URLs

### ALLEX
- Removed LIVE badge, fetch() interceptor replaced with relative URLs

---

## v2.1.7 — 2026-06-15

### Cockpit
- **Meeting view rewrite** — reordered sections (Focus → Blockers & decisions → Completed), all deliverables and tasks editable inline via WeekRow, hover ✎ edit and + task buttons, completed section collapsed by default, larger fonts for meeting readability
- **Deliverables layout** — new default Workstreams tab with RD/FF two-column split, progress bars per deliverable, expandable task lists, inline editing

### Infrastructure
- **Suite DB path env vars** — explicit `PIPELINE_DB_PATH`, `DEALROOM_DB_PATH`, `COCKPIT_DB` environment variables in supervisord.conf so Fly volume mount works correctly
- **Entrypoint permissions** — create + chown app-local data dirs (`allex/data/output`, `dealroom/data`) in addition to `/data` volume

### Fixed
- **Smart-quote compilation errors** — Unicode curly quotes in boot.js/view-agents.jsx replaced with straight quotes; Babel compiles clean

---

## v2.1.5 — 2026-06-15

### Changed
- **Suite navigation fix** — removed separate topbar (double-header). App-switcher links now embedded in each component's existing chrome (Cockpit sidebar, ALLEX side-panel, DEALRoom header bar)
- **DEALRoom light theme** — dark sidebar/header converted to white/Inter design matching Cockpit and ALLEX
- **Unified design tokens** — Inter font, #0891B2 accent, consistent border-radius and spacing across all 3 apps

---

## v2.1.4 — 2026-06-15

### Infrastructure
- **Repuro Suite migration** — ALLEX now served at `/allex/` under the unified `repuro-suite` Fly.io app. Suite topbar with navigation to Cockpit, ALLEX, and DEALRoom. fly.toml, pull-db.sh, push-db.sh updated.
- **BASE_PATH routing** — dashboard.py injects `window.BASE_PATH` for sub-path fetch interception

### Pipeline hardening (BA9 retro)
- **`prepare-manual` CLI command** — new pre-enrich step scrapes impressum and extracts legal entity name for MANUAL-source records (`qa.py`). Run before `enrich` for any MANUAL cohort.
- **Non-DE company filter** — `.at`/`.ch`/`.nl`/etc TLD and 4-digit PLZ detection skips OpenRegister (DE-only API), saves credits
- **OpenRegister address caching** — `_openregister_autocomplete()` now stores `registered_address` from API response → new `openregister_address` DB column
- **SCRAPE_MAX_CHARS 2500 → 5000** — impressum content (addresses, GF, HRB) at page bottom no longer truncated
- **`backfill-impressum --force`** — overwrites existing `impressum_name` values (default still fills empty only)

### Dashboard
- **"Gesellschafter neu suchen" always visible** — re-search button shown in all records, not just review mode
- **QA name fix expanded** — now fixes names missing legal form suffix, not just domain-as-name
- **Design refresh** — neutral grays, larger radii, shared.css integration

---

## v2.1.2 — 2026-05-29

### Added
- **Gesellschafter Notiz** — Freitext-Feld unter Gesellschaft-Sektion für manuelle Anmerkungen
- **Favicon** — ALLEX-Logo im Browser-Tab
- **gesellschafter_field Auto-Derive** — wird automatisch aus Anrede abgeleitet beim Setzen von Ansprechpartner

### Fixed
- **gesellschafter_field zählt als Pflichtfeld** — leeres Feld wird jetzt in "Fehlende Felder" und Brief-Status angezeigt
- **DB-Migration Backfill** — gesellschafter_field wird beim Start aus Anrede befüllt (582 Bestandsrecords)
- **8 fehlende Vornamen** in Gender-Erkennung ergänzt (dennis, fabian, ibrahim, lutz, marco, mathias, niklas, pascal)

---

## v2.1.0 — 2026-05-28

### Kategorisierung
- Neue Kategorie-Codes: DEA, INT, SER_PLA_1, SER_PLA_2, SER_MAI, SER_ITS
- Per-Kategorie Defaults für Leistung 1/2, Mehrwerte, Gruppe 1/2
- Neue editierbare Felder: **gesellschafter_field**, **gruppe_1**, **gruppe_2** (Template-Variablen)
- Ingest unterstützt erweiterte Spalten aus Quell-Excel

### Lead-Liste
- Editierbare **Prio-Spalte** (Prio 1 / Prio 2 Varianten / Excluded)
- Eigener **Batch-Dropdown-Filter**
- Toggle **"Prio 2 anzeigen"** (localStorage-persistent)
- **Pagination** mit 100 Records pro Seite

### Batch-Übersicht
- Neuer Tab: Status von Gesellschaft / Stammdaten / Briefvorbereitung als Ampel-Pills
- Lücken-Filter und Summary-Statistiken
- Klick navigiert direkt zum Review

### BA9
- 51 neue Records hinzugefügt, BATCH_ORDER aktualisiert

---

## v2.0.3 — 2026-05-11

### Added
- **Druckfreigabe** — "Freigeben" heißt jetzt "Druckfreigabe". Einmal freigegeben, kann die Freigabe per Klick wieder zurückgenommen werden
- **Neue Filter** — drei neue Filter-Optionen: Gesellschaft / Stammdaten / Briefvorbereitung Freigabe ausstehend
- **Automatischer Wiedereinstieg** — Dashboard merkt sich den zuletzt bearbeiteten Datensatz und Batch, springt beim Neuladen automatisch zurück
- **Was ist neu** — Popup zeigt Änderungen bei jeder neuen Version

### Changed
- **Tab-Reihenfolge & Umbenennung** — Sidebar jetzt: Lead-Liste → Review (war "Batch") → Export → Follow-Up → Drop-Off → Änderungslog
- **Export-Ansicht vereinfacht** — bereits versendete Records ausgeblendet; nur 3 Buttons: Export PDF / Export Excel / Export Briefmarken (Abschicken + Checkboxen entfernt)
- **Feld-Zuordnung überarbeitet** — Ansprechpartner, Anrede und Salutation von Briefvorbereitung nach Stammdaten verschoben; Geschäftsführer → Brief von Stammdaten nach Gesellschaft verschoben
- **Fehlende-Felder-Validierung** — Stammdaten/Briefvorbereitung-Status-Karten spiegeln die neue Feldzuordnung korrekt wider (inkl. Anrede-Mismatch-Prüfung in Stammdaten)

### Fixed
- Druckfreigabe über Lead-Liste aktualisiert jetzt auch den Prüfstatus aller Sektionen
- #ID bleibt nach Änderungen an Datensätzen stabil (wurde vorher nach Speichern zurückgesetzt)
- Drop-off Ansicht: Statistiken jetzt batch-bezogen, Duplicate-Handling korrigiert
- Herzkönig Medizintechnik GmbH (Klass D) Druckfreigabe zurückgesetzt — Klass D darf nicht freigegeben sein

### Other
- Worktree-Konsolidierung: Entwicklung läuft jetzt in einem einzelnen Ordner
- Dev-Version wird nach Deploy automatisch hochgezählt

---

## v2.0.2 — 2026-05-06

### Added
- VS Code-style toggle sidebar navigation: icon rail + collapsible 180px panel, auto-collapse on section select
- 'Batch abschicken' button — mark approved records as sent (`outreach_sent_at`)
- Excel Serienbrief export (`/api/export-leadliste`) in Lead-Liste view
- 'Kontaktiert in BA...' badge on approached records in queue
- Company unique identifier (#ID) for cross-reference
- Undo button for field edits (M27 follow-on)
- Follow-Up view: inline-editable table for sent letters — status, FU1/FU2 dates, comments, email/phone per record
- Freigabe hard-gate: block approval when required letter fields are missing (was soft confirm dialog)
- `run-all` now runs 7 stages (filter→scrape→classify→enrich→normalize→backfill-leistung→backfill-compliments) with `--from-stage` flag

### Fixed
- Freigabe button disabled when Pflichtfelder missing (detail view + Lead-Liste checkbox); confirm-bypass removed; tooltip shows which fields are incomplete
- PDF export logo centered (was left-aligned)
- Banner: description moved right of name; arrow alignment fixed
- Queue: show all klass A/B records regardless of filter_pass; grey out approached records
- White squares, skip button removal, description truncation
- K1 trailing punctuation stripped (comma, semicolon)
- Activity log + collapse bugs
- Alt+E shortcut: now switches to Review mode before opening Export
- Orphaned CSS cleanup (`--ink-1` undefined var, dead `.subnav .icon-btn` rules)
- Cohort tracker BA1-7: sent count now from `outreach_sent_at` (was looking for non-existent "sent" status); columns match actual outreach statuses
- Cohorts subnav hint text updated to match actual columns

### Changed
- Logo switched to transparent version (`ALLEX_logo_transparent.png`)
- Auth removed from dev (prod auth restored on merge)
- Fly.io: `auto_stop_machines=true`, `min_machines_running=0` (cost optimization)

### Removed
- `CHANGELOG.md` at repo root (consolidated into `suite/CHANGELOG.md`)
- M33 plan file (completed)

---

## v2.0-alpha.3 — 2026-05-03

**M27 + M30 complete.**

### Added (M27 — Activity Tracker)
- `activity_log` table in `pipeline.db` (id/domain/actor/field/old_value/new_value/changed_at + 2 indexes)
- `log_activity()` in `db.py`: per-field change logging; called from PATCH handler
- PATCH handler: reads old values before UPDATE, logs each changed field with actor identity
- `GET /api/activity`: real endpoint (replaces stub), supports `?domain=` and `?limit=` filters

### Added (M30 — Analyze Mode)
- Funnel/Classes/Bottlenecks views now respond to BA selector: when a BA is selected, views compute from `getFilteredRows()` instead of server-injected global data
- Empty states added to Funnel and Classes views when filtered set is empty
- Tweaks panel: actor selector (Roman / Flo) — persists to `allex_actor` in localStorage, updates sidebar avatar

### Backend (BP3)
- `pipeline.py run-all`: sequential filter → scrape → classify → enrich with per-stage timing output (was "not yet implemented")

---

## v2.0-alpha.1 — 2026-05-03 (Cloud)

**M32 complete: dashboard now live at `https://repuro-suite.fly.dev/allex/`** (migrated from standalone `allex-pipeline.fly.dev` on 2026-06-15).

### Infrastructure (M32)
- Fly.io deployment: Dockerfile, `fly.toml` (fra region, 512MB, persistent volume at `/data`)
- GitHub Actions auto-deploy: push to `main` → `flyctl deploy --remote-only` via `FLY_API_TOKEN`
- `scripts/push-db.sh` / `scripts/pull-db.sh`: sync `pipeline.db` between local and Fly volume
- `_ThreadedHTTPServer`: concurrent request handling (replaces single-threaded stdlib server)
- Empty-DB cold-start: server starts cleanly on Fly before DB is uploaded (creates empty SQLite, serves empty dashboard)
- `src/data/region_mapping.json`: 486 cities extracted from Excel — no runtime Excel dependency in container

### Not in this release (deferred, require Anthropic API key)
- SDK migration (classify/backfill/enrich via `anthropic` SDK)
- Job runner backend (`POST /api/run-job`, `GET /api/job-status`)
- Pipeline trigger UI panel in dashboard

---

## v2.0-alpha — 2026-04-30

**ALPHA phase started. Flo (co-founder) now actively editing DB via dashboard.**

### Added
- Version string in LIVE badge: badge now shows `LIVE · v2.0-alpha` (single badge, version always visible)
- `--dev` CLI flag: runs on separate port with `[DEV] LIVE · v2.0-alpha` badge, safe to test without disrupting Flo
- `dev` git branch: all development work happens here; merge to `main` for prod deploy

### Fixed
- `full_name` (Firmenname Briefkopf) added to `_WRITEBACK_FIELDS` — Flo's edits now save
- Export PDF scoped to currently selected Batch only (`r.briefaktion === selectedBA`)
- Navigation counter mismatch: rec-prev / rec-next / btn-skip now use `.filter(matchesQueueFilter)`
- Chip click handler now calls `renderRecord()` and auto-selects first in-filter record
- Server bind changed from `localhost` → `0.0.0.0` for LAN access (Flo on `http://10.70.102.138:8080`)

### Infrastructure
- SQLite stays on DELETE journal mode (not WAL) — OneDrive cannot sync WAL's 3-file set safely
- Concurrent write safety: `PRAGMA busy_timeout=10000` (10s) handles overlapping saves
- No auth layer yet — LAN-only deployment is the security boundary for now

---

## v2.0 — 2026-04-29

Dashboard v2 promoted to default (M29). Letter review UI feature-complete (M28). 85 letter-ready records in BA8.

---

## v1.x (pre-v2)

See `lead-pipeline/ai/ROADMAP.md` Delivered section (M11–M23) for full history.
