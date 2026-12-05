# Signal Shop

Signal Shop is a full-stack digital electronics storefront built for the Intelligent Systems course lab. Customers can browse and search products, open detailed product pages, receive contextual recommendations, manage a persistent cart, and complete a demo checkout. Administrators can view sales analytics and create, edit, or soft-delete catalog products.

The project also prepares the data boundary for a hybrid recommender system. Purchases are stored as transaction baskets for Association Rule Mining (ARM), product text and tags are available for word embeddings, and the prototype displays curated recommendation examples while the learned pipeline is pending. Interaction histories are outside the report scope.

## Report mockup preview

Open [Report preview](http://localhost:5173/admin?preview=1) for consistent sample
sales/orders, explained product and basket recommendations, order inspection and
an interactive Data Science workspace. AI outputs and experiment metrics are
illustrative. The header's **Exit preview** returns to live data. See
[the capture guide](docs/MOCKUP_GUIDE.md) for screen URLs and prototype scope.

## Documentation

- [`docs/DATA_MODEL.md`](docs/DATA_MODEL.md) — Mermaid diagrams of all current entities,
  stored fields, relationships, and composite unique keys.
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — system architecture: C4 views, module anatomy, data
  model, runtime flows, the recommendation seam, the target ML topology, and ADRs.
- [`docs/ML_STACK.md`](docs/ML_STACK.md) — the machine-learning stack for Association Rules Mining,
  Recommender Systems and Word Embedding: libraries, algorithms, hyper-parameters, published
  artefacts, evaluation, and the four-week delivery plan.
- [`docs/OLIST_IMPLEMENTATION.md`](docs/OLIST_IMPLEMENTATION.md) — dataset entities, generated
  catalog rules, import migrations, source provenance, and validation.
- [`docs/OLIST_DATA_MODEL_ANALYSIS.md`](docs/OLIST_DATA_MODEL_ANALYSIS.md) — the original dataset
  assessment and ML limitations; [`docs/OLIST_DATA_PROFILE.json`](docs/OLIST_DATA_PROFILE.json)
  contains parsed counts and source-file checksums.

## Assignment alignment

The assignment requires two essays (minimum 1,000 words each), one lab containing a problem statement, documented dataset, source code and output explanation, four weekly learning journals, and analysis of results. This repository is the implementation foundation for a lab combining:

1. **Association Rule Mining** — learn frequently co-purchased items and generate explainable “bought together” candidates.
2. **Word Embeddings** — rank semantically similar products from names, descriptions, categories and tags.

`/api/recommendations` serves the active trained model version (see [Recommender pipeline](#recommender-pipeline)) and falls back to the original placeholder when no version is active. The home, product-page and cart shelves and the admin model panel read this API; the curated examples in `client/src/prototype/data.js` are used only in offline and report-preview mode.

## Stack

- React 19 + Vite
- Express 4 + strict TypeScript + Prisma ORM
- PostgreSQL 16 in Docker
- Recharts for admin analytics
- Plain CSS design system (responsive, no image assets required)

## Run locally

Requirements: Node.js 20+, npm, Docker Desktop (or Docker Engine with Compose).

```bash
cp .env.example .env
npm install
npm run db:start
npm run dev
```

Open:

- Storefront: http://localhost:5173
- Admin dashboard: http://localhost:5173/admin
- API health: http://localhost:4000/api/health

`npm run db:start` starts PostgreSQL, waits for it to become healthy, and applies every pending Flyway migration. V4 adds the Olist marketplace entities; V5 imports all nine CSVs from `dataset/` through a read-only database mount. The first import includes approximately 1.55 million source records and takes longer than the original demo-only startup. Existing databases receive the additive migrations without removing their volume. To recreate all data from scratch, run `docker compose down -v` and then `npm run db:start` (this permanently removes the local database volume).

If the API is not running, the storefront automatically enters preview mode with a local mock catalog. Orders and added products are not persisted in preview mode.

## Useful scripts

```bash
npm run dev       # run API and web app together
npm run build     # production client build
npm run start     # API only
npm run db:start  # start PostgreSQL
npm run db:migrate # apply pending Flyway migrations
npm run db:info    # inspect Flyway migration status
npm run db:stop   # stop containers
npm run db:test   # test all migrations and Olist assertions in an isolated temporary database
npm run test:catalog -w server # read-only API checks; requires running database and API
```

## Data warehouse

A separate PostgreSQL database (`signal_dw`, service `warehouse`, host port **5433**) holds a
star schema built from the operational database. It feeds the admin sales reports and the
ML pipeline; the storefront never reads from it. Code lives in [`warehouse/`](warehouse/):
`dw.py` (extract and batch log) and a dbt project in `warehouse/dbt/`. Everything runs
inside Docker (Python 3.12 + dbt), so no local Python is needed.

```bash
npm run db:start          # operational database (once)
npm run dw:start          # start the warehouse database
npm run dw:refresh        # extract changes -> dbt build -> tests -> record the batch
npm run dw:status         # recent batches and table sizes
npm run dw:refresh:full   # reload everything (keeps product history)
npm run dw:dbt -- test    # any dbt command, e.g. `-- docs generate`, `-- ls`
```

**How a refresh works.** Refreshes are run by hand (no scheduler). The first one is a full
load (about 1 minute including the image build). Later ones copy only products updated and
orders created since the last *successful* batch, then run `dbt build`:

| Layer (schema) | Contents |
| --- | --- |
| `raw` | Copies of `categories`, `products`, `orders`, `order_items`, tagged with `_batch_id` |
| `staging` | Cleaned views: one purchase timestamp per order, `is_completed` / `is_sales` flags |
| `snapshots` | `snap_products`: history of name, category, price and active flag |
| `core` | `fact_order_line` (one row per purchased line), `dim_product` (type 2), `dim_category`, `dim_date` |
| `marts` | Admin: `mart_sales_daily`, `mart_product_performance`, `mart_category_sales`. ML: `mart_baskets`, `mart_product_text` |
| `meta` | `load_batches`: mode, status, rows extracted, dbt quality report per refresh |

51 dbt tests (keys, relationships, accepted statuses, non-negative amounts, completeness
and reconciliation) run on every refresh. If any fails, the batch is marked `failed`,
downstream tables keep their last good version, and the next refresh retries the same
changes. Completed orders are `delivered` (Olist) and `paid` (storefront); change them in
`warehouse/dbt/dbt_project.yml` (`vars`).

**Connect** with any SQL client: `postgresql://postgres:postgres@localhost:5433/signal_dw`
(also in `.env.example` as `WAREHOUSE_URL`). Example: `select * from marts.mart_baskets limit 5;`

**Add or change a model:** edit SQL under `warehouse/dbt/models/`, add tests in the
neighbouring `_*.yml`, then `npm run dw:refresh`. No image rebuild is needed for SQL or
`dw.py` changes (the folder is mounted). To wipe the warehouse:
`docker compose rm -sf warehouse && docker volume rm intelligent-systems-project_signal_shop_dw_data`
(the volume prefix is the folder name; this permanently deletes warehouse data).

Known limits: order status changes after loading are not picked up incrementally (orders are
immutable in this app; use `dw:refresh:full`); a product version starts at the product's last
`updated_at` seen at refresh time, so two edits between refreshes collapse into one version.

## Recommender pipeline

Python code in [`ml/`](ml/) trains the two recommendation models from the warehouse marts,
evaluates them, and publishes versioned results that the API serves. It runs in Docker
(Python 3.12: mlxtend, gensim, MLflow); no local Python is needed.

- **Association rules** (FP-Growth, mlxtend) on completed baskets, at product level and at
  category level, with support, confidence and lift. Apriori re-mines the category itemsets as
  a cross-check (they must be identical).
- **Word embeddings** (gensim Word2Vec, or FastText) trained on the product text; a product
  vector is the tf-idf weighted mean of its word vectors; neighbours by cosine similarity.
- **Hybrid**: rule, category-rule and embedding candidates fused by weighted reciprocal rank,
  topped up with popular products. Lists are precomputed for every product and for three
  strategies (`hybrid`, `rules`, `similar`).

```bash
npm run db:start && npm run dw:start && npm run dw:refresh   # data must be in the warehouse
npm run ml:start              # MLflow tracking server, UI at http://localhost:5001
npm run ml:run                # train a new version (e.g. hybrid-v3) and evaluate it (~1 min)
npm run ml:list               # versions, status and key metrics
npm run ml:review             # export the blind similar-product review sheet to ml/reviews/
# fill the `relevant` column (1/0) in ml/reviews/<version>-review.csv, then:
npm run ml:review -- --import # score the review (embedding vs same-category baseline)
npm run ml:publish            # check acceptance criteria -> published or rejected
npm run ml:activate -- hybrid-v3   # the API now serves this version
npm run ml -- deactivate      # back to the placeholder; also: ml -- show|evaluate|delete <version>
```

**Lifecycle.** `training -> trained -> evaluated -> published | rejected`, and one published
version can be active. Everything a run uses is set in
[`ml/config/experiment.yml`](ml/config/experiment.yml): split date, thresholds, embedding
hyper-parameters, fusion weights, list length K and the acceptance criteria. The whole file is
stored with the version before evaluation. `publish` refuses a version without evaluation or
review results, and rejects it if a criterion fails.

**Evaluation.** Baskets bought before `test_from` (default 2018-06-01) train the models.
Each later multi-product basket is split into one context product and the rest as targets.
Precision, recall, hit rate at K and catalogue coverage are reported for `popular` (baseline),
`rules`, `similar` and `hybrid`. The similar-product review is manual: reviewers judge a fixed,
seeded sample without seeing which method suggested each product.

**Where things are stored**

| Place | Contents |
| --- | --- |
| Operational DB `rec_model_versions` | version, status, active flag, config, dataset stats, metrics, acceptance results, MLflow run id |
| `rec_rules`, `rec_similar_products`, `rec_popular` | mined rules, embedding neighbours, popularity per version |
| `rec_recommendations` | final ranked lists per product and strategy (what the API and evaluation read) |
| MLflow (volume `signal_shop_mlflow`) | parameters, metrics, rule CSVs, the trained embedding model, review sheets |

**API.** `GET /api/recommendations?productId=&limit=&strategy=hybrid|rules|similar` returns
items with `score`, `source` (`rule`, `category`, `similar`, `popular`) and a readable
`reason`; `GET /api/recommendations/model` describes the active version.

**Change something:** edit `ml/config/experiment.yml` (or code in `ml/signal_ml/`), then
`npm run ml:run`; code is mounted, so only `requirements.txt` changes need a rebuild
(`ml:run` rebuilds anyway). Each version stores about 1.2 million list rows; delete versions
you no longer need with `npm run ml -- delete <version>`.

Known limits: product text is generated from templates, so embedding neighbours almost always
share the category; few baskets contain several products, so product rules cover under 1% of
products and most lists rely on the embedding and popularity.

## Backend structure

The API is organized by feature under `server/src/modules`. Each feature keeps HTTP controllers, business rules, and Prisma repositories separate. Shared configuration, error handling, and transaction helpers live outside the feature modules.

```text
server/
├── db/migrations/          # versioned Flyway SQL (V1, V2, ...)
├── prisma/schema.prisma    # ORM models mapped to the Flyway schema
└── src/
    ├── config/             # environment and PostgreSQL pool
    ├── middleware/         # HTTP error and 404 handling
    ├── modules/            # products, orders, events, admin, ...
    │   └── *.dto.ts        # validated request and stable response contracts
    ├── shared/             # reusable server utilities
    ├── app.js              # Express composition
    └── server.js           # process lifecycle
```

When schema or seed data changes, add a new migration; do not edit a migration that has already been applied. Examples: `V3__add_customer_profiles.sql` or `V4__seed_more_orders.sql`.

Flyway remains the only schema migration tool. After applying a migration that changes tables or columns, update `server/prisma/schema.prisma` and run `npm run prisma:generate -w server`. Repositories use Prisma Client; the Admin dashboard uses parameterized Prisma SQL queries to aggregate historical records inside PostgreSQL.

The backend compiles with TypeScript `strict` mode. Zod validates untrusted request bodies and query parameters at runtime, DTO interfaces define service/controller contracts, and mappers keep Prisma-specific `Decimal`, `BigInt`, relations, and column naming out of the API layer.

## Data prepared for the recommender

The Olist import adds 99,441 historical orders and 32,951 products alongside the original demo.
Imported product copy, current prices, stock and ratings are seeded synthetic catalog values;
historical item prices, freight, statuses, payments, reviews and product attributes are preserved.
Imported customers use their persistent source ID as both ID and name. New marketplace entities
are modeled in Prisma and SQL without adding application screens or workflows.

Olist provides numeric title/description lengths rather than authentic product text. Only 3.31%
of delivered orders contain multiple distinct products, so the proposed 1% product-level support
threshold must be revisited. Generated product copy is demo data, not an authentic embedding corpus.
Shop and Admin catalogs use server-side pagination (24 products per page), filtering and stable
sorting. Admin aggregates run in PostgreSQL instead of loading all order items into the API.
See [`docs/CATALOG_PERFORMANCE.md`](docs/CATALOG_PERFORMANCE.md) for the changes and validation.
Historical date/currency/status-aware reporting remains separate future work.

| Table | Future use |
| --- | --- |
| `orders`, `order_items` | Market baskets for Apriori / FP-Growth rules |
| `products` | Embedding corpus: name, description, category and tags |
| `user_events` | Legacy schema retained; the storefront no longer writes interaction events |

The pipeline that uses these tables is described in [Recommender pipeline](#recommender-pipeline).

## API map

- `GET /api/products?search=&category=&sort=featured&page=1&pageSize=24`
- `GET /api/categories`
- `GET /api/recommendations?productId=&limit=4&strategy=hybrid`
- `GET /api/recommendations/model`
- `POST /api/events`
- `POST /api/orders`
- `GET /api/admin/overview`
- `GET /api/admin/orders?search=&status=all&page=1&pageSize=8`
- `GET /api/admin/orders/:id`
- `GET /api/admin/products?search=&category=&page=1&pageSize=24`
- `POST /api/admin/products`
- `PUT /api/admin/products/:id`
- `DELETE /api/admin/products/:id` (soft delete)

Both catalog endpoints return `{ items, total, page, pageSize, totalPages }`. `pageSize` is capped
at 60. Storefront sorts are `featured`, `rating`, `low`, and `high`; Admin defaults to recently
updated products. Filters and counts apply to the full active catalog, not just the visible page.

This is a course prototype, so the admin route has no authentication and checkout intentionally collects no payment information. Add authentication, authorization, migrations, validation and a payment provider before considering production use.
