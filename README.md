<div align="center">

# Open Source Contribution Atelier

**Learn the open-source workflow by doing it.**

Practice Git, write clearer issues, review pull requests, and build confidence
with interactive lessons and sandboxes.

[Live app](https://open-source-contribution-atelier.vercel.app) ·
[Contributing](CONTRIBUTING.md) ·
[Discussions](https://github.com/nandinigoyaldev/Open-Source-Contribution-Atelier/discussions) ·
[Report a bug](https://github.com/nandinigoyaldev/Open-Source-Contribution-Atelier/issues/new/choose)

![License](https://img.shields.io/github/license/nandinigoyaldev/Open-Source-Contribution-Atelier)
![React](https://img.shields.io/badge/React-19-149ECA?logo=react&logoColor=white)
![Django](https://img.shields.io/badge/Django-5-0C4B33?logo=django&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-5-3178C6?logo=typescript&logoColor=white)

<img src=".github/social-preview.png" alt="Open Source Contribution Atelier — From Zero to Open Source" width="720">

</div>

## Explore the contribution flow

![Animated overview of exploring an issue, practicing a change, and opening a pull request](docs/assets/contribution-flow.gif)

## What you can do

| Learn | Practice | Contribute |
| --- | --- | --- |
| Follow lessons on Git, GitHub, collaboration, and review etiquette. | Safely try branching, rebasing, merge conflicts, and other workflows in interactive sandboxes. | Draft better issues, get comfortable with pull requests, and track your learning progress. |

Atelier combines a Markdown-driven curriculum with an accessible React frontend
and a Django REST API. It also includes quizzes, learning paths, peer review,
community features, and progress tracking.

## Tech stack

| Area | Technology |
| --- | --- |
| Frontend | React 19, TypeScript, Vite, Tailwind CSS |
| Backend | Django 5, Django REST Framework, Channels, Celery |
| Data and services | SQLite for local development; PostgreSQL and Redis with Docker |
| Quality | Vitest, Playwright, Pytest, ESLint, Prettier, Black |

## Run locally

**Prerequisites:** Node.js 20+, Python 3.9+, and `make` (optional).

```bash
git clone https://github.com/nandinigoyaldev/Open-Source-Contribution-Atelier.git
cd Open-Source-Contribution-Atelier
make setup
```

Start the backend in one terminal:

```bash
cd backend
python -m venv .venv
source .venv/bin/activate # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_lessons
python manage.py seed_dashboard
python manage.py runserver
```

Start the frontend in another terminal:

```bash
cd frontend
npm install
npm run dev
```

Open [localhost:5173](http://localhost:5173). The API is available at
[localhost:8000/api](http://localhost:8000/api/).

`make setup` copies the environment templates. You can also copy
`backend/.env.example` and `frontend/.env.example` manually. OAuth sign-in
requires the corresponding provider credentials.

### Docker

To start the full development stack:

```bash
docker compose up --build
```

This starts PostgreSQL, Redis, Django, the notifications worker, and Vite. See
the [Docker hot-reload guide](docs/DOCKER_HOT_RELOAD.md) for details.

## Checks

| Check | Command |
| --- | --- |
| Frontend lint and tests | `cd frontend && npm run lint && npm run test` |
| Frontend production build | `cd frontend && npm run build` |
| Backend tests | `cd backend && pytest` |
| Curriculum validation | `python scripts/validate_curriculum.py` |

## Contributing

Contributions of all sizes are welcome. Start with the
[contribution guide](CONTRIBUTING.md), browse
[good first issues](https://github.com/nandinigoyaldev/Open-Source-Contribution-Atelier/labels/good%20first%20issue),
and open a pull request when your change is ready. For larger changes, discuss
the approach in an issue first.

Please follow our [Code of Conduct](.github/CODE_OF_CONDUCT.md). For security
concerns, see the [security policy](.github/SECURITY.md).

## Recognition

Open-Source Contribution Atelier was recognized among NSoC '26's top 10
projects. The program has concluded; the project continues as a community
open-source project.

## License

Released under the [MIT License](LICENSE).
