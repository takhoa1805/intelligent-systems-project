-- Versioned recommendation artefacts written by the ML pipeline (ml/) and read by the API.
-- Every artefact row belongs to one model version; the API serves only the active version.

CREATE TABLE rec_model_versions (
    id             SERIAL PRIMARY KEY,
    version        VARCHAR(60) NOT NULL UNIQUE,
    status         VARCHAR(20) NOT NULL DEFAULT 'training'
                   CHECK (status IN ('training', 'trained', 'evaluated', 'published', 'rejected', 'failed')),
    is_active      BOOLEAN NOT NULL DEFAULT FALSE,
    mlflow_run_id  VARCHAR(64),
    dw_batch_id    INTEGER,
    params         JSONB NOT NULL DEFAULT '{}'::jsonb,
    dataset        JSONB NOT NULL DEFAULT '{}'::jsonb,
    metrics        JSONB NOT NULL DEFAULT '{}'::jsonb,
    acceptance     JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    evaluated_at   TIMESTAMPTZ,
    published_at   TIMESTAMPTZ,
    activated_at   TIMESTAMPTZ,
    CHECK (NOT is_active OR status = 'published')
);

-- At most one active version.
CREATE UNIQUE INDEX uq_rec_model_versions_active ON rec_model_versions(is_active) WHERE is_active;

-- Association rules at product or category level (single consequent).
CREATE TABLE rec_rules (
    id               BIGSERIAL PRIMARY KEY,
    model_version_id INTEGER NOT NULL REFERENCES rec_model_versions(id) ON DELETE CASCADE,
    level            VARCHAR(10) NOT NULL CHECK (level IN ('product', 'category')),
    antecedent       INTEGER[] NOT NULL,
    consequent       INTEGER NOT NULL,
    n_baskets        INTEGER NOT NULL,
    support          DOUBLE PRECISION NOT NULL,
    confidence       DOUBLE PRECISION NOT NULL,
    lift             DOUBLE PRECISION NOT NULL
);
CREATE INDEX idx_rec_rules_version_level ON rec_rules(model_version_id, level);

-- Nearest neighbours in the product-embedding space.
CREATE TABLE rec_similar_products (
    model_version_id   INTEGER NOT NULL REFERENCES rec_model_versions(id) ON DELETE CASCADE,
    product_id         INTEGER NOT NULL,
    rank               SMALLINT NOT NULL,
    similar_product_id INTEGER NOT NULL,
    score              REAL NOT NULL,
    PRIMARY KEY (model_version_id, product_id, rank)
);

-- Popularity in the training window: global (category_id = 0) and per category.
CREATE TABLE rec_popular (
    model_version_id INTEGER NOT NULL REFERENCES rec_model_versions(id) ON DELETE CASCADE,
    category_id      INTEGER NOT NULL,
    rank             SMALLINT NOT NULL,
    product_id       INTEGER NOT NULL,
    n_baskets        INTEGER NOT NULL,
    PRIMARY KEY (model_version_id, category_id, rank)
);

-- Final ranked lists per anchor product, precomputed for each serving strategy
-- (hybrid, rules, similar). Offline evaluation reads these same rows.
CREATE TABLE rec_recommendations (
    model_version_id       INTEGER NOT NULL REFERENCES rec_model_versions(id) ON DELETE CASCADE,
    strategy               VARCHAR(10) NOT NULL CHECK (strategy IN ('hybrid', 'rules', 'similar')),
    product_id             INTEGER NOT NULL,
    rank                   SMALLINT NOT NULL,
    recommended_product_id INTEGER NOT NULL,
    score                  REAL NOT NULL,
    source                 VARCHAR(10) NOT NULL CHECK (source IN ('rule', 'category', 'similar', 'popular')),
    reason                 VARCHAR(160) NOT NULL,
    PRIMARY KEY (model_version_id, strategy, product_id, rank)
);
