# Contributing to Open-Source Contribution Atelier

Thank you for your interest in contributing to **Open-Source Contribution Atelier**! 🚀

We welcome all kinds of contributions: code improvements, new features, bug fixes, UI/UX design, documentation, translations, and issue reports.

---

## ❄️ Contributing via NSoC '26 (Nexus Spring / Winter of Code)

We are thrilled to participate in **NSoC '26**! If you are participating as an NSoC contributor:

1. **Mandatory Issue Labels**:
   - Every eligible task must have the compulsory label: **`NSOC26`**
   - Choose the difficulty label that best fits the work:
     - 🟢 **`LEVEL1`**: Beginner-friendly fixes, documentation polish, simple UI adjustments, test additions.
     - 🟡 **`LEVEL2`**: Feature enhancements, new components, API endpoint enhancements, bug fixes.
     - 🔴 **`LEVEL3`**: Architecture refactoring, complex full-stack features, security improvements, performance optimizations.

2. **Claiming an Issue**:
   - Find issues labeled [`NSOC26`](https://github.com/nandinigoyaldev/Open-Source-Contribution-Atelier/labels/NSOC26).
   - Comment `/claim` or `/assign` to be automatically assigned by our bot.
   - **48-Hour Inactivity Policy**: To ensure fair participation during the sprint, please submit a draft PR or progress update within **48 hours**. Issues inactive after **72 hours** will be automatically unassigned.
   - Maximum **5 active assigned issues** per contributor.

3. **Branch & Commit Conventions**:
   - Branch: `feat/nsoc-<issue-number>-<short-name>` or `fix/nsoc-...`
   - Commit message: `feat(nsoc): <short summary>` (e.g. `feat(nsoc): implement visual progress indicator`)

4. **Pull Request Submission**:
   - In your PR body, include **`Fixes #<issue-number>`**.
   - Ensure backend (`pytest`) and frontend (`npm test && npm run build`) checks pass locally.

---

## 💬 Community Discussion Forum (Questions, Missing Labels & Issues)

We now have an official **[Community Discussion Forum](https://github.com/nandinigoyaldev/Open-Source-Contribution-Atelier/discussions)**!

- **Missing a Label or Assignment Issue?** If a maintainer or bot missed a required label (`nsoc26`, `LEVEL1`, `LEVEL2`, or `LEVEL3`) on your issue or PR, or if something looks off with assignment or automation, please drop a note in our **[Missing Label & Discrepancy Thread](https://github.com/nandinigoyaldev/Open-Source-Contribution-Atelier/discussions/3658)**.
- **Questions & Ideas:** Ask setup questions, share feedback, or propose new ideas anytime in [Discussions](https://github.com/nandinigoyaldev/Open-Source-Contribution-Atelier/discussions).

---

## 🚀 Quick Start Guide

1. **Find an Issue**:
   - Check out issues tagged with [`NSOC26`](https://github.com/nandinigoyaldev/Open-Source-Contribution-Atelier/labels/NSOC26), [`good first issue`](https://github.com/nandinigoyaldev/Open-Source-Contribution-Atelier/labels/good%20first%20issue), or [`help wanted`](https://github.com/nandinigoyaldev/Open-Source-Contribution-Atelier/labels/help%20wanted).
   - Comment `/claim` or `/assign` on any unassigned issue to have our bot assign it to you.

2. **Set Up Locally**:
   ```bash
   # Clone your fork
   git clone https://github.com/<your-username>/Open-Source-Contribution-Atelier.git
   cd Open-Source-Contribution-Atelier

   # Copy environment templates
   make setup
   ```

3. **Frontend Development**:
   ```bash
   cd frontend
   npm install
   npm run dev
   ```

4. **Backend Development**:
   ```bash
   cd backend
   python -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   python manage.py migrate
   python manage.py runserver
   ```

5. **Run Tests**:
   - Frontend: `npm test` (inside `frontend/`)
   - Backend: `pytest` (inside `backend/`)
   - 404 navigation tests: `npx playwright test e2e/layouts not-found.spec.ts -g "supports"` (inside `frontend/`)

6. **Submit a Pull Request**:
   - Create a feature branch: `git checkout -b feat/your-feature-name`
   - Commit your changes: `git commit -m "feat: add your feature"`
   - Push and open a PR linking the issue: `Fixes #<issue-number>`

## Non-code contributions

Run `cd frontend && npm run i18n:coverage` to report missing, extra and empty
translation keys against English in each catalog. The report is informational
by default; use `npm run i18n:coverage -- --strict` to fail when gaps exist.

You can help without changing application code:

- **Documentation and curriculum:** Improve guides or Markdown lessons in
  `frontend/public/content/`.
- **Design and accessibility:** Report contrast, keyboard-navigation, screen
  reader, and responsive-layout issues. Attach a screenshot or a clear
  reproduction when useful.
- **Testing:** Verify changes across Chrome, Firefox, Safari, Edge, and mobile
  browsers; report the tested browser and device.
- **Translations:** Update the locale files in `frontend/src/i18n/locales/` or
  propose a new language.
- **Bug reports:** Search existing issues first, then include reproduction
  steps, expected and actual behavior, and relevant environment details.
  Practice trimming a report and removing private details in the
  [Issues lesson](frontend/public/content/module-3/issues.md).

Use the issue labels `documentation`, `design`, `accessibility`, `testing`,
`translation`, or `performance` to help maintainers route non-code work.
Ask to be assigned before starting; the same assignment limit and 48-hour
progress check apply.

---

## 📖 Comprehensive Guides

For detailed guides and deep dives, explore the documentation in [`docs/`](docs/):
- 🏛️ **[System Architecture](docs/ARCHITECTURE.md)**
- 🔑 **[Authentication & JWT Guide](docs/AUTHENTICATION.md)**
- 🌐 **[API Documentation](docs/API_GUIDE.md)**
- 🔧 **[Local Development Troubleshooting](docs/TROUBLESHOOTING_SETUP.md)**
- 🧪 **[Testing Guidelines](docs/testing/)**
- 🛡️ **[Security Policy](.github/SECURITY.md)**
- 🤝 **[Code of Conduct](.github/CODE_OF_CONDUCT.md)**

---

Thank you for building and learning with us! 🎉
