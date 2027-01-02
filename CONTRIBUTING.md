# Contributing to Open-Source Contribution Atelier

Thank you for your interest in contributing to **Open-Source Contribution Atelier**! 🚀

We welcome all kinds of contributions: code improvements, new features, bug fixes, UI/UX design, documentation, translations, and issue reports.

---

## 💬 Community Discussion Forum

Ask setup questions, share feedback, or propose ideas in [Discussions](https://github.com/nandinigoyaldev/Open-Source-Contribution-Atelier/discussions).

---

## 🚀 Quick Start Guide

1. **Find an Issue**:
   - Check out issues tagged with [`good first issue`](https://github.com/nandinigoyaldev/Open-Source-Contribution-Atelier/labels/good%20first%20issue) or [`help wanted`](https://github.com/nandinigoyaldev/Open-Source-Contribution-Atelier/labels/help%20wanted).
   - For a substantial change, open an issue or discuss your approach before starting so maintainers can confirm the scope.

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
Small fixes can be submitted directly as pull requests; for larger changes,
please get maintainer feedback on an issue first.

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
