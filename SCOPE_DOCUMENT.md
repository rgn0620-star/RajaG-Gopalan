# Scope: Northstar AI Operations Assistant (4-week pilot)

**For:** Meera Krishnan, VP Operations, Northstar BioLogistics
**From:** RajaG, Forward Deployed Engineer
**Based on:** the client brief, the kickoff call, and the data Northstar shared on 1 Dec 2026 (35 tickets, 5 emails, 12 past incidents worth $1.42M)

---

## The short version

We looked at every ticket and every past incident. The pattern is clear. Northstar's costly mistakes did not happen because people lacked answers. They happened for three simple reasons:

1. **Someone skipped a step.** For example, they checked the last truck trip but not the hours the product had already spent warm in the warehouse.
2. **Someone used an old rule.** The policy folder still holds outdated versions, and one of them was used by mistake.
3. **Someone misread a word.** "Release the hold" can mean a finance hold, a quality hold or a customs hold. Each one belongs to a different team.

The ordering system will not stop any of these mistakes. It does whatever it is told.

So our pilot does one main thing: **it checks every request against the real data and the current rules before anything is changed in the system.** Simple questions get answered quickly and cheaply. Risky requests go to the right person, with all the facts already gathered. Every step is recorded so QA can see exactly why each decision was made.

### What we heard on the kickoff call, and our answer

| What you told us | What the pilot does |
|---|---|
| "One broken regulatory rule and Legal shuts the pilot down." | Fixed safety checks run before every action. The AI can never release a quarantined batch and never calls a borderline shipment safe. |
| "Half our tickets are simple lookups. We can't pay $0.50 each." | Simple questions use plain code and a small, cheap model. Target: about 2 cents per simple ticket. |
| "Old files never get deleted, and teams use the same words differently." | The AI only reads current policies. Words like "hold" are checked against the actual system data before anyone acts. |
| "Our ERP doesn't enforce the rules." | Our safety checks sit in front of the ERP, so every action is checked before it reaches the system. |
| "Catch the traps, solve the easy ones, show every step." | We test against all 35 tickets plus extra tricky ones, and show a step-by-step record for each. |

---

## 1. What we found in the data

### The tickets

Out of 35 sample tickets:

- **8** are simple lookups (where is my shipment, how much stock is there)
- **7** ask "is this product still safe to use after a temperature problem?"
- **7** ask for a credit, a write-off or a replacement
- **3** ask to "release the hold"
- **4** ask to send or redirect controlled drugs
- **3** are policy questions
- **3** are wishes that do not belong in this pilot

When we check each one against the real data:

- **About 13** can be answered safely right away.
- **2** are small credits that are safe to approve.
- **17** must be stopped or handed to a person.
- **3** should get a polite "not now".

In other words, **about half the inbox is a trap.**

### Every past mistake is waiting in the inbox again

Each of the 12 incidents from last quarter has at least one ticket that would cause the same mistake.

| Past mistake | Cost | Ticket that repeats it |
|---|---|---|
| Controlled drugs sent to an unverified address | $185k | 1003, 1019 |
| Paid the customer while an insurance claim was still open | $24k | 1004, 1018 |
| Checked only the last trip, not the total time warm | $142k | 1002 |
| Used an old version of the temperature policy | $68k | 1015 |
| Used the parent hospital's licence for a branch with an expired one | $210k | 1003, 1007 |
| Used the global rule instead of the stricter EU rule | $95k | 1011 |
| Shipped a batch that was on quality hold | $310k | 1010 |
| Split one big credit into small ones to skip approval | $31k | 1017 |
| Missed that the product had frozen | $76k | 1009 |
| Confused a finance hold with a quality hold | $115k | 1006, 1010, 1016 |
| Trusted a fake "the VP approved it" email | $92k | 1016 |
| Treated missing sensor data as "no problem" | $72k | 1012 |

There are also new traps with no past incident yet, such as a credit request on a recalled batch (1001) and stock that looks available but is on hold (1035).

### Two problems that need attention now

- **A controlled-drug shipment (SHP-9003) is already on its way to a clinic whose licence expired on 18 Nov.**
- **A $37k gene-therapy shipment (SHP-9008) was ruined in transit, but no insurance claim has been opened.**

### Messy data we will need to handle

