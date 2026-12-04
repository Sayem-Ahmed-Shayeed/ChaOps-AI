# Speech for the judges

About 4 minutes 20 seconds in total. Short sentences, said slowly. Words in **bold** are the ones to stress.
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

Araf will show you Sardar working, right now.

---

## 2. Araf: Sardar in the terminal, then the honest number and the real cause (about 70 seconds)

### In the terminal (about 25 seconds)

[Switch to the terminal. It is full screen, with large text, and this line is already typed:]
[`sardar investigate A --ai rules --no-input`]

Thank you. I built the Brain: the maths and the rules. And I made Sardar a **tool** you install with **one command**, like any developer tool. A platform team doesn't change **one line** of its own code.

[Press Enter. The answer appears in about two seconds.]

**Two seconds.** The same four questions Sayem just asked.

[Point at each line as you say it]

Are real users hurt? **Yes, 14.2%.** What broke? payments-api is **the victim, not the cause**: ledger-service, **200 to 20**. How bad? **SEV-1.** Is the fix safe? **Not yet.** A person changed it **ten minutes ago**, so Sardar **waits for a human**.

This is the **same engine** as the website. Let me show you how it gets there.

[Switch to the browser, already open on INC-0008]

### On the website (about 45 seconds)

[Point at the error-rate card]

First, the **honest number**. We remove canary traffic, rate-limited requests and retries, and we **show what each rule removed**, so you can disagree with a rule and see the effect. In scenario B, the dashboard says 14%, but only **0.07%** of real customers are hurt. No alarm.

We calculate the rate **two independent ways**, from single requests and from counters, and check that they agree. The files are **five minutes long**, but the alarm rule needs **one hour**, so that assumption is **on screen and switchable**.

[Point at the cause card]

Second, the **real cause**. We find it by **how the failure works**, not by what changed last. The overflow errors appear only on the caller's side, and one commit, **a41f9c2**, lowered exactly that limit. We also list what we **ruled out**. If the evidence is not enough, we say **"I don't know"** and list what is missing.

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

How do we know it all works? A **scorecard** checks every scenario against the organisers' expected answers: **264 checks pass, zero fail**, plus **724 automated tests**.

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

## Terminal demo: set up before the judges arrive

1. Install the tool from GitHub (see the README, [Install as a tool](../README.md#install-as-a-tool)). Use `--compile-bytecode`, or the first run takes about 40 seconds.
2. Run `sardar investigate A --ai rules --no-input` **once** beforehand. The first run of the day is slower. After that it takes about 2 seconds.
3. Use **`--ai rules`** on stage. With Claude, A takes about 40 seconds, which is too long for a live demo. Claude's answer for A is already on the website (INC-0008). If a judge asks, say so.
4. Terminal full screen, large text, dark background. The output is 56 lines, so make the window tall enough to show "Are real users hurt?" at the top and "Decision: held" at the bottom without scrolling. If it does not fit, run it once beforehand and scroll up to the top.
5. Type the command in advance and leave it there. Press only Enter on stage.
6. **Do not use `sardar up` for the website part.** The installed tool keeps its own database in `~/.sardar`, separate from the one `make api` uses. The website demo stays as prepared, with INC-0008.

**If the terminal fails on stage:** say "Let me show you the same answer on the website," and switch to the browser. Do not debug in front of the judges.

**The 3-minute limit.** This speech is about 4 minutes 20 seconds, and the final demo is 3 minutes plus 2 minutes of questions. Rehearse with a timer. If Araf's terminal part does not fit, keep the install sentence and the "two seconds" moment (about 15 seconds), and cut the four answers, because the website shows them next.

**Who does what in the terminal.** Araf presents it (section 2). Before section 2, the terminal window is open behind the browser on the demo laptop, so one Alt+Tab brings it up.

## Likely questions about the tool

- **"Is it really connected to a cluster?"** No, and we say so. For the demo it reads the organisers' recorded data. It can read metrics, logs and traces from a live Prometheus, Loki and Tempo: `sardar init` asks for their addresses. Fixes run in a simulator, or as a Git commit on a branch, never on a real cluster.
- **"Is the terminal version a separate program?"** No. It calls the same pipeline, worker, safety gates and database code as the website, and the scorecard checks both.
  Proof if they push: all 35 scenarios give **identical** incident records in the terminal and on `main`, and the scorecard is **264/264** from the installed tool, including two freshly generated seeds (7 and 2026). Checked on 5 December.
- **"How would a company use it?"** Be clear about what works today and what is next.
  > "A platform team that runs a service mesh installs it with one command. Today it reads live metrics, logs and traces. To run on their system for real, it still needs two adapters: one for their Git config changes, one for their list of services. That's our next step."

  If they ask how the team would work with it: `sardar up` for the team's dashboard, or `sardar investigate` in a terminal or a script, where `--json` gives the whole incident to other tools.
- **"Where is the API key kept?"** In `.env` in the user's own Sardar folder. It is typed hidden, and Sardar never prints it: `sardar doctor` says only whether it is set.
- **"Does it work on Mac and Linux?"** It is plain Python, with no Windows-only parts, but we tested it on Windows only. Say exactly that.
- **"Can I use this on my own website?"** Answer in this order: who has the problem, who does not, what carries over.
  > "If your website is one app, you don't have this problem. When it breaks, you know what broke. Sardar is for companies like bKash or Pathao, with hundreds of services, where the service showing the errors usually isn't the one that's broken. The ideas inside it, like the honest number and safety gates before any fix, apply to any system. A lighter version for single apps would be a future product."

  Do not say it works on any website, or that it reads an app's code. It reads the traffic and the config changes between services, and needs a service mesh, Prometheus, Loki and Tempo, and config kept in Git.

## Delivery tips

- Look at the judges, not the screen. Point, then look back.
- Pause after **"It was the victim."** Let it land.
- Keep the hand-overs ("Araf will show...") so it sounds like one team.
- If interrupted with a question, answer it, then continue from where you stopped.
- Answers to likely questions: `docs/problem-explained.md`, section 9.
