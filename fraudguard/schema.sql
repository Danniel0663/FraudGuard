CREATE TABLE IF NOT EXISTS evaluations (
    transaction_id uuid PRIMARY KEY,
    input_sha256 text NOT NULL CHECK (length(input_sha256) = 64),
    origin text NOT NULL CHECK (origin IN ('manual','prototype')),
    model_version text NOT NULL,
    score double precision NOT NULL CHECK (score BETWEEN 0 AND 1),
    threshold double precision NOT NULL CHECK (threshold > 0 AND threshold <= 1),
    decision text NOT NULL CHECK (decision IN ('review','normal')),
    review_status text NOT NULL CHECK (review_status IN ('pending','not_required','confirmed_fraud','legitimate')),
    review_note text CHECK (length(review_note) <= 300),
    evaluated_at timestamptz NOT NULL DEFAULT now(),
    reviewed_at timestamptz,
    CHECK ((decision = 'review') = (score >= threshold)),
    CHECK ((decision = 'normal') = (review_status = 'not_required')),
    CHECK ((review_status IN ('confirmed_fraud','legitimate')) = (reviewed_at IS NOT NULL)),
    CHECK ((review_note IS NOT NULL) = (reviewed_at IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS evaluations_time_idx ON evaluations (evaluated_at DESC, transaction_id);
CREATE INDEX IF NOT EXISTS evaluations_review_idx ON evaluations (review_status,evaluated_at DESC);
