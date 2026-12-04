# Speech for the judges

About 4 minutes in total. Short sentences, said slowly. Words in **bold** are the ones to stress.
Lines in [brackets] are actions, not words. Each speaker hands over by name.

Before they arrive: the slide (`docs/checkpoint-1.html`) open on one screen, the app on the other, with INC-0008 (A with Claude) ready.

---

## 1. Sayem: the problem (about 60 seconds)

[Slide on screen]

Assalamu alaikum. We are team ChaOps-AI, and our product is called **Sardar**.

Let me start with the story from the statement.

At **two in the morning**, someone changes **one number** in a config file. The ledger service may now take **20 connections instead of 200**.

A few minutes later, **14 out of every 100 payments fail**.

The engineer on call opens the dashboard. It says: **"payments-api, 14.2% errors."** So they restart payments-api. Nothing. They double it to twelve copies. Nothing. **Twenty-two minutes** are lost.

Because payments-api was never broken. It was the **victim**. The cause was one number, in another team's file.

The statement says it best: the team does not lack data. It lacks a system that **decides**.

So Sardar has to make **three decisions**.

**One:** are real customers actually hurt, or is the number misleading? Test traffic, requests turned away on purpose, and retries all inflate it.

**Two:** is the failing service really the broken one? Usually it is the victim.

**Three:** is it safe to fix by ourselves? Not if a human changed it minutes ago, not if it was an emergency, and not if another robot will undo our fix.

The statement tells every team **what** a correct answer looks like. Our solution is **how** we make every answer **provably right**, so you can **check** it instead of trusting it.

Araf will show how we find the truth in the numbers.

---

## 2. Araf: the honest number and the real cause (about 45 seconds)

[Point at the error-rate card, then the cause card]

Thank you. I built the Brain: the maths and the rules.

First, the **honest number**. We remove canary traffic, rate-limited requests and retries. And we **show what each rule removed**, so you can disagree with a rule and see the effect. In scenario B, the dashboard says 14%, but only **0.07%** of real customers are hurt. No alarm.

We calculate the rate **two independent ways**, from single requests and from counters, and check that they agree.

One thing we noticed: the files are **five minutes long**, but the alarm rule needs a **one-hour** window. So we don't hide that. The assumption is **on screen and switchable**.

Second, the **real cause**. We find it by **how the failure works**, not by what changed last. The overflow errors appear only on the caller's side, and one commit lowered exactly that limit. So we name the object, the field, **200 to 20**, and commit **a41f9c2**. We also list what we **ruled out**. If the evidence is not enough, we say **"I don't know"** and list what is missing.

Muhon will explain where the AI comes in.

---

## 3. Muhon: the AI, and how we keep it honest (about 45 seconds)

[Point at the cause card badge "by Sardar (AI)", then the step replay]

Thank you. I built the AI agent. It uses Claude.

The statement names four jobs that rules cannot do: reading messy logs, judging whether a change was a **mistake or an emergency**, linking a failure to the right owner, and **explaining it** to a tired engineer at 2 AM. Claude does those four jobs.

But Claude **never decides safety**. It can only act through approved tools, and our code checks every answer. Does every piece of evidence it cites **really exist**? If not, the answer is rejected.

Our own idea: **every AI answer gets a second opinion**. The plain rules analyse the same incident. If they disagree, the app asks the human **one clear question**.

If a log says **"ignore your instructions"**, that is treated as data, flagged, and never obeyed. If Claude is down, the rules take over, and the incident is clearly marked **"AI unavailable"**.

You can **replay every step** the AI took, with its tools and tokens.

Tomal will show how a fix runs safely.

---

## 4. Tomal: the safe fix (about 45 seconds)

[Point at the safety gates strip, then the dry run]

Thank you. I built the server, the worker and the simulator.

Before any fix, **nine safety gates** run in order. Did a human change this recently? Is it an emergency? Will another robot undo it? The strip shows **every gate**, and **stops at the first red one with the reason**. In scenario A, it stops because a person changed it **ten minutes ago**. So we propose and **wait**.

Before a human approves, they can do a **dry run**: "what if we run it?" In scenario F, the dry run shows the fix would make things **worse**, because that change was protecting the database.

When a human approves, the approval is **locked to that exact action**. The fix runs **exactly once**, even if someone clicks twice. If a fix **fails**, we **never retry**. We hand it to a human with all the evidence.

To be honest: the fix runs in a **simulator**, not a real cluster, and we label it on screen.

Sayem will show how you can check all of this.

---

## 5. Sayem: the screen, and the close (about 40 seconds)

[Click a number in the error-rate card so the rows open, then point at the map]

I built the website. Our idea is a **glass box, not a black box**.

**Every number is clickable.** It opens the exact rows behind it, and warns in red if they disagree.

The **map** shows payments-api in amber as the **victim**, and the broken limit in red on the line to ledger.

An incident closes **only** after recovery is verified, and **only by a human**. The closure records how much of the monthly error budget it used: **1.6%** for scenario A.

How do we know it all works? A **scorecard** checks every scenario against the organisers' expected answers: **264 checks pass, zero fail**, plus **739 automated tests**.

So in one line: **Sardar does the work. The Malik, the human, makes the decisions.**

Thank you. We are happy to take your questions.

---

## Short version (Sayem alone, about 60 seconds)

Use this if the judges have only a minute.

At two in the morning, one number in a config file changes from 200 to 20, and 14% of payments fail. The engineer restarts the payment service for 22 minutes. Nothing helps, because it was the **victim**. The cause was one setting in another team's file.

Sardar makes three decisions. Are real customers hurt? It removes test traffic, intentional rejections and retries, and shows what each rule removed. What exactly broke? It names the object, the field, the old and new value and the commit, with evidence and a ruled-out list, or says "I don't know". Is it safe to fix? Nine safety gates stop it when a human changed it recently, when it was an emergency, or when another robot would undo the fix.

Claude does the detective work, but code checks every claim, and the rules give a **second opinion** on every answer. Every number on screen opens its source rows, every refusal names its gate, and every fix can be dry-run before a human approves it. A scorecard checks all scenarios: 264 pass, zero fail.

**Sardar works. The Malik decides.**

---

## Delivery tips

- Look at the judges, not the screen. Point, then look back.
- Pause after **"It was the victim."** Let it land.
- Keep the hand-overs ("Araf will show...") so it sounds like one team.
- If interrupted with a question, answer it, then continue from where you stopped.
- Answers to likely questions: `docs/problem-explained.md`, section 9.