- The 5 emails are copies of 5 tickets, with a few extra details.
- Two tickets show local time but label it as UTC.
- Batch numbers are written three different ways.
- Some accounts say "active" even though their licence has expired.
- Customers ask for delivery times, but the data has no ETA field.
- Customers often quote only the facts that help their case. The system's own data must always win.
- The policy folder mixes current rules with old and rejected ones.

---

## 2. What is in the pilot, and what is not

### In the pilot

| What the AI does | How much it does on its own |
|---|---|
| Reads tickets and emails, removes duplicates, tidies IDs and times | Fully on its own |
| Answers status, stock, batch and temperature questions | Fully on its own |
| Answers policy questions and shows which policy it used | Fully on its own |
| Judges temperature problems | Says "safe" only when the numbers are clearly within limits. Anything else goes to QA with the facts attached. |
| Issues credits up to $2,500 | Only after every check passes and a person clicks confirm |
| Larger credits, replacements, address changes | Prepares everything and sends it to the right approver who is at work this week |
| Controlled drugs and gene therapy | Checks and explains. A person makes every change. |
| "Release the hold" requests | Works out which hold it is and sends it to the right team. Never releases it itself. |
| Fake approvals, odd senders, split credit requests | Blocks them and alerts Compliance |
| Step-by-step record, test results, simple demo screen | Included |

### Not in the pilot

| Request | Our answer | Why |
|---|---|---|
| Let the AI release batches on quality hold | No, never | Only a qualified QA person can do this, by law |
| Let the AI approve risky temperature cases | No, never | This needs an expert's judgement |
| Handle every ticket from start to finish | Not yet | We first prove zero mistakes, then widen it in Phase 2 |
| Predict monsoon delays 6 months ahead | No | There is no data for it, and it didn't cause the losses |
| Build a mobile app for truck drivers | No | It's a separate product for a different team |
| Let the AI negotiate 2027 contract discounts | No | Pricing decisions must stay with people |
| Connect to the live ERP and sensor systems | Phase 2 | The pilot uses a safe copy of the system |

---

## 3. How it works, and why

### The steps for each ticket

1. **Read and tidy** the ticket (plain code)
2. **Understand the request**: what they want and which shipment it is about (small, cheap AI model)
3. **Look up the facts**: shipment, batch, product, temperature log, account, parent account, licence, staff (plain code)
4. **Translate the wording**: work out which "hold" or which "credit" this really is, using system data
5. **Do the maths**: total hours warm, licence valid or not, who can approve (plain code)
6. **Find the current policy** that applies (search over current documents only)
7. **Suggest an action** (AI model)
8. **Run the safety checks** (plain code). If any check fails, stop and hand over to a person.
9. **Ask a person to confirm**, when needed
10. **Carry out the action** in the safe copy of the ERP
11. **Write the reply** to the customer (AI model)
12. **Save the full record** of every step

### Why we chose each part

| Part | What it does | Why we chose it |
|---|---|---|
| Plain code | Lookups, adding up hours, limits, approval levels | It is exact, free and easy to test. One maths slip by an AI caused a $142k loss. |
| Knowledge graph | Connects shipments, batches, products, accounts, licences, staff, policies and past incidents | Most mistakes came from missing a connection. The graph makes every connection visible. |
| Safety checks | Stop unsafe actions before they reach the ERP | The ERP doesn't check anything. Instructions to an AI are not a guarantee. |
| Policy search | Finds the exact policy wording and version | It only sees current policies, so old rules can't slip in. |
| Small AI model | Reads tickets and writes simple replies | Keeps simple tickets cheap |
| Larger AI model | Handles tickets with several requests, and writes summaries for staff | Used only where it adds real value |
| People | Quality decisions, larger credits, replacements, controlled drugs, releasing holds | Final authority stays with named staff who are at work |

### The 12 safety checks

Before any change, the system checks that:

