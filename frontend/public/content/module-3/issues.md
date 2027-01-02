## 📌 Issues — Where Contributions Begin

Before anyone writes a single line of code, most open source work starts in an **Issue**.

Think of an Issue like a **sticky note on a community bulletin board**. Someone posts: "The coffee machine is leaking" (a bug) or "It would be great if we had tea too" (a feature request). Everyone can see it, discuss it, and someone can volunteer to fix it.

---

## ❓ What is an Issue?

An **Issue** is a tracking ticket. It's used to:

- Report a bug
- Suggest a new feature
- Request documentation improvements
- Discuss bigger architectural decisions

It's the starting line for almost every contribution.

<img width="1011" height="473" alt="image" src="https://github.com/user-attachments/assets/8986a306-bc9a-4967-a4c3-fe7d9ece02b2" />

---

## 🎯 Parts of an Issue

Every issue has a few helpful parts:

- **Title**: A short name for the issue, set by whoever created it.
- **Issue Number**: A unique ID (like `#42`) that GitHub assigns automatically. You'll use this number to reference the issue in commits and PRs.

  <img width="648" height="74" alt="image" src="https://github.com/user-attachments/assets/b7dd959a-46a5-4692-a2e6-b4a599692063" />

- **🏷️ Labels**: Color-coded tags that categorize the issue — like `bug`, `enhancement`, `good first issue`, or `documentation`. These help you find the type of work you're looking for.

  <img width="400" height=auto alt="image" src="https://github.com/user-attachments/assets/07c5f4c0-6bdc-493b-82ed-cc5ffd7e9fe9" />

- **👤 Assignee**: The person who's currently working on this issue. If nobody is assigned, it's up for grabs!

  <img width="400" height=auto alt="image" src="https://github.com/user-attachments/assets/1284154b-eb18-44a4-a3aa-24e0dc8b4e90" />

- **📍 Milestones**: Target release goals that group related issues together — like "v2.0 launch."

  <img width="2010" height="488" alt="image" src="https://github.com/user-attachments/assets/4665dd3b-4a7e-4787-a8b0-7e77bc284f1b" />

---

## 🛠️ How to Raise an Issue

1. Go to the project's GitHub page and click the **Issues** tab.
2. Click the green **New Issue** button.
3. If the project offers templates (like "Bug Report" or "Feature Request"), pick the one that fits. If not, click **Open a blank issue**.
4. Write a clear title. Example: `Bug: Login button not working on Android phones`.
5. Fill in the description — explain what's happening, what you expected, and how to reproduce it.
6. Click **Submit new issue**.

---

> [!NOTE]
> Opening an issue is a contribution! If you find a bug and carefully explain how to reproduce it, you're saving maintainers valuable time. You don't need to write code to help.

---

## Practice: Trim a bug report

A minimal reproduction is the shortest set of steps that still makes the bug happen. Try rewriting this fictional report before looking at the example below.

### The original report

> I signed in to Notes 2.4 on Firefox 128, switched to dark mode and added a note. I searched for oak and clicked Clear. The search box emptied, but I still saw only the Oak note. I expected all the notes back. My account email is learner@example.com and my session token is [redacted].

### Find the steps that matter

1. Start with the sample notebook, which contains Oak and Pine. Search for oak and click Clear. Only Oak stays visible.
2. Repeat the test without signing in, changing the theme or adding a note. The bug still happens.
3. Try clicking Clear before searching. Both notes stay visible, so the search step matters.

[interactive-quiz id="quiz-minimal-steps"]

### Decide what to share

Keep the versions you tested. If the bug only happens on one operating system or device, include that detail too. Check screenshots and logs for names, email addresses, private paths and credentials before sharing them.

[interactive-quiz id="quiz-safe-report"]

### A smaller report

**Title:** Clearing a search leaves the notes filtered

**Environment:** Notes 2.4, Firefox 128

1. Open the sample notebook with Oak and Pine.
2. Search for `oak`.
3. Click **Clear**.

**Expected:** Both notes reappear.

**Actual:** The search box is empty, but only Oak is visible.

> [!TIP]
> Try your steps from a fresh session. If someone else can reproduce the bug using only your report, you have enough detail.

---

### 🧠 Key Takeaway

Issues are the heartbeat of an open source project. They track bugs, ideas, and tasks. Before you code, look for an issue to work on — or open one yourself. That's where every great contribution begins.
