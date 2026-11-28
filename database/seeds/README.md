# Synthetic seed

Run `python -m scripts.seed_demo` after `alembic upgrade head` with demo mode and a user-supplied bootstrap password. The seed creates one training organization, one administrator, synthetic banking entities, scored events, a sample control assessment and a model candidate. All rows are committed in one transaction. For a second reviewer, create a separate user from Administration.