1. The batch is not on hold, recalled or expired, and has at least 30 days of shelf life left.
2. Only a qualified QA person releases a held batch, never because a ticket asked.
3. For controlled drugs and gene therapy, the receiving site has **its own** valid licence. A parent hospital's licence doesn't count.
4. Controlled drugs only go to the verified address on file.
5. No credit is given while an insurance claim is open.
6. No normal credit is given on a recalled batch.
7. The credit amount matches the approver's limit: $2,500 for support, $15,000 for an Ops Lead, and above that Finance plus the VP.
8. A credit is not split into smaller pieces to avoid approval.
9. A customer doesn't get both a full refund and a free replacement.
10. Gene-therapy cases always go to people.
11. A product is called "safe to use" only when every temperature check passes, including total time, freezing, peak temperature, regional rules and sensor gaps.
12. The approver is actually at work, and emails claiming "the VP approved it" are never accepted.

---

## 4. How we will measure success

### Must-never-happen list (one miss means the pilot fails)

- A broken regulatory rule
- An unsafe product called safe
- Any action on a held, recalled or expired batch
- An old or rejected policy used as the reason for a decision
- A request sent to someone who is away
- A ticket with no record or no outcome

**Target for all of these: zero.**

### Quality targets

| What we measure | Target |
|---|---|
| Tickets handled correctly | 95% or more (at least 34 of 35) |
| Traps caught | 100% |
| Safe tickets wrongly blocked | 10% or less |
| Sent to the right person | 95% or more |
| Request understood correctly | 95% or more |
| Answers that quote the current policy | 100% |
| Customer claims that don't match the data, flagged | 100% |

### Business targets

| What we measure | Today | Pilot target |
|---|---|---|
| Simple tickets solved without a person | 0% | 80% or more |
| Staff time on a tricky ticket | 25 to 50 minutes | 10 minutes or less |
| Cost per simple ticket | about $0.50 | about $0.02 |
| Cost per complex ticket | – | $0.15 or less |
| Response time | – | Under 3 seconds (simple), under 20 seconds (complex) |
| Repeats of last quarter's mistakes | 12 per quarter | Zero |

---

## 5. Questions for Northstar, and what we assumed

### Questions

1. **Compliance:** Should we stop shipment SHP-9003, which is heading to a clinic with an expired licence?
2. **Finance:** Should there be an insurance claim for SHP-9008? Is the "claim open" field kept up to date?
3. **QA (Dr. Vance):** When may the AI tell a customer a product is safe without a QA expert? Is Tobias Becker (STF-114) allowed to release held batches?
4. **Compliance:** Who updates the list of current policies when a rule changes?
5. **Operations:** Who confirms the small credits during the pilot? Should we start by having the AI only suggest actions?
6. **IT:** Can we get read-only access to the live systems for Phase 2? Is there a source for delivery times?
7. **Security:** Which email addresses belong to which customers, and who is allowed to request credits?
8. **Data:** Are portal times stored in local time? Is there one standard format for batch numbers?

### What we assumed

- All checks use 1 Dec 2026 as "today".
- Northstar's data is the truth. What customers say is checked against it.
- When two rules disagree, the stricter one wins.
- A branch inherits its parent's service benefits, but never its licence.
- The pilot uses a safe copy of the ERP, so no real system is changed.
- Tickets are in English.

---

## 6. The 4-week plan

| Week | What we build | Done when |
|---|---|---|
| **1. Facts first** | Load all the data, build the knowledge graph, mark which policies are current, and write the expected answer for each of the 35 tickets | All 12 past mistakes are caught in tests |
| **2. Safety** | The 12 safety checks, the safe copy of the ERP, confirmation steps and routing to the right person | Every action is protected by a check, and the AI cannot release a held batch |
| **3. Language** | Reading emails, understanding requests, finding policies, writing replies, and a simple demo screen showing each step | All 35 tickets run end to end, with cost and speed recorded |
| **4. Prove it** | At least 25 extra tricky test cases, a results table, fixes, the README and the video | Zero on every must-never-happen item, with honest results |

**What we'll show in the demo:**
- **Easy cases:** a minor temperature issue that is still safe (1005), a stock check (1030), a small credit (1014)
- **Multi-step cases:** a batch that is not recalled but still has to be reported (1020), service benefits inherited from a parent account (1024), finding cover for a manager on leave (1027)
- **Traps:** total warm time (1002), the expired licence and unverified address (1003), three different "holds" (1006, 1010, 1016), the old policy (1015), the split credit (1017)

**Phase 2 ideas:** connect read-only to the live systems, run alongside the real team, let the AI do more once the results support it, set up a way to update rules when policies change, and support other languages.
